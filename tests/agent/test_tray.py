"""The tray icon: menu actions, icon image, and that a broken tray never stops Jarvis."""
from __future__ import annotations

import logging

import pytest

from jarvis_agent import tray as T
from jarvis_agent.config import AgentConfig
from jarvis_agent.hud import StatusHub


class FakeIcon:
    def __init__(self, name, image, title, items):
        self.name, self.image, self.title, self.items = name, image, title, items
        self.started = self.stopped = False

    def run_detached(self):
        self.started = True

    def stop(self):
        self.stopped = True


def _tray(**kw):
    calls: list[str] = []
    kw.setdefault("icon_factory", FakeIcon)
    tr = T.Tray(port=8766, on_open=lambda: calls.append("open"),
                on_restart=lambda: calls.append("restart"),
                on_exit=lambda: calls.append("exit"), **kw)
    return tr, calls


def test_tray_config_default_and_override():
    base = {"link": {"url": "wss://x/ws/device"}}
    assert AgentConfig.model_validate(base).tray.enabled is True
    assert AgentConfig.model_validate({**base, "tray": {"enabled": False}}).tray.enabled is False


def test_icon_image_builds():
    img = T.build_icon()
    assert img.size == (64, 64) and img.mode == "RGBA"
    assert img.getpixel((0, 0))[3] == 0          # corners transparent
    assert img.getpixel((32, 4))[3] > 0          # the ring is drawn
    assert img.getpixel((32, 32))[3] == 0        # hollow centre


def test_menu_items_call_the_right_callbacks():
    tr, calls = _tray()
    items = tr.menu_items()
    assert [i[0] for i in items] == ["Open Jarvis", "Restart Jarvis", "Exit Jarvis"]
    assert items[0][2] is True and not items[1][2] and not items[2][2]  # Open is the default
    for _text, fn, _default in items:
        fn()
    assert calls == ["open", "restart", "exit"]


def test_start_tooltip_and_stop():
    tr, _ = _tray()
    assert tr.start() is True
    assert tr.icon.started and tr.icon.title == "Jarvis: starting"
    tr.set_state("hearing")
    assert tr.icon.title == "Jarvis: hearing"
    icon = tr.icon
    tr.stop()
    assert icon.stopped
    tr.stop()  # twice is fine


def test_follows_the_hub_state():
    hub = StatusHub()
    tr, _ = _tray()
    tr.start()
    tr.follow(hub)
    hub.set_state("thinking")
    assert tr.icon.title == "Jarvis: thinking"


def test_failing_tray_does_not_raise(caplog):
    def boom(*a, **k):
        raise RuntimeError("no desktop session")

    tr, _ = _tray(icon_factory=boom)
    with caplog.at_level(logging.INFO):
        assert tr.start() is False
    tr.set_state("waiting")
    tr.stop()
    assert any("tray" in r.message.lower() for r in caplog.records)


def test_failing_run_does_not_raise():
    class Bad(FakeIcon):
        def run_detached(self):
            raise OSError("nope")

    tr, _ = _tray(icon_factory=Bad)
    assert tr.start() is False


def test_start_tray_disabled_returns_none():
    assert T.start_tray(enabled=False, port=1, hub=StatusHub(), on_open=print,
                        on_restart=print, on_exit=print) is None


def test_main_has_no_tray_flag():
    from jarvis_agent import __main__ as m
    assert m._parser().parse_args(["--no-tray"]).no_tray is True
    assert m._parser().parse_args([]).no_tray is False


def test_restart_spawns_original_command(monkeypatch):
    from jarvis_agent import __main__ as m
    spawned: list = []
    monkeypatch.setattr(m.subprocess, "Popen", lambda cmd, **k: spawned.append(cmd))
    monkeypatch.setattr(m.sys, "orig_argv", ["python", "-m", "jarvis_agent", "--role", "pc"])
    m.respawn()
    assert spawned == [["python", "-m", "jarvis_agent", "--role", "pc"]]


def test_real_pystray_menu_accepts_the_actions_and_calls_them():
    """pystray rejects an action with more than two parameters (a lambda with fn=fn has three)."""
    pytest.importorskip("pystray")
    from jarvis_agent.tray import _pystray_menu

    called = []
    menu = _pystray_menu([("Open Jarvis", lambda: called.append("open"), True),
                          ("Exit Jarvis", lambda: called.append("exit"), False)])
    items = list(menu.items)
    assert [i.text for i in items] == ["Open Jarvis", "Exit Jarvis"]
    assert items[0].default and not items[1].default
    for item in items:
        item(None)  # pystray calls action(icon, item)
    assert called == ["open", "exit"]
