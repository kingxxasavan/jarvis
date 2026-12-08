"""Live status HUD: what Jarvis is doing, what it heard and said, and every warning or error.

StatusHub holds the state in-process; serve_hud shows it on http://127.0.0.1:<port> (local only).
The GUI is optional: if its port is busy Jarvis carries on without it.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import deque
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from websockets.asyncio.server import serve
from websockets.datastructures import Headers
from websockets.http11 import Response

from jarvis_shared.redact import redact

log = logging.getLogger(__name__)

STATES = ("starting", "loading", "waiting", "hearing", "thinking", "speaking", "stopped")
KINDS = ("heard", "reply", "notice", "warning", "error", "info")
MAX_EVENTS = 200
MIC_INTERVAL_S = 0.1
MAX_TEXT = 2000
HTML_PATH = Path(__file__).with_name("hud.html")


class StatusHub:
    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self.state = "starting"
        self.connected = False
        self.last_error: str | None = None
        self.mic_level = 0.0
        self._mic_sent_at = float("-inf")
        self._events: deque[dict[str, str]] = deque(maxlen=MAX_EVENTS)
        self._subs: list[Callable[[dict], None]] = []

    def subscribe(self, fn: Callable[[dict], None]) -> Callable[[], None]:
        self._subs.append(fn)

        def unsubscribe() -> None:
            if fn in self._subs:
                self._subs.remove(fn)

        return unsubscribe

    def _emit(self, msg: dict) -> None:
        for fn in list(self._subs):
            try:
                fn(msg)
            except Exception:  # a broken viewer must never break Jarvis
                pass

    def _server(self) -> dict[str, Any]:
        return {"connected": self.connected, "error": self.last_error}

    def set_state(self, state: str) -> None:
        if state not in STATES:
            raise ValueError(f"unknown state {state!r}")
        if state != self.state:
            self.state = state
            self._emit({"type": "state", "state": state})

    def set_server(self, connected: bool, error: str | None = None) -> None:
        error = redact(error)[:MAX_TEXT] if error else None
        if connected:
            error = None
        if (connected, error) != (self.connected, self.last_error):
            self.connected, self.last_error = connected, error
            self._emit({"type": "server", "server": self._server()})

    def set_mic_level(self, level: float) -> None:
        self.mic_level = min(1.0, max(0.0, float(level)))
        now = self._clock()
        if now - self._mic_sent_at >= MIC_INTERVAL_S:
            self._mic_sent_at = now
            self._emit({"type": "mic", "level": round(self.mic_level, 3)})

    def add_event(self, kind: str, text: str) -> None:
        if kind not in KINDS:
            raise ValueError(f"unknown event kind {kind!r}")
        ev = {"t": datetime.now().astimezone().isoformat(timespec="seconds"),
              "kind": kind, "text": redact(str(text))[:MAX_TEXT]}
        self._events.append(ev)
        self._emit({"type": "event", "event": ev})

    def snapshot(self) -> dict[str, Any]:
        return {"type": "snapshot", "state": self.state, "server": self._server(),
                "mic_level": round(self.mic_level, 3), "events": list(self._events)}


class HudLogHandler(logging.Handler):
    """WARNING and above become events (one line, no traceback) for the GUI."""

    def __init__(self, hub: StatusHub) -> None:
        super().__init__(level=logging.WARNING)
        self._hub = hub

    def emit(self, record: logging.LogRecord) -> None:
        try:
            text = " ".join(record.getMessage().split())
            if record.exc_info and record.exc_info[0] is not None:
                exc = record.exc_info[1]
                detail = " ".join(str(exc).split())
                text += f" ({record.exc_info[0].__name__}{': ' + detail if detail else ''})"
            kind = "warning" if record.levelno < logging.ERROR else "error"
            self._hub.add_event(kind, text)
        except Exception:
            pass


def _origin_ok(origin: str | None) -> bool:
    if not origin:
        return True
    return urlsplit(origin).hostname in ("127.0.0.1", "localhost", "::1")


def _response(status: int, reason: str, body: bytes, content_type: str) -> Response:
    headers = Headers([("Content-Type", content_type), ("Content-Length", str(len(body))),
                       ("Cache-Control", "no-store"), ("Connection", "close")])
    return Response(status, reason, headers, body)


async def serve_hud(hub: StatusHub, host: str = "127.0.0.1", port: int = 8766):
    """Start the HUD server. Returns it, or None if it could not start (never raises)."""
    if host not in ("127.0.0.1", "localhost", "::1"):
        host = "127.0.0.1"

    async def handler(ws) -> None:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[dict] = asyncio.Queue()
        unsub = hub.subscribe(lambda m: loop.call_soon_threadsafe(queue.put_nowait, m))
        async def pump() -> None:
            await ws.send(json.dumps(hub.snapshot()))
            while True:
                await ws.send(json.dumps(await queue.get()))

        sender = asyncio.ensure_future(pump())
        closed = asyncio.ensure_future(ws.wait_closed())
        try:
            await asyncio.wait({sender, closed}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            unsub()
            for t in (sender, closed):
                t.cancel()
            await asyncio.gather(sender, closed, return_exceptions=True)

    def gate(connection, request):
        path = urlsplit(request.path).path
        if path == "/events":
            if not _origin_ok(request.headers.get("Origin")):
                return _response(403, "Forbidden", b"forbidden", "text/plain; charset=utf-8")
            return None
        if path in ("/", "/index.html"):
            return _response(200, "OK", HTML_PATH.read_bytes(), "text/html; charset=utf-8")
        return _response(404, "Not Found", b"not found", "text/plain; charset=utf-8")

    try:
        return await serve(handler, host, port, process_request=gate)
    except OSError as exc:
        log.warning("HUD not started, port %s is not available (%s)", port, type(exc).__name__)
        return None
