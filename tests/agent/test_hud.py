"""The live status HUD: hub, log handler, local web server, voice loop wiring."""
from __future__ import annotations

import asyncio
import json
import logging
import socket

import numpy as np
from websockets.asyncio.client import connect

from jarvis_agent.audio.listener import UtteranceReady, WakeHeard
from jarvis_agent.hud import STATES, HudLogHandler, StatusHub, serve_hud
from jarvis_agent.voice_loop import VoiceLoop
from jarvis_shared.protocol import ReplyChunk
from test_voice_loop import FakeLink, FakePlayer, FakeVoice


def test_hub_state_changes_and_notifies():
    hub = StatusHub()
    seen: list[dict] = []
    hub.subscribe(seen.append)
    assert hub.state == "starting"
    hub.set_state("waiting")
    hub.set_state("waiting")  # no change, no message
    assert hub.state == "waiting"
    assert [m["type"] for m in seen] == ["state"]
    assert seen[0]["state"] == "waiting"
    assert "waiting" in STATES
    json.dumps(seen)


def test_hub_rejects_unknown_state():
    hub = StatusHub()
    try:
        hub.set_state("dancing")
    except ValueError:
        return
    raise AssertionError("expected ValueError")


def test_event_buffer_is_capped_at_200():
    hub = StatusHub()
    for i in range(250):
        hub.add_event("info", f"n{i}")
    snap = hub.snapshot()
    assert len(snap["events"]) == 200
    assert snap["events"][0]["text"] == "n50"
    assert snap["events"][-1]["text"] == "n249"
    assert {"t", "kind", "text"} <= set(snap["events"][0])


def test_server_status_and_snapshot():
    hub = StatusHub()
    hub.set_server(False, "InvalidStatus (HTTP 403)")
    snap = hub.snapshot()
    assert snap["server"] == {"connected": False, "error": "InvalidStatus (HTTP 403)"}
    hub.set_server(True)
    assert hub.snapshot()["server"] == {"connected": True, "error": None}


def test_mic_level_is_throttled_to_ten_a_second():
    now = [100.0]
    hub = StatusHub(clock=lambda: now[0])
    seen: list[dict] = []
    hub.subscribe(seen.append)
    for _ in range(50):  # 50 frames inside half a second
        hub.set_mic_level(0.5)
        now[0] += 0.01
    assert 4 <= len(seen) <= 6
    assert all(m["type"] == "mic" for m in seen)
    hub.set_mic_level(7)  # clamps to 0..1
    now[0] += 1
    hub.set_mic_level(7)
    assert hub.mic_level == 1.0


def test_log_handler_makes_warning_and_error_events_and_redacts():
    hub = StatusHub()
    h = HudLogHandler(hub)
    lg = logging.getLogger("hud-test")
    lg.propagate = False
    lg.setLevel(logging.DEBUG)
    lg.addHandler(h)
    try:
        lg.info("ignored")
        lg.warning("link attempt failed: %s", "InvalidStatus")
        try:
            raise ValueError("boom with key nvapi-abcdef123456")
        except ValueError:
            lg.exception("could not handle a thing")
    finally:
        lg.removeHandler(h)
    ev = hub.snapshot()["events"]
    assert [e["kind"] for e in ev] == ["warning", "error"]
    assert ev[0]["text"] == "link attempt failed: InvalidStatus"
    assert "ValueError: boom with key" in ev[1]["text"]
    assert "nvapi-" not in ev[1]["text"]
    assert "Traceback" not in ev[1]["text"] and "\n" not in ev[1]["text"]


def test_hub_redacts_every_event():
    hub = StatusHub()
    hub.add_event("heard", "my password is hunter2 ok")
    assert "hunter2" not in hub.snapshot()["events"][0]["text"]


