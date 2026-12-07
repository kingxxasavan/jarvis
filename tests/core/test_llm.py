import asyncio
import json

import httpx
import pytest
from jarvis_core.llm import Gateway, LLMUnavailable, ModelRef
from jarvis_core.notices import NoticeBoard
from jarvis_shared.config import Secrets, Settings

KEY = "sk-secretkey1234567890"
PROVIDERS = {"ollama": "https://o.test/v1", "nvidia": "https://n.test/v1"}


def make(handler, chains=None, secrets=None, **kw):
    settings = Settings.model_validate({
        "providers": PROVIDERS,
        "llm": {"chains": chains or {"fast": ["ollama:a", "nvidia:b"]}, "cooldown_s": 60},
    })
    secrets = secrets or Secrets(ollama_api_key=KEY, nvidia_api_key=KEY)
    board = NoticeBoard()
    gw = Gateway(settings, secrets, board, transport=httpx.MockTransport(handler), **kw)
    return gw, board


def ok(text="hi", **msg):
    return httpx.Response(200, json={"choices": [{"message": {"content": text, **msg}}]})


def test_modelref_parse_splits_first_colon():
    assert ModelRef.parse("ollama:gpt-oss:120b") == ModelRef("ollama", "gpt-oss:120b")


async def test_falls_back_on_429():
    def h(req):
        return httpx.Response(429) if req.url.host == "o.test" else ok("second")
    gw, board = make(h)
    r = await gw.chat("fast", [{"role": "user", "content": "x"}])
    assert r.text == "second" and r.model == ModelRef("nvidia", "b")
    assert gw.notices is board


async def test_falls_back_on_timeout():
    async def h(req):
        if req.url.host == "o.test":
            await asyncio.sleep(1)
        return ok("second")
    gw, _ = make(h, timeouts={"fast": 0.05})
    assert (await gw.chat("fast", [])).model.provider == "nvidia"


async def test_falls_back_on_connection_error():
    def h(req):
        if req.url.host == "o.test":
            raise httpx.ConnectError("boom")
        return ok()
    gw, _ = make(h)
    assert (await gw.chat("fast", [])).model.provider == "nvidia"


async def test_cooldown_skips_failed_model():
    now = [0.0]
    calls = []

    def h(req):
        calls.append(req.url.host)
        return httpx.Response(500) if req.url.host == "o.test" else ok()
    gw, _ = make(h, clock=lambda: now[0])
    await gw.chat("fast", [])
    calls.clear()
    now[0] = 30
    await gw.chat("fast", [])
    assert calls == ["n.test"]
    calls.clear()
    now[0] = 61
    await gw.chat("fast", [])
    assert calls == ["o.test", "n.test"]


async def test_cooling_models_still_tried_last():
    now = [0.0]
    state = {"fail_n": True}

    def h(req):
        if req.url.host == "n.test" and state["fail_n"]:
            return httpx.Response(503)
        return httpx.Response(429) if req.url.host == "o.test" else ok("n")
    gw, _ = make(h, clock=lambda: now[0])
    with pytest.raises(LLMUnavailable):
        await gw.chat("fast", [])
    state["fail_n"] = False
    assert (await gw.chat("fast", [])).text == "n"


async def test_all_fail_raises_spoken():
    gw, board = make(lambda req: httpx.Response(500, text=f"echo {KEY}"))
    with pytest.raises(LLMUnavailable) as ei:
        await gw.chat("fast", [])
    assert ei.value.spoken == "My brain isn't answering right now, sir."
    n = board.recent()[0]
    assert n.level == "error" and not n.speak and n.text == ei.value.spoken
    assert KEY not in str(ei.value)


async def test_auth_failure_moves_on_and_posts_once():
    def h(req):
        return httpx.Response(401) if req.url.host == "o.test" else ok("n")
    gw, board = make(h)
    await gw.chat("fast", [])
    await gw.chat("fast", [])
    msgs = [n.text for n in board.recent()]
    assert msgs == ["The ollama key was refused, sir."]
    assert board.recent()[0].speak is True


