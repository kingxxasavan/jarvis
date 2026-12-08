import asyncio
import time
import types

import pytest
from jarvis_shared import protocol as p
from jarvis_shared.config import Secrets, Settings
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from jarvis_core.app import create_app
from jarvis_core.notices import NoticeBoard

KEYS = {"pc1": "pc-secret-0123456789", "len1": "len-secret-0123456789"}


class FakeBrain:
    def __init__(self):
        self.calls: list[str] = []
        self.cancelled = 0
        self.finished_slow = False

    async def respond(self, text, session, *, device):
        self.calls.append(text)
        if text.startswith("slow"):
            yield "first."
            try:
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                self.cancelled += 1
                raise
            self.finished_slow = True
            yield "never."
        else:
            yield f"Re {text} one."
            yield f"Re {text} two."


class FakeGateway:
    def provider_status(self):
        return {"ollama": "ok", "nvidia": "no key"}


@pytest.fixture
def brain():
    return FakeBrain()


@pytest.fixture
def board():
    return NoticeBoard()


@pytest.fixture
def client(brain, board, tmp_path):
    from pydantic import SecretStr

    secrets = Secrets(device_keys={k: SecretStr(v) for k, v in KEYS.items()})
    app = create_app(
        Settings(), secrets, brain=brain, store=object(), gateway=FakeGateway(),
        notices=board, hello_timeout_s=0.3,
    )
    with TestClient(app, client=("127.0.0.1", 1)) as c:  # loopback: /health shows everything
        yield c


def hello(ws, device_id, role, key=None):
    ws.send_text(p.dump(p.DeviceHello(device_id=device_id, role=role, key=key or KEYS[device_id])))
    return p.parse(ws.receive_text())


def utt(device_id, text, uid="u1"):
    return p.dump(p.Utterance(device_id=device_id, utterance_id=uid, text=text, wake=True, ended_at=0.0))


def collect_until_final(ws):
    out = []
    while True:
        m = p.parse(ws.receive_text())
        out.append(m)
        if isinstance(m, p.ReplyChunk) and m.final:
            return out


def test_wrong_key_closes_4401(client):
    with client.websocket_connect("/ws/device") as ws:
        ws.send_text(p.dump(p.DeviceHello(device_id="pc1", role="pc", key="nope")))
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_text()
    assert e.value.code == 4401


def test_unknown_device_closes_4401(client):
    with client.websocket_connect("/ws/device") as ws:
        ws.send_text(p.dump(p.DeviceHello(device_id="ghost", role="pc", key="x")))
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_text()
    assert e.value.code == 4401


def test_hello_timeout_closes_4400(client):
    with client.websocket_connect("/ws/device") as ws:
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_text()
    assert e.value.code == 4400


def test_good_hello_acks(client):
    with client.websocket_connect("/ws/device") as ws:
        ack = hello(ws, "pc1", "pc")
    assert isinstance(ack, p.HelloAck) and ack.ok and ack.voice_active


def test_utterance_gets_chunks_ending_final(client, brain):
    with client.websocket_connect("/ws/device") as ws:
        hello(ws, "pc1", "pc")
        ws.send_text(utt("pc1", "hello"))
        msgs = collect_until_final(ws)
    assert [m.text for m in msgs] == ["Re hello one.", "Re hello two.", ""]
    assert [m.final for m in msgs] == [False, False, True]
    assert len({m.reply_id for m in msgs}) == 1 and all(m.utterance_id == "u1" for m in msgs)


def test_interrupt_cancels_reply(client, brain):
    with client.websocket_connect("/ws/device") as ws:
        hello(ws, "pc1", "pc")
        ws.send_text(utt("pc1", "slow"))
        first = p.parse(ws.receive_text())
        assert first.text == "first." and not first.final
        ws.send_text(p.dump(p.Interrupt(device_id="pc1", reply_id="other")))  # ignored
        ws.send_text(p.dump(p.Interrupt(device_id="pc1", reply_id=first.reply_id)))
        last = p.parse(ws.receive_text())
    assert last.final and last.text == "" and last.reply_id == first.reply_id
    assert brain.cancelled == 1 and not brain.finished_slow


