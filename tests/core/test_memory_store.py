import json
import shutil
from pathlib import Path

import pytest

from jarvis_core.memory.pack_import import ImportReport, import_pack
from jarvis_core.memory.store import Fact, MemoryStore

FIXTURES = Path(__file__).parent / "fixtures"
PRIVATE_ID = "private-savan-said-remember-everything-006"


@pytest.fixture
def pack(tmp_path):
    d = tmp_path / "pack"
    d.mkdir()
    for name in ("pack.json", "people.json"):
        shutil.copy(FIXTURES / name, d / name)
    return d


@pytest.fixture
def pack_facts():
    return json.loads((FIXTURES / "pack.json").read_text(encoding="utf-8"))["facts"]


@pytest.fixture
def store(tmp_path):
    s = MemoryStore(tmp_path / "sub" / "dir" / "mem.db")
    yield s
    s.close()


def _fact(id="f1", text="The sky is blue", **kw):
    base = dict(section="S", confidence="high", source="t", private=False,
                to_confirm=False, origin="owner", retired=False, updated="")
    base.update(kw)
    return Fact(id=id, text=text, **base)


def _edit_pack(pack, fn):
    p = pack / "pack.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    fn(data["facts"])
    p.write_text(json.dumps(data), encoding="utf-8")


def test_first_import_counts(store, pack, pack_facts):
    r = import_pack(store, pack)
    assert isinstance(r, ImportReport)
    assert r.added == len(pack_facts) == 174
    assert r.updated == r.unchanged == r.retired == 0
    assert store.fact_count() == 174
    assert store.get_fact("identity-000").origin == "pack"


def test_reimport_is_idempotent(store, pack, pack_facts):
    import_pack(store, pack)
    r = import_pack(store, pack)
    assert r.added == r.updated == r.retired == 0
    assert r.unchanged == len(pack_facts)


def test_edited_fact_updates(store, pack, pack_facts):
    import_pack(store, pack)
    _edit_pack(pack, lambda fs: fs[0].__setitem__("text", "Brand new text zebra"))
    r = import_pack(store, pack)
    assert r.updated == 1 and r.added == 0
    assert store.get_fact(pack_facts[0]["id"]).text == "Brand new text zebra"
    assert [f.id for f in store.search_text("zebra")] == [pack_facts[0]["id"]]


def test_removed_pack_fact_retired_but_learned_kept(store, pack, pack_facts):
    import_pack(store, pack)
    store.upsert_fact(_fact("learned-1", "likes tea", origin="learned"))
    store.upsert_fact(_fact("owner-1", "likes jam", origin="owner"))
    gone = pack_facts[1]["id"]
    _edit_pack(pack, lambda fs: fs.pop(1))
    r = import_pack(store, pack)
    assert r.retired == 1 and r.added == 0
    assert store.get_fact(gone).retired is True
    assert store.get_fact("learned-1").retired is False
    assert store.get_fact("owner-1").retired is False
    # second import does not re-retire
    assert import_pack(store, pack).retired == 0


def test_retired_pack_fact_unretired_when_back(store, pack, pack_facts):
    import_pack(store, pack)
    original = (pack / "pack.json").read_text(encoding="utf-8")
    _edit_pack(pack, lambda fs: fs.pop(1))
    import_pack(store, pack)
    (pack / "pack.json").write_text(original, encoding="utf-8")
    r = import_pack(store, pack)
    assert r.updated == 1
    assert store.get_fact(pack_facts[1]["id"]).retired is False


def test_private_hidden_by_default(store, pack):
    import_pack(store, pack)
    assert store.get_fact(PRIVATE_ID).private
    assert all(not f.private for f in store.search_text("owes Deval"))
    assert PRIVATE_ID not in [f.id for f in store.search_text("owe")]


def test_private_found_when_allowed(store, pack):
    import_pack(store, pack)
    ids = [f.id for f in store.search_text("owe", include_private=True)]
    assert PRIVATE_ID in ids


def test_people_imported(store, pack):
    import_pack(store, pack)
    assert store.person("deval")["name"] == "Deval Patel"
    people = json.loads((FIXTURES / "people.json").read_text(encoding="utf-8"))["people"]
    assert store.person("deval") == next(p for p in people if p["id"] == "deval")
    assert {p["id"] for p in store.people()} == {p["id"] for p in people}
    assert store.person("nobody") is None


def test_people_replaced_wholesale(store, pack):
    import_pack(store, pack)
    p = pack / "people.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    data["people"] = data["people"][:2]
    p.write_text(json.dumps(data), encoding="utf-8")
    import_pack(store, pack)
    assert len(store.people()) == 2


def test_punctuation_query_does_not_raise(store):
    store.upsert_fact(_fact("d1", "Rent is due on Friday"))
    assert [f.id for f in store.search_text("what's due?")] == ["d1"]
    assert store.search_text("?!'\"()*") == []
    assert store.search_text("") == []


def test_retired_fact_not_searched(store):
    store.upsert_fact(_fact("r1", "pineapple pizza"))
    assert len(store.search_text("pineapple")) == 1
    store.retire_fact("r1", "gone")
    assert store.search_text("pineapple") == []
    assert store.get_fact("r1").retired is True


def test_upsert_results(store):
    f = _fact()
    assert store.upsert_fact(f) == "added"
    assert store.upsert_fact(f) == "unchanged"
    assert store.upsert_fact(_fact(text="The sky is grey")) == "updated"
    assert store.upsert_fact(_fact(text="The sky is grey", confidence="low")) == "updated"
    store.retire_fact("f1", "x")
    assert store.upsert_fact(_fact(text="The sky is grey", confidence="low")) == "updated"
    assert store.get_fact("f1").retired is False
    assert store.get_fact("f1").updated  # ISO timestamp set by store


def test_secret_code_never_stored(store):
    store.upsert_fact(_fact("c1", "remember my code is 482913", origin="owner"))
    assert "482913" not in store.get_fact("c1").text
    assert store.search_text("482913") == []
    # idempotent against redacted text
    assert store.upsert_fact(_fact("c1", "remember my code is 482913", origin="owner")) == "unchanged"


def test_episode_redacted(store):
    store.add_episode("chat", "my code is 482913 ok", device="pc")
    rows = store._db.execute("SELECT kind, text, device FROM episodes").fetchall()
    assert len(rows) == 1 and "482913" not in rows[0][1] and rows[0][2] == "pc"


def test_embeddings_table_and_pragmas(store):
    cols = [r[1] for r in store._db.execute("PRAGMA table_info(embeddings)")]
    assert cols == ["fact_id", "model", "vector"]
    assert store._db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert store._db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