async def test_other_4xx_moves_on_without_cooldown():
    calls = []

    def h(req):
        calls.append(req.url.host)
        return httpx.Response(400) if req.url.host == "o.test" else ok()
    gw, _ = make(h)
    await gw.chat("fast", [])
    await gw.chat("fast", [])
    assert calls == ["o.test", "n.test", "o.test", "n.test"]


async def test_missing_key_provider_skipped_and_warned():
    def h(req):
        assert req.url.host == "n.test"
        if req.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "b"}]})
        return ok("n")
    gw, board = make(h, secrets=Secrets(nvidia_api_key=KEY))
    chains = await gw.validate()
    assert chains["fast"] == [ModelRef("nvidia", "b")]
    assert [n.text for n in board.recent()] == ["No ollama key set, sir."]
    assert (await gw.chat("fast", [])).text == "n"


async def test_validate_drops_unknown_model():
    def h(req):
        assert req.url.path == "/v1/models"
        ids = ["a"] if req.url.host == "o.test" else ["zzz"]
        return httpx.Response(200, json={"data": [{"id": i} for i in ids]})
    gw, board = make(h)
    chains = await gw.validate()
    assert chains == {"fast": [ModelRef("ollama", "a")]}
    n = board.recent()[0]
    assert n.level == "warn" and not n.speak and "b" in n.text


async def test_validate_keeps_entries_when_models_call_fails():
    def h(req):
        return httpx.Response(500) if req.url.host == "o.test" else httpx.Response(
            200, json={"data": [{"id": "b"}]})
    gw, board = make(h)
    chains = await gw.validate()
    assert chains["fast"] == [ModelRef("ollama", "a"), ModelRef("nvidia", "b")]
    assert any(n.level == "warn" and "ollama" in n.text for n in board.recent())


async def test_key_only_in_auth_header_and_not_in_errors():
    seen = []

    def h(req):
        seen.append(req)
        return httpx.Response(500, text=KEY)
    gw, board = make(h)
    with pytest.raises(LLMUnavailable) as ei:
        await gw.chat("fast", [{"role": "user", "content": "hello"}])
    for req in seen:
        assert req.headers["authorization"] == f"Bearer {KEY}"
        assert KEY not in req.url.path and KEY.encode() not in req.content
    assert KEY not in str(ei.value)
    assert all(KEY not in n.text for n in board.recent())


async def test_tool_calls_parsed():
    def h(req):
        body = json.loads(req.content)
        assert body["tools"] == [{"type": "function"}] and body["stream"] is False
        return httpx.Response(200, json={"choices": [{"message": {"content": None, "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "t", "arguments": '{"x": 1}'}},
            {"id": "c2", "type": "function", "function": {"name": "u", "arguments": {"y": 2}}},
            {"id": "c3", "type": "function", "function": {"name": "v", "arguments": "{oops"}},
        ]}}]})
    gw, _ = make(h)
    r = await gw.chat("fast", [], tools=[{"type": "function"}])
    assert r.text == ""
    assert [(c.id, c.name, c.args) for c in r.tool_calls] == [
        ("c1", "t", {"x": 1}), ("c2", "u", {"y": 2}), ("c3", "v", {"_raw": "{oops"})]


async def test_embed_request_and_order():
    def h(req):
        body = json.loads(req.content)
        assert req.url.path == "/v1/embeddings"
        assert body == {"model": "e", "input": ["a", "b"], "input_type": "query",
                        "encoding_format": "float", "truncate": "END"}
        return httpx.Response(200, json={"data": [
            {"index": 1, "embedding": [2.0]}, {"index": 0, "embedding": [1.0]}]})
    gw, _ = make(h, chains={"embed": ["nvidia:e"]})
    assert await gw.embed(["a", "b"], input_type="query") == [[1.0], [2.0]]


def sse(*pieces):
    lines = [f'data: {json.dumps({"choices": [{"delta": {"content": p}}]})}\n\n' for p in pieces]
    return "".join(lines) + "data: [DONE]\n\n"


async def test_stream_yields_and_falls_back_on_slow_first_token():
    async def h(req):
        if req.url.host == "o.test":
            await asyncio.sleep(1)
        return httpx.Response(200, text=sse("Hel", "lo"))
    gw, _ = make(h, ttft_timeouts={"fast": 0.05})
    out = [p async for p in gw.stream("fast", [])]
    assert out == ["Hel", "lo"]


