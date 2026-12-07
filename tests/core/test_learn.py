import json
import logging
import threading
from datetime import UTC, datetime, timedelta

import pytest

from jarvis_core.llm import LLMUnavailable
from jarvis_core.memory.learn import (
    FactChange, explicit_capture, learn_from_turn, remember_text, what_learned,
)
from jarvis_core.memory.store import Fact, MemoryStore
from jarvis_core.notices import NoticeBoard

LONG = "I usually nap until nine pm on Fridays these days"


class Result:
    def __init__(self, text):
        self.text, self.tool_calls, self.model = text, [], None


class FakeGateway:
    def __init__(self, reply=None, exc=None):
        self.notices = NoticeBoard()
        self.reply, self.exc = reply, exc
        self.chat_calls = []

    def embed_model(self):
        return None

    async def embed(self, texts, *, input_type="passage"):
        raise LLMUnavailable("no embed")

    async def chat(self, chain, messages, tools=None):
        self.chat_calls.append((chain, messages))
        if self.exc:
            raise self.exc
        return Result(self.reply)


def _fact(id, text, origin="learned", private=False):
    return Fact(id=id, section="S", text=text, confidence="high", source="t", private=private,
                to_confirm=False, origin=origin)


@pytest.fixture
def store(tmp_path):
    s = MemoryStore(tmp_path / "m.db")
    yield s
    s.close()


def _since():
    return datetime.now(UTC) - timedelta(minutes=1)


def test_explicit_capture_variants():
    assert explicit_capture("Jarvis remember that portraits are at 10 am") == "portraits are at 10 am"
    assert explicit_capture("jarvis, Remember: buy milk") == "buy milk"
    assert explicit_capture("Don't let me forget the passport") == "the passport"
    assert explicit_capture("dont let me forget the passport") == "the passport"
    assert explicit_capture("Note that Rayan is allergic") == "Rayan is allergic"
    assert explicit_capture("log this: shoot went well") == "shoot went well"
    assert explicit_capture("remember my sister's birthday") == "my sister's birthday"
    assert explicit_capture("what is the weather") is None
    assert explicit_capture("remember") is None
    assert explicit_capture("Jarvis, remember that ") is None


def test_remember_text_redacts_secret(store):
    f = remember_text(store, "my code is 482913")
    assert f.origin == "owner" and f.confidence == "high" and f.section == "Told to remember"
    assert f.id.startswith("owner-") and f.source.startswith("voice-")
    assert all("482913" not in x.text for x in store.facts(include_private=True))


def test_remember_text_marks_private(store):
    assert remember_text(store, "I owe Savan money").private is True


async def test_malformed_json_no_changes(store):
    gw = FakeGateway("not json {oops")
    assert await learn_from_turn(store, gw, LONG, "Noted.") == []
    assert store.fact_count() == 0


async def test_add_learned_fact_and_what_learned(store):
    gw = FakeGateway('```json\n{"add":[{"section":"Routine and habits","text":"Naps until 9 pm on Fridays"}]}\n```')
    changes = await learn_from_turn(store, gw, LONG, "Noted, sir.")
    assert len(changes) == 1 and changes[0].kind == "add"
    f = store.get_fact(changes[0].fact_id)
    assert f.origin == "learned" and f.confidence == "medium" and f.text == "Naps until 9 pm on Fridays"
    assert f.id.startswith("learned-") and not f.to_confirm
    assert what_learned(store, _since()) == changes
    assert what_learned(store, datetime.now(UTC) + timedelta(minutes=1)) == []
    chain, messages = gw.chat_calls[0]
    assert chain == "fast" and "nap" in messages[-1]["content"].lower()


async def test_update_and_retire_learned(store):
    store.upsert_fact(_fact("learned-a", "Likes tea"))
    store.upsert_fact(_fact("owner-b", "Lives in Leeds", origin="owner"))
    gw = FakeGateway(json.dumps({
        "update": [{"id": "learned-a", "text": "Likes coffee"}],
        "retire": [{"id": "owner-b", "reason": "moved"}],
    }))
    changes = await learn_from_turn(store, gw, "I switched to coffee and moved house recently", "Very good.")
    assert [c.kind for c in changes] == ["update", "retire"]
    assert store.get_fact("learned-a").text == "Likes coffee"
    assert store.get_fact("owner-b").retired
    assert changes[1].reason == "moved"
    assert what_learned(store, _since()) == changes


async def test_pack_fact_changes_ignored(store):
    store.upsert_fact(_fact("pack-1", "Original", origin="pack"))
    gw = FakeGateway(json.dumps({
        "update": [{"id": "pack-1", "text": "Hacked"}],
        "retire": [{"id": "pack-1", "reason": "x"}, {"id": "missing", "reason": "y"}],
    }))
    assert await learn_from_turn(store, gw, LONG, "Right.") == []
    f = store.get_fact("pack-1")
    assert f.text == "Original" and not f.retired


async def test_llm_unavailable_returns_empty_and_warns(store, caplog):
    gw = FakeGateway(exc=LLMUnavailable("down"))
    with caplog.at_level(logging.WARNING):
        assert await learn_from_turn(store, gw, LONG, "ok") == []
    assert caplog.records


async def test_short_or_explicit_text_skips_ai(store):
    gw = FakeGateway('{"add":[]}')
    assert await learn_from_turn(store, gw, "I like tea", "ok") == []
    assert await learn_from_turn(store, gw, "Remember that portraits are at ten am", "ok") == []
    assert gw.chat_calls == []


async def test_max_five_changes(store):
    adds = [{"section": "S", "text": f"fact number {i}"} for i in range(8)]
    gw = FakeGateway(json.dumps({"add": adds}))
    changes = await learn_from_turn(store, gw, LONG, "ok")
    assert len(changes) == 5 and store.fact_count() == 5
    assert len(what_learned(store, _since())) == 5


async def test_secrets_redacted_before_ai(store):
    gw = FakeGateway('{"add":[]}')
    await learn_from_turn(store, gw, "my code is 482913 and I like tea very much", "ok")
    assert "482913" not in gw.chat_calls[0][1][-1]["content"]


async def test_bad_shape_returns_empty(store):
    assert await learn_from_turn(store, FakeGateway('{"add":[{"text":"no section"}]}'), LONG, "ok") == []
    assert await learn_from_turn(store, FakeGateway('{"add":"nope"}'), LONG, "ok") == []


def test_pack_import_never_overwrites_learned_or_owner(store):
    store.upsert_fact(_fact("x", "mine", origin="learned"))
    assert store.upsert_fact(_fact("x", "pack text", origin="pack")) == "unchanged"
    f = store.get_fact("x")
    assert f.origin == "learned" and f.text == "mine"


def test_upsert_thread_safe(store):
    results = []

    def go():
        results.append(store.upsert_fact(_fact("same", "t")))

    ts = [threading.Thread(target=go) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert results.count("added") == 1 and store.fact_count() == 1


def test_factchange_dataclass():
    assert FactChange("add", "i", "t").reason is None


def test_remember_text_logged_for_what_learned(store):
    f = remember_text(store, "Portraits are at ten")
    since = datetime.now(UTC) - timedelta(minutes=1)
    got = what_learned(store, since)
    assert [(c.kind, c.fact_id, c.text) for c in got] == [("add", f.id, f.text)]
