"""Tool registry and the core tools (memory and clock)."""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from jarvis_shared.redact import redact

from jarvis_core.memory.learn import remember_text, what_learned
from jarvis_core.memory.retrieve import retrieve, wants_private
from jarvis_core.memory.store import MemoryStore

log = logging.getLogger(__name__)
TZ = ZoneInfo("America/New_York")
NOT_WIRED = "That runs on a machine that isn't wired up yet."


def local_now() -> datetime:
    return datetime.now(TZ)


def format_now(dt: datetime) -> str:
    """e.g. 'Sunday, 6 December, 3:05 pm'."""
    if dt.tzinfo is not None:
        dt = dt.astimezone(TZ)
    hour = dt.hour % 12 or 12
    return f"{dt:%A}, {dt.day} {dt:%B}, {hour}:{dt:%M} {'am' if dt.hour < 12 else 'pm'}"


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, tuple[dict, Callable[..., Awaitable[Any]], bool, str]] = {}

    def register(
        self, name: str, schema: dict, fn: Callable[..., Awaitable[Any]], *,
        yes_first: bool = False, runs_on: Literal["core", "pc", "lenovo"] = "core",
    ) -> None:
        self._tools[name] = (schema, fn, yes_first, runs_on)

    def specs(self) -> list[dict]:
        return [
            {"type": "function", "function": {"name": name, **schema}}
            for name, (schema, _, _, _) in self._tools.items()
        ]

    async def call(self, name: str, args: dict) -> Any:
        entry = self._tools.get(name)
        if entry is None:
            return {"error": "unknown tool"}
        _, fn, yes_first, runs_on = entry
        if yes_first:
            return {"needs_yes": True}
        if runs_on != "core":
            return {"error": NOT_WIRED}
        try:
            return await fn(**(args or {}))
        except Exception as exc:  # tool failures go back to the model, never crash the turn
            log.warning("tool %s failed (%s)", name, type(exc).__name__)
            return {"error": redact(str(exc))}


def _obj(properties: dict | None = None, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": properties or {}, "required": required or []}


def register_core_tools(
    registry: ToolRegistry, store: MemoryStore, gateway, *,
    now: Callable[[], datetime] | None = None,
) -> None:
    clock = now or local_now

    async def remember(text: str) -> dict:
        remember_text(store, text)
        return {"saved": True}

    async def recall(query: str) -> dict:
        facts = await retrieve(
            store, gateway, query, private_ok=wants_private(query), others_present=False
        )
        return {"facts": [f.text for f in facts]}

    async def what_have_you_learned() -> dict:
        changes = what_learned(store, since=clock() - timedelta(days=7))
        return {"changes": [
            {"kind": c.kind, "text": c.text, **({"reason": c.reason} if c.reason else {})}
            for c in changes
        ]}

    async def time_now() -> dict:
        return {"now": format_now(clock())}

    registry.register("remember", {
        "description": "Save something the owner asked you to remember.",
        "parameters": _obj({"text": {"type": "string", "description": "What to remember."}}, ["text"]),
    }, remember)
    registry.register("recall", {
        "description": "Look up what you know about the owner, his people or his life.",
        "parameters": _obj({"query": {"type": "string", "description": "What to look for."}}, ["query"]),
    }, recall)
    registry.register("what_have_you_learned", {
        "description": "List what you have learned or changed in memory over the past week.",
        "parameters": _obj(),
    }, what_have_you_learned)
    registry.register("time_now", {
        "description": "Get the current local date and time.",
        "parameters": _obj(),
    }, time_now)
