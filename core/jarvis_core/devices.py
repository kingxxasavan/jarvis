"""Device hub: who is connected, who owns the voice, and the one running reply."""
from __future__ import annotations

import asyncio
import contextlib
import logging
import uuid
from collections import deque

from fastapi import WebSocket
from jarvis_shared import protocol as p

from jarvis_core.brain import Session

log = logging.getLogger(__name__)
ROLE_ORDER = ("pc", "lenovo")  # voice owner preference
MAX_PENDING_NOTICES = 10


class DeviceHub:
    def __init__(self, brain) -> None:
        self.brain = brain
        self.session = Session()
        self._devices: dict[str, tuple[str, WebSocket]] = {}
        self._reply: asyncio.Task | None = None
        self._reply_info: tuple[str, str, str] | None = None  # reply_id, utterance_id, device_id
        self._reply_lock = asyncio.Lock()
        self._pending: deque[p.Notice] = deque(maxlen=MAX_PENDING_NOTICES)
        self._background: set[asyncio.Task] = set()

    # ---- membership -----------------------------------------------------
    def voice_owner(self) -> str | None:
        for role in ROLE_ORDER:
            for device_id, (r, _) in self._devices.items():
                if r == role:
                    return device_id
        return None

    def voice_role(self) -> str | None:
        owner = self.voice_owner()
        return self._devices[owner][0] if owner else None

    def snapshot(self) -> list[dict]:
        return [{"id": i, "role": r} for i, (r, _) in self._devices.items()]

    def is_current(self, device_id: str, ws: WebSocket) -> bool:
        entry = self._devices.get(device_id)
        return entry is not None and entry[1] is ws

    def register(self, device_id: str, role: str, ws: WebSocket) -> tuple[str | None, WebSocket | None]:
        """Swap the device in. Returns (previous voice owner, replaced socket or None).
        The caller sends HelloAck on the new socket, then calls attach()."""
        previous = self.voice_owner()
        old = self._devices.get(device_id)
        self._devices[device_id] = (role, ws)
        return previous, old[1] if old else None

    async def attach(
        self, device_id: str, previous: str | None, replaced: WebSocket | None
    ) -> None:
        if replaced is not None:
            task = asyncio.create_task(_close(replaced, 4409))  # never hold up the new socket
            self._background.add(task)
            task.add_done_callback(self._background.discard)
            await self._cancel_reply(notify=True, only_device=device_id)
        await self.announce(previous, exclude=device_id)

    async def unregister(self, device_id: str, ws: WebSocket) -> None:
        if not self.is_current(device_id, ws):
            return  # already replaced
        previous = self.voice_owner()
        del self._devices[device_id]
        await self._cancel_reply(notify=False, only_device=device_id)
        await self.announce(previous)

    async def announce(self, previous: str | None, *, exclude: str | None = None) -> None:
        """On an owner change: stop a reply whose device lost the voice, tell everyone their
        role. Then hand any undelivered spoken notices to the owner."""
        owner = self.voice_owner()
        if owner != previous:
            if self._reply_info and self._reply_info[2] != owner:
                await self._cancel_reply(notify=True, only_device=self._reply_info[2])
            for device_id in list(self._devices):
                if device_id != exclude:
                    await self.send(device_id, p.VoiceRole(active=device_id == owner))
        await self._flush_pending(owner)

    async def send(self, device_id: str, msg: p.Message) -> bool:
        entry = self._devices.get(device_id)
        if entry is None:
            return False
        try:
            await entry[1].send_text(p.dump(msg))
            return True
        except Exception:
            log.info("send to %s failed (socket closed)", device_id)
            return False

    # ---- notices --------------------------------------------------------
    async def deliver_notice(self, notice: p.Notice) -> None:
        if not notice.speak:
            return
        owner = self.voice_owner()
        if owner is None or not await self.send(owner, notice):
            self._pending.append(notice)

    async def _flush_pending(self, owner: str | None) -> None:
        while owner is not None and self._pending:
            notice = self._pending.popleft()  # take it first so overlapping flushes cannot double-send
            if not await self.send(owner, notice):
                self._pending.appendleft(notice)
                return

    # ---- replies --------------------------------------------------------
    async def on_utterance(self, device_id: str, ws: WebSocket, u: p.Utterance) -> None:
        if not self.is_current(device_id, ws) or device_id != self.voice_owner():
            log.info("ignoring utterance from non-owner device %s", device_id)
            return
        async with self._reply_lock:
            await self._cancel_locked(notify=True)
            if not self.is_current(device_id, ws) or device_id != self.voice_owner():
                return  # lost the voice while the old reply was stopping
            reply_id = uuid.uuid4().hex
            self._reply_info = (reply_id, u.utterance_id, device_id)
            self._reply = asyncio.create_task(self._run_reply(reply_id, u, device_id))

    async def on_interrupt(self, ws: WebSocket, i: p.Interrupt) -> None:
        if self._reply_info and self._reply_info[0] == i.reply_id and self.is_current(
            self._reply_info[2], ws
        ):
            await self._cancel_reply(notify=True, only_reply=i.reply_id)

    async def _run_reply(self, reply_id: str, u: p.Utterance, device_id: str) -> None:
        def chunk(text: str, final: bool) -> p.ReplyChunk:
            return p.ReplyChunk(reply_id=reply_id, utterance_id=u.utterance_id, text=text, final=final)

        try:
            async with contextlib.aclosing(
                self.brain.respond(u.text, self.session, device=device_id)
            ) as pieces:
                async for piece in pieces:
                    await self.send(device_id, chunk(piece, False))
            await self.send(device_id, chunk("", True))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("reply failed (%s)", type(exc).__name__)
            await self.send(device_id, chunk("", True))

    async def _cancel_reply(
        self, *, notify: bool, only_device: str | None = None, only_reply: str | None = None
    ) -> None:
        async with self._reply_lock:
            info = self._reply_info
            if info is None:
                return
            if only_device is not None and info[2] != only_device:
                return
            if only_reply is not None and info[0] != only_reply:
                return
            await self._cancel_locked(notify=notify)

    async def _cancel_locked(self, *, notify: bool) -> None:
        task, info = self._reply, self._reply_info
        self._reply = self._reply_info = None
        if task is None or info is None or task.done():
            return
        task.cancel()
        await asyncio.wait({task})  # a cancel aimed at the caller still propagates
        if notify:
            reply_id, utterance_id, device_id = info
            await self.send(device_id, p.ReplyChunk(
                reply_id=reply_id, utterance_id=utterance_id, text="", final=True))

    async def shutdown(self) -> None:
        await self._cancel_reply(notify=False)
        for t in list(self._background):
            await asyncio.wait({t})


async def _close(ws: WebSocket, code: int) -> None:
    with contextlib.suppress(Exception):
        await ws.close(code=code)
