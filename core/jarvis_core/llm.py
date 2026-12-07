"""LLM gateway: OpenAI-compatible providers, fallback chains, cooldowns."""
from __future__ import annotations

import asyncio
import contextlib
import json
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import httpx
from jarvis_shared.config import Secrets, Settings
from jarvis_shared.redact import redact

from jarvis_core.notices import NoticeBoard

DEFAULT_CHAT_TIMEOUTS = {"fast": 15.0, "deep": 40.0}
OTHER_CHAIN_TIMEOUT = 40.0
DEFAULT_TTFT_TIMEOUTS = {"fast": 6.0, "deep": 10.0}
SPOKEN_UNAVAILABLE = "My brain isn't answering right now, sir."


class LLMUnavailable(Exception):
    spoken = SPOKEN_UNAVAILABLE


@dataclass(frozen=True)
class ModelRef:
    provider: str
    model: str

    @classmethod
    def parse(cls, text: str) -> ModelRef:
        provider, sep, model = text.partition(":")
        if not sep or not provider or not model:
            raise ValueError(f"bad model reference: {text!r}")
        return cls(provider, model)

    def __str__(self) -> str:
        return f"{self.provider}:{self.model}"


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict


@dataclass
class ChatResult:
    text: str
    tool_calls: list[ToolCall]
    model: ModelRef


