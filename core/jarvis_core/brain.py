"""The brain: persona + memory + tool loop, speaking sentence by sentence."""
from __future__ import annotations

import asyncio
import json
import logging
from collections import deque
from collections.abc import AsyncIterator, Callable
from datetime import datetime
from pathlib import Path

from jarvis_shared.redact import redact
from jarvis_shared.speech_text import split_sentences, to_speech

from jarvis_core.llm import LLMUnavailable
from jarvis_core.memory.learn import explicit_capture, learn_from_turn, remember_text
from jarvis_core.memory.retrieve import retrieve, wants_private
from jarvis_core.memory.store import MemoryStore
from jarvis_core.tools import ToolRegistry, format_now, local_now

log = logging.getLogger(__name__)
MAX_ROUNDS = 6
MAX_EXCHANGES = 20
WENT_WRONG = "Something went wrong on my end, sir."
GAVE_UP = "I couldn't finish that one, sir."
FAMILY = {"owner", "mother", "father", "brother", "sister", "grandmother", "grandfather",
          "aunt", "uncle", "cousin", "family"}


class Session:
    """One shared history for the owner: the last 20 exchanges, across devices."""

    def __init__(self) -> None:
        self._exchanges: deque[tuple[str, str]] = deque(maxlen=MAX_EXCHANGES)

    def add(self, user: str, assistant: str) -> None:
        self._exchanges.append((user, assistant))

    def messages(self) -> list[dict]:
        out: list[dict] = []
        for user, assistant in self._exchanges:
            out.append({"role": "user", "content": user})
            out.append({"role": "assistant", "content": assistant})
        return out


class Brain:
    def __init__(
        self, gateway, store: MemoryStore, registry: ToolRegistry, persona_path: Path, *,
        now: Callable[[], datetime] | None = None, max_rounds: int = MAX_ROUNDS,
    ) -> None:
        self.gateway, self.store, self.registry = gateway, store, registry
        self.persona_path = Path(persona_path)
        self._persona = self.persona_path.read_text(encoding="utf-8")
        self._now = now or local_now
        self.max_rounds = max_rounds
        self._tasks: set[asyncio.Task] = set()

    def _people_lines(self) -> list[str]:
        lines = []
        for p in self.store.people():
            if p.get("relation") not in FAMILY:
                continue
            call = ", ".join(p.get("call_them") or []) or p.get("name", "")
            lines.append(f"{p.get('name')} ({p.get('relation')}); call them: {call}")
        return lines

    def _system_prompt(self, facts, saved: str | None = None) -> str:
        parts = [
            self._persona,
            f"\nNow: {format_now(self._now())}",
            "\nPeople: " + "; ".join(self._people_lines()),
        ]
        if facts:
            parts.append("\nThings you know that may matter:\n" + "\n".join(f.text for f in facts))
        if saved:
            parts.append(f"\nAlready saved to memory: {saved}. Just confirm briefly.")
        return "".join(parts)

    def _track(self, task: asyncio.Task) -> None:
        self._tasks.add(task)

        def done(t: asyncio.Task) -> None:
            self._tasks.discard(t)
            if not t.cancelled() and t.exception() is not None:
                log.warning("learning failed (%s)", type(t.exception()).__name__)

        task.add_done_callback(done)

    async def respond(self, text: str, session: Session, *, device: str) -> AsyncIterator[str]:
        try:
            chunks, redacted, final = await self._think(text, session)
        except LLMUnavailable as exc:
            yield exc.spoken
            return
        except Exception as exc:
            log.warning("turn failed (%s): %s", type(exc).__name__, redact(str(exc)))
            yield WENT_WRONG
            return
        if not chunks:
            yield GAVE_UP
            return
        # Record before speaking so an interrupted reply is still remembered.
        session.add(redacted, final)
        self._track(asyncio.create_task(learn_from_turn(self.store, self.gateway, redacted, final)))
        for chunk in chunks:
            yield chunk

    async def _think(self, text: str, session: Session) -> tuple[list[str], str, str]:
        redacted = redact(text)
        saved = explicit_capture(redacted)
        if saved:
            remember_text(self.store, saved)
        facts = await retrieve(
            self.store, self.gateway, redacted,
            private_ok=wants_private(redacted), others_present=False,
        )
        messages: list[dict] = [{"role": "system", "content": self._system_prompt(facts, saved)}]
        messages += session.messages()
        messages.append({"role": "user", "content": redacted})
        for _ in range(self.max_rounds):
            res = await self.gateway.chat("fast", messages, tools=self.registry.specs())
            if not res.tool_calls:
                final = res.text
                spoken = [s for s in split_sentences(to_speech(final)) if s]
                return spoken, redacted, final
            messages.append({
                "role": "assistant", "content": res.text or None,
                "tool_calls": [
                    {"id": c.id, "type": "function",
                     "function": {"name": c.name, "arguments": json.dumps(c.args)}}
                    for c in res.tool_calls
                ],
            })
            for c in res.tool_calls:
                result = await self.registry.call(c.name, c.args)
                messages.append({
                    "role": "tool", "tool_call_id": c.id,
                    "content": json.dumps(result, default=str),
                })
        return [], redacted, ""
