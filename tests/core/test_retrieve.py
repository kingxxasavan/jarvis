import numpy as np
import pytest

from jarvis_core.llm import LLMUnavailable
from jarvis_core.memory.retrieve import retrieve, wants_private, warm_embeddings
from jarvis_core.memory.store import Fact, MemoryStore
from jarvis_core.notices import NoticeBoard

AXES = {"alpha": 0, "beta": 1, "gamma": 2, "vessel": 1, "automobile": 0}


def _vec(text: str) -> list[float]:
    v = [0.0, 0.0, 0.0, 0.01]
    for word, i in AXES.items():
        if word in text.lower():
            v[i] = 1.0
    return v


class FakeGateway:
    def __init__(self, fail=False, model="nvidia:fake"):
        self.notices = NoticeBoard()
        self.fail = fail
        self.model = model
        self.calls: list[tuple[int, str]] = []
        self.inputs: list[str] = []

    def embed_model(self):
        return self.model

    async def embed(self, texts, *, input_type="passage"):
        self.calls.append((len(texts), input_type))
        self.inputs.extend(texts)
        if self.fail:
            raise LLMUnavailable("down")
        return [_vec(t) for t in texts]


def _fact(id, text, private=False):
    return Fact(id=id, section="S", text=text, confidence="high", source="t", private=private,
                to_confirm=False, origin="owner")


@pytest.fixture
def store(tmp_path):
    s = MemoryStore(tmp_path / "m.db")
    s.upsert_fact(_fact("a", "alpha thing about cars"))
    s.upsert_fact(_fact("b", "beta thing about boats"))
    s.upsert_fact(_fact("p", "gamma secret about savings", private=True))
    yield s
    s.close()


def ids(facts):
    return [f.id for f in facts]


async def test_semantic_match_ranks_first(store):
    # query words appear in no fact, so keyword search finds nothing; only cosine can match
    assert store.search_text("vessel", include_private=True) == []
    got = await retrieve(store, FakeGateway(), "vessel", private_ok=False)
    assert ids(got)[0] == "b"
    got = await retrieve(store, FakeGateway(), "automobile", private_ok=False)
    assert ids(got)[0] == "a"


async def test_embed_failure_falls_back_to_fts_with_one_notice(store):
    gw = FakeGateway(fail=True)
    got = await retrieve(store, gw, "boats", private_ok=False)
    await retrieve(store, gw, "boats", private_ok=False)
    assert ids(got) == ["b"]
    notes = gw.notices.recent()
    assert [n.text for n in notes] == ["Memory search is running on keywords only, sir."]
    assert notes[0].level == "warn"


async def test_no_embed_model_falls_back(store):
    gw = FakeGateway(model=None)
    assert ids(await retrieve(store, gw, "cars", private_ok=False)) == ["a"]
    assert len(gw.notices.recent()) == 1


async def test_private_gating(store):
    q = "gamma savings"
    assert "p" not in ids(await retrieve(store, FakeGateway(), q, private_ok=False))
    assert "p" in ids(await retrieve(store, FakeGateway(), q, private_ok=True))
    assert "p" not in ids(await retrieve(store, FakeGateway(), q, private_ok=True, others_present=True))
    # fallback path is gated too
    assert "p" not in ids(await retrieve(store, FakeGateway(fail=True), q, private_ok=True, others_present=True))


async def test_private_facts_never_embedded_but_found_by_keyword(store):
    gw = FakeGateway()
    got = await retrieve(store, gw, "savings", private_ok=True)
    assert ids(got)[0] == "p"  # found via the keyword list only
    assert "gamma secret about savings" not in gw.inputs
    assert "p" not in store.get_embeddings("nvidia:fake")
    await warm_embeddings(store, gw)
    assert "gamma secret about savings" not in gw.inputs
    assert "p" not in store.get_embeddings("nvidia:fake")


async def test_embeddings_cached_and_typed(store):
    gw = FakeGateway()
    await retrieve(store, gw, "alpha", private_ok=False)
    assert (1, "query") in gw.calls and (2, "passage") in gw.calls
    gw.calls.clear()
    await retrieve(store, gw, "alpha", private_ok=False)
    assert gw.calls == [(1, "query")]
    assert set(store.get_embeddings("nvidia:fake")) == {"a", "b"}


async def test_batches_of_32_and_warm(tmp_path):
    s = MemoryStore(tmp_path / "m.db")
    for i in range(70):
        s.upsert_fact(_fact(f"f{i}", f"fact number {i}", private=(i == 0)))
    gw = FakeGateway()
    assert await warm_embeddings(s, gw) == 69  # f0 is private: never embedded
    assert [c[0] for c in gw.calls] == [32, 32, 5]
    assert "fact number 0" not in gw.inputs
    assert await warm_embeddings(s, gw) == 0
    s.close()


async def test_mismatched_vector_length_ignored(store):
    # stale 5-d vector for "a": zero-padding the query would match it perfectly (tie, and "a"
    # sorts before "b"), so if it were scored it would rank first.
    stale = np.array([0.0, 1.0, 0.0, 0.01, 0.0], dtype=np.float32)
    store.put_embeddings("nvidia:fake", {"a": stale})
    got = await retrieve(store, FakeGateway(), "vessel", private_ok=False)
    assert ids(got) == ["b"]


def test_store_embedding_and_facts_methods(store):
    store.put_embeddings("m", {"a": np.array([1, 2, 3], dtype=np.float32)})
    got = store.get_embeddings("m")
    assert got["a"].dtype == np.float32 and got["a"].tolist() == [1.0, 2.0, 3.0]
    assert store.get_embeddings("other") == {}
    assert ids(store.facts(include_private=False)) == ["a", "b"]
    assert ids(store.facts(include_private=True)) == ["a", "b", "p"]
    store.retire_fact("b", "x")
    assert ids(store.facts(include_private=True)) == ["a", "p"]


@pytest.mark.parametrize("text,expected", [
    ("how much do I owe Deval", True),
    ("what's due", False),
    ("ahead of schedule", False),
    ("I have a memory problem", True),
    ("my HEALTH", True),
    ("what's in my head", True),
    ("when is my paycheck", True),
    ("I am anxious", True),
    ("she is feeling low", True),
    ("memory   problem again", True),
    ("memory lane", False),
])
def test_wants_private(text, expected):
    assert wants_private(text) is expected