def test_newer_utterance_cancels_running_reply(client, brain):
    with client.websocket_connect("/ws/device") as ws:
        hello(ws, "pc1", "pc")
        ws.send_text(utt("pc1", "slow", "u1"))
        first = p.parse(ws.receive_text())
        ws.send_text(utt("pc1", "next", "u2"))
        closing = p.parse(ws.receive_text())
        rest = collect_until_final(ws)
    assert closing.final and closing.text == "" and closing.reply_id == first.reply_id
    assert rest[0].utterance_id == "u2" and rest[0].reply_id != first.reply_id
    assert brain.cancelled == 1


def test_voice_role_handoff(client):
    with client.websocket_connect("/ws/device") as len_ws:
        assert hello(len_ws, "len1", "lenovo").voice_active
        with client.websocket_connect("/ws/device") as pc_ws:
            assert hello(pc_ws, "pc1", "pc").voice_active
            assert p.parse(len_ws.receive_text()) == p.VoiceRole(active=False)
        assert p.parse(len_ws.receive_text()) == p.VoiceRole(active=True)


def test_non_owner_utterance_ignored(client, brain):
    with client.websocket_connect("/ws/device") as pc_ws, client.websocket_connect("/ws/device") as len_ws:
        hello(len_ws, "len1", "lenovo")
        hello(pc_ws, "pc1", "pc")
        assert p.parse(len_ws.receive_text()) == p.VoiceRole(active=False)
        len_ws.send_text(utt("len1", "from lenovo"))
        pc_ws.send_text(utt("pc1", "from pc"))
        msgs = collect_until_final(pc_ws)
    assert [m.text for m in msgs] == ["Re from pc one.", "Re from pc two.", ""]
    assert brain.calls == ["from pc"]


def test_same_device_reconnect_replaces_old(client):
    with client.websocket_connect("/ws/device") as old:
        hello(old, "pc1", "pc")
        with client.websocket_connect("/ws/device") as new:
            assert hello(new, "pc1", "pc").ok
            with pytest.raises(WebSocketDisconnect) as e:
                old.receive_text()
            assert e.value.code == 4409
            assert [d["id"] for d in client.get("/health").json()["devices"]] == ["pc1"]


def test_spoken_notice_reaches_voice_owner(client, board):
    with client.websocket_connect("/ws/device") as ws:
        hello(ws, "pc1", "pc")
        client.portal.call(lambda: board.post("quiet one", "info", speak=False))
        client.portal.call(lambda: board.post("The nvidia key was refused, sir.", "error", speak=True))
        m = p.parse(ws.receive_text())
    assert m == p.Notice(text="The nvidia key was refused, sir.", level="error", speak=True)


def test_health_lists_devices(client):
    h = client.get("/health").json()
    assert h["devices"] == [] and h["voice"] is None and h["providers"]["ollama"] == "ok"
    with client.websocket_connect("/ws/device") as ws:
        hello(ws, "len1", "lenovo")
        h = client.get("/health").json()
        assert h["devices"] == [{"id": "len1", "role": "lenovo"}] and h["voice"] == "lenovo"


def _start_with_pack(tmp_path, pack_dir):
    from jarvis_shared.config import MemorySettings

    settings = Settings(memory=MemorySettings(
        db_path=str(tmp_path / "m.sqlite"), pack_dir=str(pack_dir)))
    board = NoticeBoard()
    with TestClient(create_app(settings, Secrets(), notices=board)) as c:
        assert c.get("/health").status_code == 200
    return board


def test_broken_memory_pack_posts_an_error_and_server_still_starts(tmp_path):
    pack = tmp_path / "pack"
    pack.mkdir()
    (pack / "pack.json").write_text("{ not json", encoding="utf-8")
    board = _start_with_pack(tmp_path, pack)
    errors = [n for n in board.recent() if n.level == "error"]
    assert len(errors) == 1 and errors[0].text.startswith("Memory pack import failed") and errors[0].speak