async def _http_get(port: int, path: str) -> tuple[str, str]:
    r, w = await asyncio.open_connection("127.0.0.1", port)
    w.write(f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n".encode())
    await w.drain()
    raw = (await r.read()).decode("utf-8", "replace")
    w.close()
    head, _, body = raw.partition("\r\n\r\n")
    return head, body


async def test_server_serves_page_and_streams_events():
    hub = StatusHub()
    hub.add_event("info", "before")
    server = await serve_hud(hub, port=0)
    assert server is not None
    port = server.sockets[0].getsockname()[1]
    try:
        head, body = await _http_get(port, "/")
        assert head.startswith("HTTP/1.1 200")
        assert "text/html; charset=utf-8" in head
        assert "no-store" in head
        assert "<canvas" in body
        head404, _ = await _http_get(port, "/nope")
        assert head404.startswith("HTTP/1.1 404")
        async with connect(f"ws://127.0.0.1:{port}/events") as ws:
            snap = json.loads(await ws.recv())
            assert snap["type"] == "snapshot"
            assert snap["events"][-1]["text"] == "before"
            hub.add_event("error", "live one")
            msg = json.loads(await asyncio.wait_for(ws.recv(), 3))
            assert msg["type"] == "event" and msg["event"]["text"] == "live one"
            hub.set_state("hearing")
            msg = json.loads(await asyncio.wait_for(ws.recv(), 3))
            assert msg["type"] == "state" and msg["state"] == "hearing"
    finally:
        server.close()
        await server.wait_closed()


async def test_foreign_origin_websocket_is_refused():
    hub = StatusHub()
    server = await serve_hud(hub, port=0)
    port = server.sockets[0].getsockname()[1]
    try:
        try:
            async with connect(f"ws://127.0.0.1:{port}/events",
                               origin="http://evil.example"):
                raise AssertionError("should have been refused")
        except Exception as exc:
            assert "403" in str(exc)
    finally:
        server.close()
        await server.wait_closed()


async def test_busy_port_does_not_raise(caplog):
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen()
    port = s.getsockname()[1]
    try:
        with caplog.at_level(logging.WARNING):
            assert await serve_hud(StatusHub(), port=port) is None
        assert sum("HUD" in r.getMessage() for r in caplog.records) == 1
    finally:
        s.close()


async def test_voice_loop_records_heard_reply_and_states():
    hub = StatusHub()
    link, voice, player = FakeLink(), FakeVoice(), FakePlayer()
    loop = VoiceLoop(link, None, voice, player, device_id="pc", hub=hub)
    await loop.handle_events([WakeHeard()])
    assert hub.state == "hearing"
    await loop.handle_events([UtteranceReady(text="what is due", wake=True, ended_at=1.0)])
    assert hub.state == "thinking"
    utt = link.sent[-1].utterance_id
    await loop.handle_message(ReplyChunk(reply_id="r1", utterance_id=utt,
                                         text="Your essay is due Friday.", final=True))
    assert hub.state == "speaking"
    kinds = [(e["kind"], e["text"]) for e in hub.snapshot()["events"]]
    assert kinds == [("heard", "what is due"), ("reply", "Your essay is due Friday.")]
    player.is_playing = False
    loop.sync_state()
    assert hub.state == "waiting"


async def test_voice_loop_mic_level_and_offline_utterance():
    hub = StatusHub(clock=lambda: 1e9)

    class L:
        capturing = False

        def on_frame(self, frame, now):
            return []

    link = FakeLink()
    loop = VoiceLoop(link, L(), FakeVoice(), FakePlayer(), device_id="pc", hub=hub)
    loop.observe_frame(np.full(512, 0.2, dtype=np.float32))
    assert 0.0 < hub.mic_level <= 1.0


def test_hud_config_defaults_and_override():
    from jarvis_agent.config import AgentConfig
    base = {"link": {"url": "wss://x/ws/device"}}
    cfg = AgentConfig.model_validate(base)
    assert (cfg.hud.enabled, cfg.hud.port) == (True, 8766)
    cfg = AgentConfig.model_validate({**base, "hud": {"enabled": False, "port": 9000}})
    assert (cfg.hud.enabled, cfg.hud.port) == (False, 9000)


def test_hud_open_flag_and_opener(monkeypatch):
    from jarvis_agent import __main__ as m
    assert m._parser().parse_args(["--hud-open"]).hud_open is True
    calls: list = []
    monkeypatch.setattr(m.subprocess, "Popen", lambda *a, **k: calls.append(a[0]))
    m.open_hud(8766)
    assert calls and "--app=http://127.0.0.1:8766" in calls[0][-1]
    opened: list = []

    def boom(*a, **k):
        raise OSError

    monkeypatch.setattr(m.subprocess, "Popen", boom)
    monkeypatch.setattr(m.webbrowser, "open", opened.append)
    m.open_hud(8766)
    assert opened == ["http://127.0.0.1:8766"]


def test_page_works_offline_and_keeps_its_contract():
    import re
    from jarvis_agent.hud import HTML_PATH
    html = HTML_PATH.read_text(encoding="utf-8")
    assert "<script src" not in html and "cdn" not in html.lower()
    # only the optional Google Fonts link may reach the network
    urls = set(re.findall(r"https?://[^\s\"'<>)]+", html))
    assert {u for u in urls if "fonts.g" not in u} == set()
    for needle in ("/events", "setTimeout(connect, 2000)", "snapshot", "webgl2", "nogl",
                   "Saira Condensed", "'Segoe UI'", "hearing", "thinking", "speaking"):
        assert needle in html
    for href in re.findall(r'<a href="#(\w+)"', html):
        assert f'data-v="{href}"' in html