class _Failed(Exception):
    def __init__(self, reason: str, *, cooldown: bool = False, auth: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.cooldown = cooldown
        self.auth = auth


def _parse_tool_calls(message: dict) -> list[ToolCall]:
    calls: list[ToolCall] = []
    for i, tc in enumerate(message.get("tool_calls") or []):
        fn = tc.get("function")
        if not isinstance(fn, dict):
            raise ValueError("malformed tool call")
        raw = fn.get("arguments")
        if isinstance(raw, dict):
            args = raw
        elif raw in (None, ""):
            args = {}
        else:
            try:
                parsed = json.loads(raw)
                args = parsed if isinstance(parsed, dict) else {"_raw": raw}
            except (TypeError, ValueError):
                args = {"_raw": raw}
        calls.append(ToolCall(id=str(tc.get("id") or f"call_{i}"), name=fn.get("name", ""), args=args))
    return calls


class Gateway:
    def __init__(
        self,
        settings: Settings,
        secrets: Secrets,
        notices: NoticeBoard,
        transport: httpx.AsyncBaseTransport | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
        timeouts: dict[str, float] | None = None,
        ttft_timeouts: dict[str, float] | None = None,
    ) -> None:
        self._settings = settings
        self._secrets = secrets
        self.notices = notices
        self._transport = transport
        self._clock = clock
        self._timeouts = {**DEFAULT_CHAT_TIMEOUTS, **(timeouts or {})}
        self._ttft = {**DEFAULT_TTFT_TIMEOUTS, **(ttft_timeouts or {})}
        self._clients: dict[str, httpx.AsyncClient] = {}
        self._cooldown_until: dict[ModelRef, float] = {}
        self._validated: dict[str, list[ModelRef]] | None = None
        self._status: dict[str, str] = {}

    # ---- plumbing -------------------------------------------------------
    def _key(self, provider: str) -> str | None:
        secret = getattr(self._secrets, f"{provider}_api_key", None)
        return secret.get_secret_value() if secret is not None else None

    def _client(self, provider: str) -> httpx.AsyncClient:
        client = self._clients.get(provider)
        if client is None:
            client = httpx.AsyncClient(
                base_url=self._settings.providers[provider].rstrip("/") + "/",
                transport=self._transport,
                timeout=None,  # asyncio.wait_for owns the limits, not httpx's 5 s default
            )
            self._clients[provider] = client
        return client

    def _headers(self, provider: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._key(provider)}"}

    async def aclose(self) -> None:
        for c in self._clients.values():
            await c.aclose()
        self._clients.clear()

    def _chain_models(self, chain: str) -> list[ModelRef]:
        if self._validated is not None:
            return list(self._validated.get(chain, []))
        return [ModelRef.parse(m) for m in self._settings.llm.chains.get(chain, [])]

    def _candidates(self, chain: str) -> list[ModelRef]:
        now = self._clock()
        usable = [
            m for m in self._chain_models(chain)
            if m.provider in self._settings.providers and self._key(m.provider)
        ]
        ready = [m for m in usable if self._cooldown_until.get(m, 0.0) <= now]
        cooling = [m for m in usable if self._cooldown_until.get(m, 0.0) > now]
        return ready + cooling

    def _note_failure(self, ref: ModelRef, failed: _Failed) -> None:
        if failed.cooldown:
            self._cooldown_until[ref] = self._clock() + self._settings.llm.cooldown_s
        if failed.auth:
            self.notices.post(f"The {ref.provider} key was refused, sir.", "error", speak=True)

    @staticmethod
    def _classify_status(status: int) -> _Failed | None:
        if status < 400:
            return None
        if status in (401, 403):
            return _Failed(f"HTTP {status}", auth=True)
        if status == 429 or status >= 500:
            return _Failed(f"HTTP {status}", cooldown=True)
        return _Failed(f"HTTP {status}")

    def _chat_timeout(self, chain: str) -> float:
        return self._timeouts.get(chain, OTHER_CHAIN_TIMEOUT)

    async def _post(self, ref: ModelRef, path: str, body: dict, timeout: float) -> httpx.Response:
        try:
            resp = await asyncio.wait_for(
                self._client(ref.provider).post(
                    path, json=body, headers=self._headers(ref.provider)
                ),
                timeout,
            )
        except (TimeoutError, httpx.TimeoutException):
            raise _Failed("timeout", cooldown=True) from None
        except httpx.TransportError as exc:
            raise _Failed(f"connection error ({type(exc).__name__})", cooldown=True) from None
        failed = self._classify_status(resp.status_code)
        if failed:
            raise failed
        return resp

    def _give_up(self, errors: list[str]) -> LLMUnavailable:
        self.notices.post(SPOKEN_UNAVAILABLE, "error", speak=False)  # the turn speaks it
        return LLMUnavailable(redact("no model answered: " + "; ".join(errors)))

    async def _first_success[T](
        self, chain: str, call: Callable[[ModelRef], Awaitable[T]]
    ) -> T:
        errors: list[str] = []
        candidates = self._candidates(chain)
        if not candidates:
            errors.append("no models configured")
        for ref in candidates:
            try:
                return await call(ref)
            except _Failed as failed:
                self._note_failure(ref, failed)
                errors.append(f"{ref}: {failed.reason}")
            except (ValueError, KeyError, TypeError, IndexError, AttributeError):
                errors.append(f"{ref}: malformed response")
        raise self._give_up(errors)

    # ---- public API -----------------------------------------------------
    def provider_status(self) -> dict[str, str]:
        """Per provider: "ok" | "no key" | "unverified" | "error", from the last validate()."""
        out = {}
        for provider in self._settings.providers:
            if not self._key(provider):
                out[provider] = "no key"
            else:
                out[provider] = self._status.get(provider, "unverified")
        return out

    async def validate(self) -> dict[str, list[ModelRef]]:
        chains = {
            name: [ModelRef.parse(m) for m in models]
            for name, models in self._settings.llm.chains.items()
        }
        listed: dict[str, set[str] | None] = {}
        for provider in sorted({m.provider for ms in chains.values() for m in ms}):
            if provider not in self._settings.providers:
                self.notices.post(f"Unknown provider {provider}, sir.", "warn")
                listed[provider] = set()
                continue
            if not self._key(provider):
                self.notices.post(f"No {provider} key set, sir.", "warn")
                listed[provider] = set()
                continue
            try:
                resp = await self._client(provider).get(
                    "models", headers=self._headers(provider), timeout=self._chat_timeout("fast")
                )
                if resp.status_code >= 400:
                    self._status[provider] = "error"
                    raise httpx.HTTPError(f"HTTP {resp.status_code}")
                listed[provider] = {item["id"] for item in resp.json()["data"]}
                self._status[provider] = "ok"
            except Exception as exc:  # can't verify: keep entries
                self._status.setdefault(provider, "unverified")
                detail = redact(f"{type(exc).__name__}: {exc}")
                self.notices.post(f"Could not check {provider} models ({detail}), sir.", "warn")
                listed[provider] = None
        usable: dict[str, list[ModelRef]] = {}
        for name, models in chains.items():
            keep = []
            for ref in models:
                ids = listed.get(ref.provider)
                if ids is None or ref.model in ids:
                    keep.append(ref)
                elif self._key(ref.provider) and ref.provider in self._settings.providers:
                    self.notices.post(f"Model {ref.model} is not available, sir.", "warn")
            usable[name] = keep
        self._validated = usable
        return usable

    async def chat(
        self, chain: str, messages: list[dict], tools: list[dict] | None = None
    ) -> ChatResult:
        async def call(ref: ModelRef) -> ChatResult:
            body: dict[str, Any] = {"model": ref.model, "messages": messages, "stream": False}
            if tools:
                body["tools"] = tools
            resp = await self._post(ref, "chat/completions", body, self._chat_timeout(chain))
            message = resp.json()["choices"][0]["message"]
            return ChatResult(
                text=message.get("content") or "",
                tool_calls=_parse_tool_calls(message),
                model=ref,
            )

        return await self._first_success(chain, call)

    def embed_model(self) -> str | None:
        """First usable model of the embed chain as "provider:model", or None."""
        for m in self._chain_models("embed"):
            if m.provider in self._settings.providers and self._key(m.provider):
                return str(m)
        return None

    async def embed(self, texts: list[str], *, input_type: str = "passage") -> list[list[float]]:
        async def call(ref: ModelRef) -> list[list[float]]:
            body = {
                "model": ref.model,
                "input": texts,
                "input_type": input_type,
                "encoding_format": "float",
                "truncate": "END",
            }
            resp = await self._post(ref, "embeddings", body, self._chat_timeout("embed"))
            data = sorted(resp.json()["data"], key=lambda d: d.get("index", 0))
            vectors = [d["embedding"] for d in data]
            if len(vectors) != len(texts):
                raise ValueError("embedding count mismatch")
            return vectors

        return await self._first_success("embed", call)

    async def stream(self, chain: str, messages: list[dict]) -> AsyncIterator[str]:
        ttft = self._ttft.get(chain, DEFAULT_TTFT_TIMEOUTS["deep"])
        chunk_limit = self._chat_timeout(chain)
        errors: list[str] = []
        candidates = self._candidates(chain)
        if not candidates:
            errors.append("no models configured")
        for ref in candidates:
            body = {"model": ref.model, "messages": messages, "stream": True}
            started = False
            try:
                async with contextlib.AsyncExitStack() as stack:
                    async def open_and_first() -> tuple[str | None, AsyncIterator[str]]:
                        resp = await stack.enter_async_context(
                            self._client(ref.provider).stream(
                                "POST", "chat/completions", json=body,
                                headers=self._headers(ref.provider),
                            )
                        )
                        failed = self._classify_status(resp.status_code)
                        if failed:
                            raise failed
                        lines = resp.aiter_lines()
                        return await _next_delta(lines), lines

                    first, lines = await asyncio.wait_for(open_and_first(), ttft)
                    if first is None:
                        raise _Failed("empty stream")
                    started = True
                    yield first
                    while (piece := await asyncio.wait_for(_next_delta(lines), chunk_limit)) is not None:
                        yield piece
                    return
            except (TimeoutError, httpx.TimeoutException):
                failed = _Failed("timeout", cooldown=True)
            except httpx.TransportError as exc:
                failed = _Failed(f"connection error ({type(exc).__name__})", cooldown=True)
            except _Failed as exc:
                failed = exc
            self._note_failure(ref, failed)
            errors.append(f"{ref}: {failed.reason}")
            if started:  # text already spoken: cannot switch models mid-reply
                break
        raise self._give_up(errors)


async def _next_delta(lines: AsyncIterator[str]) -> str | None:
    """Next non-empty content delta from an SSE stream, or None at the end."""
    async for line in lines:
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if payload == "[DONE]":
            return None
        try:
            delta = json.loads(payload)["choices"][0].get("delta") or {}
        except (ValueError, KeyError, IndexError, TypeError):
            continue
        if delta.get("content"):
            return delta["content"]
    return None