def test_missing_memory_pack_is_a_calm_warning(tmp_path):
    # The pack is not in git: a fresh server has none until it is copied over.
    board = _start_with_pack(tmp_path, tmp_path / "missing")
    assert not [n for n in board.recent() if n.level == "error"]
    warns = [n.text for n in board.recent() if n.level == "warn"]
    assert "I don't have your memory pack yet, sir." in warns


def test_spoken_notice_with_no_device_is_delivered_after_connect(client, board):
    client.portal.call(lambda: board.post("Nothing was listening, sir.", "error", speak=True))
    client.portal.call(asyncio.sleep, 0.1)
    with client.websocket_connect("/ws/device") as ws:
        assert isinstance(hello(ws, "pc1", "pc"), p.HelloAck)
        m = p.parse(ws.receive_text())
    assert m == p.Notice(text="Nothing was listening, sir.", level="error", speak=True)


def test_uvicorn_gets_ws_limits(monkeypatch, tmp_path):
    import uvicorn

    from jarvis_core import __main__ as entry

    calls = []
    monkeypatch.setattr(uvicorn, "Config", lambda app, **kw: calls.append(kw) or object())
    monkeypatch.setattr(uvicorn, "Server", lambda config: types.SimpleNamespace(
        run=lambda: None, should_exit=False))
    monkeypatch.chdir(tmp_path)
    (tmp_path / "settings.toml").write_text("[server]\nport = 9\n")
    entry.main(["--settings", "settings.toml", "--secrets", "none.toml"])
    assert calls[0]["ws_max_size"] == 64 * 1024
    assert calls[0]["ws_ping_interval"] == 5 and calls[0]["ws_ping_timeout"] == 5
    # No Caddy any more: the peer address is the real one, never an X-Forwarded-For header.
    assert calls[0]["proxy_headers"] is False and "forwarded_allow_ips" not in calls[0]


def test_log_file_gets_the_server_output(monkeypatch, tmp_path):
    """On the PC the core runs hidden at logon (pythonw): its log file is the only trace."""
    import sys

    import uvicorn

    from jarvis_core import __main__ as entry

    def run():
        print("server says hi")
        print("server warns", file=sys.stderr)

    monkeypatch.setattr(uvicorn, "Config", lambda app, **kw: object())
    monkeypatch.setattr(uvicorn, "Server", lambda config: types.SimpleNamespace(
        run=run, should_exit=False))
    monkeypatch.chdir(tmp_path)
    (tmp_path / "settings.toml").write_text("[server]\nport = 9\n")
    saved = sys.stdout, sys.stderr
    entry.main(["--settings", "settings.toml", "--secrets", "none.toml",
                "--log-file", str(tmp_path / "logs" / "core.log")])
    assert (sys.stdout, sys.stderr) == saved  # restored after the server stops
    text = (tmp_path / "logs" / "core.log").read_text(encoding="utf-8")
    assert "server says hi" in text and "server warns" in text


def test_replace_cancels_inflight_reply_and_acks_first(client, brain):
    with client.websocket_connect("/ws/device") as old:
        hello(old, "pc1", "pc")
        old.send_text(utt("pc1", "slow"))
        first = p.parse(old.receive_text())
        with client.websocket_connect("/ws/device") as new:
            assert isinstance(hello(new, "pc1", "pc"), p.HelloAck)
            last = p.parse(new.receive_text())
            assert last.final and last.text == "" and last.reply_id == first.reply_id
            with pytest.raises(WebSocketDisconnect) as e:
                old.receive_text()
            assert e.value.code == 4409
    assert brain.cancelled == 1


def test_owner_disconnect_mid_reply_hands_voice_to_lenovo(client, brain):
    with client.websocket_connect("/ws/device") as len_ws:
        hello(len_ws, "len1", "lenovo")
        with client.websocket_connect("/ws/device") as pc_ws:
            hello(pc_ws, "pc1", "pc")
            assert p.parse(len_ws.receive_text()) == p.VoiceRole(active=False)
            pc_ws.send_text(utt("pc1", "slow"))
            assert p.parse(pc_ws.receive_text()).text == "first."
        assert p.parse(len_ws.receive_text()) == p.VoiceRole(active=True)
    assert brain.cancelled == 1 and not brain.finished_slow


