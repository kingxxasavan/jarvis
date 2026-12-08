"""Outbound WebSocket link from the agent to the core, with reconnect and outage notices."""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidStatus, WebSocketException

from jarvis_shared.protocol import (
    DeviceHello,
    HelloAck,
    Message,
    ProtocolError,
    VoiceRole,
    dump,
    parse,
)

log = logging.getLogger(__name__)

BACKOFF_S = (1, 2, 5, 10, 30)
REFUSED_RETRY_S = 60
HELLO_TIMEOUT_S = 10
CLOSE_BAD_KEY = 4401
CLOSE_REPLACED = 4409  # another connection with this device id took the slot

MSG_LOST = "I've lost the server, sir. Still trying."
MSG_BACK = "Back online."
MSG_REFUSED = "The server refused my key, sir. Run the installer again."


class _Refused(Exception):
    """The server closed with 4401 (bad key)."""


class Link:
    def __init__(
        self,
        url: str,
        device_id: str,
        role: str,
        key: str,
        on_notice: Callable[[str], None],
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        outage_after_s: float = 10,
        hello_timeout_s: float = HELLO_TIMEOUT_S,
    ) -> None:
        self._url = url
        self._device_id = device_id
        self._role = role
        self._key = key  # never logged or printed
        self._on_notice = on_notice
        self._clock = clock
        self._sleep = sleep
        self._outage_after_s = outage_after_s
        self._hello_timeout_s = hello_timeout_s
        self.inbox: asyncio.Queue[Message] = asyncio.Queue()
        # The PC has the voice unless the core says otherwise; the Lenovo waits to be told.
        self.voice_active = role == "pc"
        self.connected = False
        self.last_error: str | None = None  # why the last attempt failed (no secrets)
        self._ws = None
        self._stop = asyncio.Event()
        self._down_since: float | None = None
        self._lost_notified = False
        self._refused_notified = False

    # ---- public API -------------------------------------------------

    async def send(self, msg: Message) -> bool:
        ws = self._ws
        if ws is None or not self.connected:
            return False
        try:
            await ws.send(dump(msg))
        except Exception:
            return False
        return True

    async def stop(self) -> None:
        self._stop.set()
        ws = self._ws
        if ws is not None:
            try:
                await ws.close()
            except Exception:
                pass

    async def run(self) -> None:
        attempt = 0
        while not self._stop.is_set():
            refused = False
            self._acked = False
            self._replaced = False
            try:
                await self._session()
            except _Refused:
                refused = True
                if not self._refused_notified:
                    self._refused_notified = True
                    self._on_notice(MSG_REFUSED)
            except (OSError, WebSocketException, TimeoutError, ProtocolError) as exc:
                detail = type(exc).__name__
                resp = getattr(exc, "response", None)
                if isinstance(exc, InvalidStatus) and resp is not None:
                    detail += f" (HTTP {resp.status_code})"
                self.last_error = detail
                log.warning("link attempt failed: %s", detail)
            finally:
                self.connected = False
                self._ws = None
            if self._stop.is_set():
                break
            self._mark_down()
            if self._replaced:
                log.warning("another device with id %r replaced this link", self._device_id)
            elif self._acked:
                attempt = 0  # was up and then lost: start the backoff over
            if refused:
                delay = REFUSED_RETRY_S
            else:
                delay = BACKOFF_S[min(attempt, len(BACKOFF_S) - 1)]
                attempt += 1
            await self._pause(delay, refused)

    # ---- internals --------------------------------------------------

    _acked = False
    _replaced = False

    def _mark_down(self) -> None:
        if self._down_since is None:
            self._down_since = self._clock()

    def _maybe_notify_lost(self) -> None:
        if (
            self._down_since is not None
            and not self._lost_notified
            and not self._refused_notified
            and self._clock() - self._down_since >= self._outage_after_s
        ):
            self._lost_notified = True
            self._on_notice(MSG_LOST)

    async def _pause(self, delay: float, refused: bool) -> None:
        """Sleep `delay`, firing the outage notice on time if it falls inside it."""
        if not refused:
            self._maybe_notify_lost()
            if not self._lost_notified and self._down_since is not None:
                rem = self._down_since + self._outage_after_s - self._clock()
                if 0 < rem < delay:
                    if await self._interruptible(rem):
                        return
                    delay -= rem
                    self._maybe_notify_lost()
        await self._interruptible(delay)

    async def _interruptible(self, delay: float) -> bool:
        """Sleep via the injected sleep; return True if stop() fired first."""
        sleeper = asyncio.ensure_future(self._sleep(delay))
        stopper = asyncio.ensure_future(self._stop.wait())
        try:
            await asyncio.wait({sleeper, stopper}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for t in (sleeper, stopper):
                t.cancel()
        return self._stop.is_set()

    async def _session(self) -> None:
        async with connect(
            self._url,
            ping_interval=5,
            ping_timeout=5,
            max_size=64 * 1024,
            open_timeout=10,
        ) as ws:
            self._ws = ws
            await ws.send(dump(DeviceHello(
                device_id=self._device_id, role=self._role, key=self._key)))  # type: ignore[arg-type]
            try:
                await self._handshake(ws)
                async for raw in ws:
                    self._deliver(raw)
            except ConnectionClosed as exc:
                code = exc.rcvd.code if exc.rcvd is not None else None
                if code == CLOSE_BAD_KEY:
                    raise _Refused from None
                self._replaced = code == CLOSE_REPLACED
                if not self._acked:
                    raise

    async def _handshake(self, ws) -> None:
        raw = await asyncio.wait_for(ws.recv(), self._hello_timeout_s)
        ack = parse(raw if isinstance(raw, str) else raw.decode("utf-8", "replace"))
        if not isinstance(ack, HelloAck) or not ack.ok:
            raise ProtocolError("hello not acknowledged")
        self._acked = True
        self.connected = True
        self.voice_active = ack.voice_active
        self._refused_notified = False
        self._down_since = None
        if self._lost_notified:
            self._lost_notified = False
            self._on_notice(MSG_BACK)
        self.inbox.put_nowait(ack)

    def _deliver(self, raw: str | bytes) -> None:
        try:
            msg = parse(raw if isinstance(raw, str) else raw.decode("utf-8", "replace"))
        except ProtocolError as exc:
            log.warning("skipping malformed server message: %s", exc)
            return
        if isinstance(msg, VoiceRole):
            self.voice_active = msg.active
        elif isinstance(msg, HelloAck):
            self.voice_active = msg.voice_active
        self.inbox.put_nowait(msg)
