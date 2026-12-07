"""Hybrid memory retrieval: FTS5 keywords + embedding cosine, fused by reciprocal rank."""
from __future__ import annotations

import logging
import re

import numpy as np

from jarvis_shared.redact import redact

from jarvis_core.memory.store import Fact, MemoryStore

BATCH = 32
TOP_N = 20
RRF_K = 60
log = logging.getLogger(__name__)
KEYWORDS_ONLY = "Memory search is running on keywords only, sir."

_PRIVATE_RE = re.compile(
    r"\b(?:owe|owed|owes|owing|money|paid|pay|pays|paycheck|paychecks|bank|savings|adhd|health"
    r"|head|feel|feeling|feelings|sad|anxiety|anxious|trust|private|memory\s+problem)\b",
    re.IGNORECASE,
)


def wants_private(query: str) -> bool:
    return _PRIVATE_RE.search(query) is not None


async def _embed_missing(
    store: MemoryStore, gateway, model: str, facts: list[Fact], cache: dict[str, np.ndarray]
) -> int:
    missing = [f for f in facts if f.id not in cache]
    for i in range(0, len(missing), BATCH):
        batch = missing[i : i + BATCH]
        vectors = await gateway.embed([f.text for f in batch], input_type="passage")
        items = {f.id: np.asarray(v, dtype=np.float32) for f, v in zip(batch, vectors, strict=True)}
        store.put_embeddings(model, items)
        cache.update(items)
    return len(missing)


async def warm_embeddings(store: MemoryStore, gateway) -> int:
    """Embed every uncached, non-retired, non-private fact (private facts are never sent to the
    embedder). Returns the count embedded."""
    model = gateway.embed_model()
    if model is None:
        return 0
    return await _embed_missing(
        store, gateway, model, store.facts(include_private=False), store.get_embeddings(model)
    )


def _unit(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v)
    return v / n if n else v


# Private facts are never embedded (R18): they can only be found by keyword search.
async def _semantic(store, gateway, query: str, facts: list[Fact]) -> list[Fact]:
    model = gateway.embed_model()
    if model is None:
        raise RuntimeError("no embed model")
    cache = store.get_embeddings(model)
    qvec = _unit(np.asarray((await gateway.embed([query], input_type="query"))[0], dtype=np.float32))
    await _embed_missing(store, gateway, model, facts, cache)
    scored: list[tuple[float, Fact]] = []
    for f in facts:
        v = cache.get(f.id)
        if v is None or v.shape != qvec.shape:
            continue
        scored.append((float(np.dot(_unit(v), qvec)), f))
    scored.sort(key=lambda t: -t[0])
    return [f for _, f in scored[:TOP_N]]


async def retrieve(
    store: MemoryStore, gateway, query: str, *,
    private_ok: bool, others_present: bool = False, k: int = 8,
) -> list[Fact]:
    include_private = private_ok and not others_present
    keyword = store.search_text(query, include_private=include_private, limit=TOP_N)
    try:
        semantic = await _semantic(store, gateway, query, store.facts(include_private=False))
    except Exception as exc:  # any embed failure: keywords alone
        log.warning("embedding failed (%s): %s", type(exc).__name__, redact(str(exc)))
        gateway.notices.post(KEYWORDS_ONLY, "warn")
        semantic = []
    scores: dict[str, float] = {}
    by_id: dict[str, Fact] = {}
    for ranking in (keyword, semantic):
        for rank, f in enumerate(ranking):
            by_id[f.id] = f
            scores[f.id] = scores.get(f.id, 0.0) + 1.0 / (RRF_K + rank + 1)
    order = sorted(scores, key=lambda i: -scores[i])
    return [by_id[i] for i in order[:k]]
