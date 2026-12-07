import asyncio
import json
import shutil
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from jarvis_core.brain import Brain, Session
from jarvis_core.llm import ChatResult, LLMUnavailable, ModelRef, ToolCall
from jarvis_core.memory.pack_import import import_pack
from jarvis_core.memory.store import MemoryStore
from jarvis_core.notices import NoticeBoard
from jarvis_core.tools import ToolRegistry, register_core_tools

FIXTURES = Path(__file__).parent / "fixtures"
PERSONA = Path(__file__).parents[2] / "core" / "jarvis_core" / "persona.md"
MODEL = ModelRef("t", "m")
NOW = datetime(2026, 12, 6, 15, 5, tzinfo=ZoneInfo("America/New_York"))
EMPTY_LEARN = '{"add":[],"update":[],"retire":[]}'


def reply(text="", calls=()):
    return ChatResult(text, list(calls), MODEL)


class FakeGateway:
    def __init__(self, script):
        self.notices = NoticeBoard()
        self.script = list(script)
        self.fast_calls = []

    def embed_model(self):
        return None

    async def embed(self, texts, *, input_type="passage"):
        raise LLMUnavailable()

    async def chat(self, chain, messages, tools=None):
        if tools is None:  # learning pass
            return reply(EMPTY_LEARN)
        self.fast_calls.append([dict(m) for m in messages])
        item = self.script.pop(0) if self.script else self.script_default()
        if isinstance(item, Exception):
            raise item
        return item

    def script_default(self):
        return reply("", [ToolCall("x", "time_now", {})])


@pytest.fixture
def store(tmp_path):
    pack = tmp_path / "pack"
    pack.mkdir()
    for name in ("pack.json", "people.json"):
        shutil.copy(FIXTURES / name, pack / name)
    s = MemoryStore(tmp_path / "m.db")
    import_pack(s, pack)
    yield s
    s.close()


def make(store, script):
    gw = FakeGateway(script)
    reg = ToolRegistry()
    register_core_tools(reg, store, gw, now=lambda: NOW)
    return gw, reg, Brain(gw, store, reg, PERSONA, now=lambda: NOW)


async def collect(brain, text, session=None, device="pc"):
    return [s async for s in brain.respond(text, session or Session(), device=device)]


async def test_recall_tool_then_final(store):
    gw, reg, brain = make(store, [
        reply("", [ToolCall("c1", "recall", {"query": "Deval"})]),
        reply("Your brother Deval is the annoying one, sir. Shall I say more?"),
    ])
    out = await collect(brain, "Who is Deval?")
    assert out == ["Your brother Deval is the annoying one, sir.", "Shall I say more?"]
    tool_msgs = [m for m in gw.fast_calls[1] if m["role"] == "tool"]
    assert tool_msgs[0]["tool_call_id"] == "c1"
    assert "Deval" in json.loads(tool_msgs[0]["content"])["facts"][0]
    assistant = [m for m in gw.fast_calls[1] if m.get("tool_calls")][0]
    assert assistant["tool_calls"][0]["function"]["arguments"] == '{"query": "Deval"}'


async def test_max_rounds(store):
    gw, reg, brain = make(store, [])
    assert await collect(brain, "loop forever") == ["I couldn't finish that one, sir."]
    assert len(gw.fast_calls) == 6


async def test_llm_unavailable(store):
    gw, reg, brain = make(store, [LLMUnavailable()])
    s = Session()
    assert await collect(brain, "hello", s) == [LLMUnavailable.spoken]
    assert s.messages() == []
    await asyncio.sleep(0)
    assert brain._tasks == set()


async def test_unavailable_mid_loop(store):
    gw, reg, brain = make(store, [reply("", [ToolCall("c", "time_now", {})]), LLMUnavailable()])
    assert await collect(brain, "time?") == [LLMUnavailable.spoken]


async def test_system_prompt_and_private_gating(store):
    gw, reg, brain = make(store, [reply("Fine."), reply("Fine.")])
    await collect(brain, "Tell me about Deval")
    system = gw.fast_calls[0][0]["content"]
    assert system.startswith(PERSONA.read_text(encoding="utf-8")[:40])
    assert "Savan" in system and "Deval" in system
    assert "Now: Sunday, 6 December, 3:05 pm" in system
    assert "parneel" not in system.lower()
    assert "$2,000" not in system
    await collect(brain, "How much money do I owe Deval?")
    assert "$2,000" in gw.fast_calls[1][0]["content"]


async def test_redacted_text_reaches_gateway(store):
    gw, reg, brain = make(store, [reply("Noted.")])
    s = Session()
    await collect(brain, "my code is sk-abcdefghijklmnopqrstuvwxyz123456 ok", s)
    sent = gw.fast_calls[0][-1]["content"]
    assert "sk-abcdefghijklmnopqrstuvwxyz123456" not in sent
    assert s.messages()[0]["content"] == sent


async def test_tool_exception_continues(store):
    gw, reg, brain = make(store, [
        reply("", [ToolCall("b", "boom", {})]), reply("Sorry, sir."),
    ])

    async def boom():
        raise RuntimeError("it broke")

    reg.register("boom", {"description": "x", "parameters": {"type": "object", "properties": {}}}, boom)
    assert await collect(brain, "go") == ["Sorry, sir."]
    tool = [m for m in gw.fast_calls[1] if m["role"] == "tool"][0]
    assert json.loads(tool["content"]) == {"error": "it broke"}


async def test_session_keeps_20_and_learning_starts(store):
    gw, reg, brain = make(store, [reply("Ok.")] * 25)
    s = Session()
    for i in range(25):
        await collect(brain, f"message {i}", s)
    msgs = s.messages()
    assert len(msgs) == 40 and msgs[0]["content"] == "message 5"
    await asyncio.gather(*list(brain._tasks))
    assert brain._tasks == set()


async def test_registry_rules():
    reg = ToolRegistry()
    ran = []

    async def fn(x=0):
        ran.append(x)
        return {"ok": x}

    schema = {"description": "d", "parameters": {"type": "object", "properties": {}}}
    reg.register("a", schema, fn)
    reg.register("y", schema, fn, yes_first=True)
    reg.register("p", schema, fn, runs_on="pc")
    assert reg.specs()[0] == {"type": "function", "function": {"name": "a", **schema}}
    assert await reg.call("nope", {}) == {"error": "unknown tool"}
    assert await reg.call("y", {"x": 1}) == {"needs_yes": True}
    assert (await reg.call("p", {}))["error"].startswith("That runs on a machine")
    assert ran == []
    assert await reg.call("a", {"x": 2}) == {"ok": 2}


async def test_core_tools(store):
    gw, reg, brain = make(store, [])
    assert await reg.call("time_now", {}) == {"now": "Sunday, 6 December, 3:05 pm"}
    assert await reg.call("remember", {"text": "Savan likes oolong tea"}) == {"saved": True}
    assert "Savan likes oolong tea" in (await reg.call("recall", {"query": "oolong"}))["facts"]
    changes = await reg.call("what_have_you_learned", {})
    assert changes == {"changes": []}
