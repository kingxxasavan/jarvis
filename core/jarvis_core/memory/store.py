"""SQLite memory store: facts (with FTS5 search), people, episodes and embeddings."""
import json
import re
import sqlite3
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import numpy as np

from jarvis_shared.redact import redact

Origin = Literal["pack", "learned", "owner"]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS facts (
    id TEXT PRIMARY KEY,
    section TEXT NOT NULL,
    text TEXT NOT NULL,
    confidence TEXT,
    source TEXT,
    private INTEGER NOT NULL DEFAULT 0,
    to_confirm INTEGER NOT NULL DEFAULT 0,
    origin TEXT NOT NULL,
    retired INTEGER NOT NULL DEFAULT 0,
    retire_reason TEXT,
    updated TEXT NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS facts_fts USING fts5(
    text, content='facts', content_rowid='rowid', tokenize='porter unicode61'
);
CREATE TRIGGER IF NOT EXISTS facts_ai AFTER INSERT ON facts BEGIN
    INSERT INTO facts_fts(rowid, text) VALUES (new.rowid, new.text);
END;
CREATE TRIGGER IF NOT EXISTS facts_ad AFTER DELETE ON facts BEGIN
    INSERT INTO facts_fts(facts_fts, rowid, text) VALUES ('delete', old.rowid, old.text);
END;
CREATE TRIGGER IF NOT EXISTS facts_au AFTER UPDATE ON facts BEGIN
    INSERT INTO facts_fts(facts_fts, rowid, text) VALUES ('delete', old.rowid, old.text);
    INSERT INTO facts_fts(rowid, text) VALUES (new.rowid, new.text);
END;
CREATE TABLE IF NOT EXISTS people (id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS episodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    device TEXT
);
CREATE TABLE IF NOT EXISTS embeddings (
    fact_id TEXT NOT NULL REFERENCES facts(id) ON DELETE CASCADE,
    model TEXT NOT NULL,
    vector BLOB NOT NULL,
    PRIMARY KEY (fact_id, model)
);
"""

_COLUMNS = "id, section, text, confidence, source, private, to_confirm, origin, retired, updated"
_WORD = re.compile(r"\w+")


@dataclass(frozen=True)
class Fact:
    id: str
    section: str
    text: str
    confidence: str | None
    source: str | None
    private: bool
    to_confirm: bool
    origin: Origin
    retired: bool = False
    updated: str = ""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _to_fact(row: tuple) -> Fact:
    return Fact(
        id=row[0], section=row[1], text=row[2], confidence=row[3], source=row[4],
        private=bool(row[5]), to_confirm=bool(row[6]), origin=row[7],
        retired=bool(row[8]), updated=row[9],
    )


def _match_query(query: str) -> str:
    return " OR ".join(f'"{t}"' for t in _WORD.findall(query))


class MemoryStore:
    def __init__(self, path: Path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA foreign_keys=ON")
        self._db.executescript(_SCHEMA)
        self._db.commit()

    def close(self) -> None:
        self._db.close()

    def get_fact(self, id: str) -> Fact | None:
        row = self._db.execute(f"SELECT {_COLUMNS} FROM facts WHERE id=?", (id,)).fetchone()
        return _to_fact(row) if row else None

    def fact_count(self) -> int:
        return self._db.execute("SELECT COUNT(*) FROM facts").fetchone()[0]

    def upsert_fact(self, f: Fact) -> Literal["added", "updated", "unchanged"]:
        with self._lock:
            return self._upsert(f)

    def _upsert(self, f: Fact) -> Literal["added", "updated", "unchanged"]:
        text = redact(f.text)
        old = self.get_fact(f.id)
        if old is None:
            self._db.execute(
                f"INSERT INTO facts ({_COLUMNS}) VALUES (?,?,?,?,?,?,?,?,0,?)",
                (f.id, f.section, text, f.confidence, f.source, int(f.private),
                 int(f.to_confirm), f.origin, _now()),
            )
            self._db.commit()
            return "added"
        if f.origin == "pack" and old.origin in ("learned", "owner"):
            return "unchanged"  # a pack import never overwrites what Jarvis or the owner wrote
        same = (
            not old.retired and old.section == f.section and old.text == text
            and old.confidence == f.confidence and old.source == f.source
            and old.private == f.private and old.to_confirm == f.to_confirm
            and old.origin == f.origin
        )
        if same:
            return "unchanged"
        self._db.execute(
            "UPDATE facts SET section=?, text=?, confidence=?, source=?, private=?, to_confirm=?,"
            " origin=?, retired=0, retire_reason=NULL, updated=? WHERE id=?",
            (f.section, text, f.confidence, f.source, int(f.private), int(f.to_confirm),
             f.origin, _now(), f.id),
        )
        self._db.commit()
        return "updated"

    def retire_fact(self, id: str, reason: str) -> None:
        self._db.execute(
            "UPDATE facts SET retired=1, retire_reason=?, updated=? WHERE id=?",
            (reason, _now(), id),
        )
        self._db.commit()

    def pack_fact_ids(self) -> list[str]:
        """Ids of non-retired facts that came from the memory pack."""
        rows = self._db.execute("SELECT id FROM facts WHERE origin='pack' AND retired=0")
        return [r[0] for r in rows]

    def search_text(self, query: str, *, include_private: bool = False, limit: int = 20) -> list[Fact]:
        match = _match_query(query)
        if not match:
            return []
        cols = ", ".join(f"f.{c.strip()}" for c in _COLUMNS.split(","))
        sql = (
            f"SELECT {cols} FROM facts_fts JOIN facts f ON f.rowid = facts_fts.rowid "
            "WHERE facts_fts MATCH ? AND f.retired=0"
        )
        if not include_private:
            sql += " AND f.private=0"
        sql += " ORDER BY bm25(facts_fts) LIMIT ?"
        return [_to_fact(r) for r in self._db.execute(sql, (match, limit))]

    def facts(self, *, include_private: bool) -> list[Fact]:
        """All non-retired facts, optionally including private ones."""
        sql = f"SELECT {_COLUMNS} FROM facts WHERE retired=0"
        if not include_private:
            sql += " AND private=0"
        return [_to_fact(r) for r in self._db.execute(sql + " ORDER BY rowid")]

    def get_embeddings(self, model: str) -> dict[str, np.ndarray]:
        rows = self._db.execute("SELECT fact_id, vector FROM embeddings WHERE model=?", (model,))
        return {fid: np.frombuffer(blob, dtype=np.float32) for fid, blob in rows}

    def put_embeddings(self, model: str, items: dict[str, np.ndarray]) -> None:
        with self._db:
            self._db.executemany(
                "INSERT OR REPLACE INTO embeddings (fact_id, model, vector) VALUES (?,?,?)",
                [(fid, model, np.asarray(v, dtype=np.float32).tobytes()) for fid, v in items.items()],
            )

    def replace_people(self, people: list[dict]) -> None:
        with self._db:
            self._db.execute("DELETE FROM people")
            self._db.executemany(
                "INSERT INTO people (id, data) VALUES (?, ?)",
                [(p["id"], json.dumps(p)) for p in people],
            )

    def people(self) -> list[dict]:
        return [json.loads(r[0]) for r in self._db.execute("SELECT data FROM people ORDER BY rowid")]

    def person(self, id: str) -> dict | None:
        row = self._db.execute("SELECT data FROM people WHERE id=?", (id,)).fetchone()
        return json.loads(row[0]) if row else None

    def add_episode(self, kind: str, text: str, device: str | None = None) -> None:
        self._db.execute(
            "INSERT INTO episodes (ts, kind, text, device) VALUES (?,?,?,?)",
            (_now(), kind, redact(text), device),
        )
        self._db.commit()

    def episodes(self, kind: str, since: datetime) -> list[dict]:
        """Episodes of one kind at or after `since` (naive means UTC), oldest first."""
        if since.tzinfo is None:
            since = since.replace(tzinfo=UTC)
        rows = self._db.execute(
            "SELECT ts, kind, text, device FROM episodes WHERE kind=? ORDER BY id", (kind,)
        )
        return [
            {"ts": ts, "kind": k, "text": text, "device": device}
            for ts, k, text, device in rows
            if datetime.fromisoformat(ts) >= since
        ]