def test_losing_voice_cancels_running_reply(client, brain):
    with client.websocket_connect("/ws/device") as len_ws:
        hello(len_ws, "len1", "lenovo")
        len_ws.send_text(utt("len1", "slow"))
        first = p.parse(len_ws.receive_text())
        with client.websocket_connect("/ws/device") as pc_ws:
            hello(pc_ws, "pc1", "pc")
            closing = p.parse(len_ws.receive_text())
            assert closing.final and closing.text == "" and closing.reply_id == first.reply_id
            assert p.parse(len_ws.receive_text()) == p.VoiceRole(active=False)
    assert brain.cancelled == 1


def test_pc_first_then_lenovo_gets_no_role_message(client):
    with client.websocket_connect("/ws/device") as pc_ws:
        hello(pc_ws, "pc1", "pc")
        with client.websocket_connect("/ws/device") as len_ws:
            assert hello(len_ws, "len1", "lenovo").voice_active is False
            pc_ws.close()
            # the first thing the Lenovo hears is the handoff, so nothing was queued before it
            assert p.parse(len_ws.receive_text()) == p.VoiceRole(active=True)


def test_non_hello_first_message_closes_4400(client):
    with client.websocket_connect("/ws/device") as ws:
        ws.send_text(utt("pc1", "hi"))
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_text()
    assert e.value.code == 4400


def test_binary_first_message_closes_4400(client):
    with client.websocket_connect("/ws/device") as ws:
        ws.send_bytes(b"\x00\x01")
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_text()
    assert e.value.code == 4400


def test_later_garbage_keeps_connection(client):
    with client.websocket_connect("/ws/device") as ws:
        hello(ws, "pc1", "pc")
        ws.send_text("not json")
        ws.send_bytes(b"\x00")
        ws.send_text(utt("pc1", "still here"))
        msgs = collect_until_final(ws)
    assert msgs[0].text == "Re still here one."


def test_flush_pending_overlapping_flushes_deliver_each_notice_once():
    from jarvis_core.devices import DeviceHub

    class Ws:
        def __init__(self):
            self.sent = []

        async def send_text(self, text):
            await asyncio.sleep(0)
            self.sent.append(text)

    async def run():
        hub, ws = DeviceHub(None), Ws()
        hub.register("pc1", "pc", ws)
        for i in range(3):
            hub._pending.append(p.Notice(text=f"n{i}", level="info", speak=True))
        await asyncio.gather(hub._flush_pending("pc1"), hub._flush_pending("pc1"))
        return [p.parse(t).text for t in ws.sent], len(hub._pending)

    sent, left = asyncio.run(run())
    assert sorted(sent) == ["n0", "n1", "n2"] and left == 0


def test_flush_pending_send_failure_requeues_notice_in_order():
    from jarvis_core.devices import DeviceHub

    class Dead:
        async def send_text(self, text):
            raise RuntimeError("closed")

    async def run():
        hub = DeviceHub(None)
        hub.register("pc1", "pc", Dead())
        for i in range(2):
            hub._pending.append(p.Notice(text=f"n{i}", level="info", speak=True))
        await hub._flush_pending("pc1")
        return [n.text for n in hub._pending]

    assert asyncio.run(run()) == ["n0", "n1"]


def test_attach_failure_still_unregisters_device(client, monkeypatch):
    from jarvis_core.devices import DeviceHub

    async def boom(self, *a, **k):
        raise RuntimeError("attach failed")

    monkeypatch.setattr(DeviceHub, "attach", boom)
    with pytest.raises(RuntimeError):
        with client.websocket_connect("/ws/device") as ws:
            hello(ws, "pc1", "pc")
            ws.receive_text()
    assert client.get("/health").json()["devices"] == []


