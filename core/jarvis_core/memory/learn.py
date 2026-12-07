"""Learning from conversation: explicit "remember" captures and AI-proposed fact changes."""
from __future__ import annotations

import json
import logging
import re
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Literal

from jarvis_shared.redact import redact

from jarvis_core.memory.retrieve import retrieve, wants_private
from jarvis_core.memory.store import Fact, MemoryStore

log = logging.getLogger(__name__)

MAX_CHANGES = 5
MIN_WORDS = 4
CAPTURE_SECTION = "Told to remember"
_LEARNABLE = ("learned", "owner")

_TRIGGERS = re.compile(
    r"^(?:remember\s+that|don'?t\s+let\s+me\s+forget|note\s+that|log\s+this|remember)\b",
    re.IGNORECASE,
)
_LEAD = re.compile(r"^\s*jarvis\b[\s,]*", re.IGNORECASE)

_SYSTEM = (
    "You maintain a personal memory of durable facts about the owner. From the conversation turn "
    "and the related stored facts, decide what is newly learned. Return ONLY JSON of the form "
    '{"add":[{"section":"...","text":"..."}],"update":[{"id":"...","text":"..."}],'
    '"retire":[{"id":"...","reason":"..."}]}. Use empty lists when nothing new is learned. '
    "Only durable facts about the owner; never secrets, passwords, codes or card numbers."
)


@dataclass(frozen=True)
class FactChange:
    kind: Literal["add", "update", "retire"]
    fact_id: str
    text: str
    reason: str | None = None


def explicit_capture(text: str) -> str | None:
    rest = _LEAD.sub("", text.strip(), count=1)
    m = _TRIGGERS.match(rest)
    if not m:
        return None
    remainder = rest[m.end():].lstrip(" \t\r\n:,").strip()
    return remainder or None


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


def remember_text(store: MemoryStore, text: str) -> Fact:
    text = redact(text)
    fact = Fact(
        id=f"owner-{uuid.uuid4().hex[:12]}", section=CAPTURE_SECTION, text=text,
        confidence="high", source=f"voice-{_stamp()}", private=wants_private(text),
        to_confirm=False, origin="owner",
    )
    store.upsert_fact(fact)
    saved = store.get_fact(fact.id) or fact
    store.add_episode("memory_change", json.dumps(asdict(FactChange("add", saved.id, saved.text))))
    return saved


def _parse(raw: str) -> dict:
    s = raw.strip()
    s = re.sub(r"```(?:json)?", "", s)
    start, end = s.find("{"), s.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object")
    data = json.loads(s[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("not an object")
    out = {}
    for key, fields in (("add", ("section", "text")), ("update", ("id", "text")),
                        ("retire", ("id",))):
        items = data.get(key) or []
        if not isinstance(items, list):
            raise ValueError(f"{key} is not a list")
        for it in items:
            if not isinstance(it, dict) or not all(isinstance(it.get(k), str) and it[k].strip()
                                                    for k in fields):
                raise ValueError(f"bad {key} item")
        out[key] = items
    return out


async def learn_from_turn(store: MemoryStore, gateway, owner_text: str, reply_text: str) -> list[FactChange]:
    owner_text, reply_text = redact(owner_text), redact(reply_text)
    if len(owner_text.split()) < MIN_WORDS or explicit_capture(owner_text) is not None:
        return []
    try:
        related = await retrieve(
            store, gateway, owner_text, private_ok=wants_private(owner_text),
            others_present=False, k=8,
        )
        known = "\n".join(f"- {f.id}: {f.text}" for f in related) or "(none)"
        user = f"Owner said: {owner_text}\nJarvis replied: {reply_text}\n\nRelated stored facts:\n{known}"
        result = await gateway.chat(
            "fast", [{"role": "system", "content": _SYSTEM}, {"role": "user", "content": user}]
        )
        proposal = _parse(result.text)
    except Exception as exc:  # LLMUnavailable, bad JSON, anything: learning is best-effort
        log.warning("learning skipped (%s): %s", type(exc).__name__, redact(str(exc)))
        return []

    changes: list[FactChange] = []

    def room() -> bool:
        return len(changes) < MAX_CHANGES

    for it in proposal["add"]:
        if not room():
            break
        text = redact(it["text"].strip())
        fact = Fact(
            id=f"learned-{uuid.uuid4().hex[:12]}", section=it["section"].strip(), text=text,
            confidence="medium", source=f"conversation-{_stamp()}", private=wants_private(text),
            to_confirm=False, origin="learned",
        )
        store.upsert_fact(fact)
        changes.append(FactChange("add", fact.id, text, None))
    for it in proposal["update"]:
        if not room():
            break
        old = store.get_fact(it["id"])
        if old is None or old.retired or old.origin not in _LEARNABLE:
            continue
        text = redact(it["text"].strip())
        store.upsert_fact(Fact(
            id=old.id, section=old.section, text=text, confidence=old.confidence,
            source=f"conversation-{_stamp()}", private=old.private or wants_private(text),
            to_confirm=old.to_confirm, origin=old.origin,
        ))
        changes.append(FactChange("update", old.id, text, None))
    for it in proposal["retire"]:
        if not room():
            break
        old = store.get_fact(it["id"])
        if old is None or old.retired or old.origin not in _LEARNABLE:
            continue
        reason = redact(str(it.get("reason") or "").strip()) or None
        store.retire_fact(old.id, reason or "retired in conversation")
        changes.append(FactChange("retire", old.id, old.text, reason))

    for c in changes:
        store.add_episode("memory_change", json.dumps(asdict(c)))
    return changes


def what_learned(store: MemoryStore, since: datetime) -> list[FactChange]:
    out = []
    for ep in store.episodes("memory_change", since):
        try:
            out.append(FactChange(**json.loads(ep["text"])))
        except (ValueError, TypeError):
            log.warning("unreadable memory_change episode")
    return out
