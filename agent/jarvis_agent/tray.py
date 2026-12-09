"""Windows notification-area icon: open the HUD, restart or exit Jarvis.

The icon runs on pystray's own thread (run_detached) so asyncio keeps the main thread. The
callbacks it gets are expected to be thread-safe (the caller wraps them in loop.call_soon_threadsafe).
A tray that cannot start (no desktop session, missing backend) is logged once and skipped: it must
never stop Jarvis.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)

ICE = (127, 232, 228, 255)


def build_icon(size: int = 64):
    """An ice-teal ring, drawn at runtime (no image file)."""
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pad = max(2, size // 16)
    d.ellipse((pad, pad, size - pad - 1, size - pad - 1), outline=ICE, width=max(3, size // 9))
    return img


def _action(fn: Callable[[], None]) -> Callable[[Any, Any], None]:
    # pystray counts the action's parameters and refuses more than two, so no fn=fn default here.
    def action(_icon: Any, _item: Any) -> None:
        fn()
    return action


def _pystray_menu(items):
    import pystray

    return pystray.Menu(*[pystray.MenuItem(text, _action(fn), default=default)
                          for text, fn, default in items])


def _pystray_icon(name, image, title, items):
    import pystray

    return pystray.Icon(name, image, title, _pystray_menu(items))


class Tray:
    def __init__(self, *, port: int, on_open: Callable[[], None], on_restart: Callable[[], None],
                 on_exit: Callable[[], None], state: str = "starting",
                 icon_factory: Callable[..., Any] = _pystray_icon) -> None:
        self.port = port
        self._on_open, self._on_restart, self._on_exit = on_open, on_restart, on_exit
        self._factory = icon_factory
        self.state = state
        self.icon: Any = None
        self._unfollow: Callable[[], None] | None = None

    def menu_items(self) -> list[tuple[str, Callable[[], None], bool]]:
        return [("Open Jarvis", self._on_open, True),
                ("Restart Jarvis", self._on_restart, False),
                ("Exit Jarvis", self._on_exit, False)]

    def _title(self) -> str:
        return f"Jarvis: {self.state}"

    def start(self) -> bool:
        try:
            self.icon = self._factory("jarvis", build_icon(), self._title(), self.menu_items())
            self.icon.run_detached()
            return True
        except Exception as exc:
            log.info("tray not started (%s: %s)", type(exc).__name__, exc)
            self.icon = None
            return False

    def set_state(self, state: str) -> None:
        self.state = state
        if self.icon is not None:
            try:
                self.icon.title = self._title()
            except Exception:
                pass

    def follow(self, hub) -> None:
        def on_msg(msg: dict) -> None:
            if msg.get("type") == "state":
                self.set_state(msg["state"])

        self._unfollow = hub.subscribe(on_msg)

    def stop(self) -> None:
        if self._unfollow is not None:
            self._unfollow()
            self._unfollow = None
        icon, self.icon = self.icon, None
        if icon is not None:
            try:
                icon.stop()
            except Exception:
                pass


def start_tray(*, enabled: bool, port: int, hub, on_open, on_restart, on_exit,
               icon_factory: Callable[..., Any] = _pystray_icon) -> Tray | None:
    """Start the tray icon; returns it, or None when disabled or it could not start. Never raises."""
    if not enabled:
        return None
    try:
        tray = Tray(port=port, on_open=on_open, on_restart=on_restart, on_exit=on_exit,
                    state=hub.state, icon_factory=icon_factory)
        if not tray.start():
            return None
        tray.follow(hub)
        return tray
    except Exception as exc:
        log.info("tray not started (%s: %s)", type(exc).__name__, exc)
        return None