def test_owner_change_cancel_targets_only_the_device_that_lost_the_voice():
    from jarvis_core.devices import DeviceHub

    class Ws:
        async def send_text(self, text):
            pass

    async def run():
        hub = DeviceHub(None)
        hub.register("len1", "lenovo", Ws())
        hub._reply_info = ("r1", "u1", "len1")
        calls = []

        async def spy(**kw):
            calls.append(kw)

        hub._cancel_reply = spy
        hub.register("pc1", "pc", Ws())
        await hub.announce("len1", exclude="pc1")
        return calls

    assert asyncio.run(run()) == [{"notify": True, "only_device": "len1"}]


@pytest.mark.parametrize("stored,sent", [("", ""), ("replace-me", "replace-me"), ("short-key-1234", "short-key-1234")])
def test_short_device_keys_are_never_accepted(tmp_path, stored, sent):
    from pydantic import SecretStr

    secrets = Secrets(device_keys={"pc1": SecretStr(stored)})
    app = create_app(Settings(), secrets, brain=FakeBrain(), store=object(), gateway=FakeGateway(),
                     notices=NoticeBoard(), hello_timeout_s=0.3)
    with TestClient(app) as c, c.websocket_connect("/ws/device") as ws:
        ws.send_text(p.dump(p.DeviceHello(device_id="pc1", role="pc", key=sent)))
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_text()
    assert e.value.code == 4401


def test_short_supplied_key_is_rejected_even_if_stored_is_long(client):
    with client.websocket_connect("/ws/device") as ws:
        ws.send_text(p.dump(p.DeviceHello(device_id="pc1", role="pc", key="x")))
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_text()
    assert e.value.code == 4401


def test_no_web_pages(brain, board, tmp_path):
    from jarvis_shared.config import MemorySettings
    from pydantic import SecretStr

    settings = Settings(memory=MemorySettings(db_path=str(tmp_path / "m.sqlite"), pack_dir=str(tmp_path)))
    secrets = Secrets(device_keys={k: SecretStr(v) for k, v in KEYS.items()})
    app = create_app(settings, secrets, brain=brain, store=object(), gateway=FakeGateway(),
                     notices=board, hello_timeout_s=0.3)
    with TestClient(app, client=("127.0.0.1", 1)) as c:
        for page in ("/setup", "/login", "/status", "/logout", "/docs", "/redoc", "/openapi.json"):
            assert c.get(page).status_code == 404, page
        with c.websocket_connect("/ws/device") as ws:
            assert isinstance(hello(ws, "pc1", "pc"), p.HelloAck)
    assert not list(tmp_path.rglob("setup-token"))
    assert not [n for n in board.recent() if "set up" in n.text.lower()]


def test_health_full_only_for_the_server_itself(client):
    assert "facts" in client.get("/health").json()  # the fixture's client is 127.0.0.1
    app = client.app
    with TestClient(app, client=("8.8.8.8", 1)) as remote:
        assert remote.get("/health").json() == {"ok": True}
        faked = remote.get("/health", headers={"X-Forwarded-For": "127.0.0.1"})
        assert faked.json() == {"ok": True}
    with TestClient(app, client=("::1", 1)) as local6:
        assert "facts" in local6.get("/health").json()


def test_old_files_with_website_keys_still_load(tmp_path):
    # His server's files from before may still name the website: they must load, or Jarvis won't start.
    import tomllib
    from pathlib import Path

    from jarvis_shared.config import load_secrets, load_settings

    (tmp_path / "settings.toml").write_text("[server]\nhost = \"127.0.0.1\"\nweb = false\n")
    (tmp_path / "secrets.toml").write_text(
        'ollama_api_key = "o"\nweb_password_hash = "$argon2id$x"\ntotp_seed = "ABC"\n'
        '[device_keys]\npc = "pc-secret-0123456789"\n')
    settings = load_settings(tmp_path / "settings.toml")
    secrets = load_secrets(tmp_path / "secrets.toml")
    assert not hasattr(settings.server, "web")
    assert not hasattr(secrets, "web_password_hash") and not hasattr(secrets, "totp_seed")
    assert secrets.device_keys["pc"].get_secret_value() == "pc-secret-0123456789"
    repo = tomllib.loads((Path(__file__).resolve().parents[2] / "settings.toml").read_text())
    assert "web" not in repo["server"]
