"""Idempotent import of the memory pack (pack.json, people.json) into a MemoryStore."""
import json
from dataclasses import dataclass
from pathlib import Path

from jarvis_core.memory.store import Fact, MemoryStore


@dataclass(frozen=True)
class ImportReport:
    added: int = 0
    updated: int = 0
    unchanged: int = 0
    retired: int = 0


def import_pack(store: MemoryStore, pack_dir: Path) -> ImportReport:
    pack_dir = Path(pack_dir)
    pack = json.loads((pack_dir / "pack.json").read_text(encoding="utf-8"))
    people = json.loads((pack_dir / "people.json").read_text(encoding="utf-8"))
    counts = {"added": 0, "updated": 0, "unchanged": 0}
    seen: set[str] = set()
    for raw in pack["facts"]:
        seen.add(raw["id"])
        fact = Fact(
            id=raw["id"], section=raw["section"], text=raw["text"],
            confidence=raw.get("confidence"), source=raw.get("source"),
            private=bool(raw.get("private", False)), to_confirm=bool(raw.get("to_confirm", False)),
            origin="pack",
        )
        counts[store.upsert_fact(fact)] += 1
    retired = 0
    for fact_id in store.pack_fact_ids():
        if fact_id not in seen:
            store.retire_fact(fact_id, "removed from pack")
            retired += 1
    store.replace_people(people["people"])
    return ImportReport(retired=retired, **counts)