async def test_client_has_no_httpx_default_timeout_and_slow_reply_ok():
    async def h(req):
        await asyncio.sleep(0.3)
        return ok("slow")
    gw, _ = make(h, timeouts={"fast": 1.0})
    t = gw._client("ollama").timeout
    assert t.read is None and t.connect is None
    assert (await gw.chat("fast", [])).text == "slow"


async def test_reply_slower_than_chain_limit_fails_over():
    async def h(req):
        await asyncio.sleep(1.5 if req.url.host == "o.test" else 0)
        return ok("fast")
    gw, _ = make(h, timeouts={"fast": 1.0})
    assert (await gw.chat("fast", [])).model.provider == "nvidia"


async def test_stream_headers_delayed_past_first_token_limit_falls_back():
    async def h(req):
        if req.url.host == "o.test":
            await asyncio.sleep(1)
            return httpx.Response(200, text=sse("late"))
        return httpx.Response(200, text=sse("ok"))
    gw, _ = make(h, ttft_timeouts={"fast": 0.1})
    assert [p async for p in gw.stream("fast", [])] == ["ok"]


async def test_stream_mid_stream_stall_raises_instead_of_hanging():
    async def body():
        yield sse("one").removesuffix("data: [DONE]" + chr(10)*2).encode()
        await asyncio.sleep(5)
        yield b"data: [DONE]"

    def h(req):
        return httpx.Response(200, content=body())
    gw, _ = make(h, timeouts={"fast": 0.3}, ttft_timeouts={"fast": 0.1})
    got = []
    with pytest.raises(LLMUnavailable):
        async for p in gw.stream("fast", []):
            got.append(p)
    assert got == ["one"]


async def test_malformed_responses_fall_back_without_cooldown():
    bad = [
        {"choices": [{"message": None}]},
        {"choices": [{"message": {"tool_calls": ["nope"]}}]},
        {"choices": [{"message": {"tool_calls": [{"function": None}]}}]},
    ]
    for payload in bad:
        calls = []

        def h(req, payload=payload):
            calls.append(req.url.host)
            return httpx.Response(200, json=payload) if req.url.host == "o.test" else ok("n")
        gw, _ = make(h)
        assert (await gw.chat("fast", [])).text == "n"
        await gw.chat("fast", [])
        assert calls == ["o.test", "n.test", "o.test", "n.test"]

    def he(req):
        return httpx.Response(200, json={"data": ["x"]})
    gw, _ = make(he, chains={"embed": ["nvidia:e"]})
    with pytest.raises(LLMUnavailable):
        await gw.embed(["a"])


async def test_no_candidates_reason():
    gw, _ = make(lambda r: ok(), chains={"fast": []})
    with pytest.raises(LLMUnavailable, match="no models configured"):
        await gw.chat("fast", [])


def test_embed_model_is_first_usable_embed_entry():
    gw, _ = make(lambda r: ok(), chains={"embed": ["nvidia:e1", "ollama:e2"]})
    assert gw.embed_model() == "nvidia:e1"
    gw, _ = make(lambda r: ok(), chains={"embed": ["nvidia:e1", "ollama:e2"]},
                 secrets=Secrets(ollama_api_key=KEY))
    assert gw.embed_model() == "ollama:e2"
    gw, _ = make(lambda r: ok(), chains={"fast": ["ollama:a"]})
    assert gw.embed_model() is None


async def test_provider_status_reflects_last_validate():
    def h(req):
        if req.url.host == "o.test":
            return httpx.Response(200, json={"data": [{"id": "a"}]})
        raise httpx.ConnectError("down")
    gw, _ = make(h)
    assert gw.provider_status() == {"ollama": "unverified", "nvidia": "unverified"}
    await gw.validate()
    assert gw.provider_status() == {"ollama": "ok", "nvidia": "unverified"}
    gw2, _ = make(h, secrets=Secrets(ollama_api_key=KEY))
    assert gw2.provider_status()["nvidia"] == "no key"
