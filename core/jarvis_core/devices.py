"""Device hub: who is connected, who owns the voice, and the one running reply."""
from __future__ import annotations

import asyncio
import contextlib
import logging
import uuid

from fastapi import WebSocket
from jarvis_shared import protocol as p

from jarvis_core.brain import Session

log = logging.getLogger(__name__)
ROLE_ORDER = ("pc", "lenovo")  # voice owner preference


class DeviceHub:
    def __init__(self, brain) -> None:
        self.brain = brain
        self.session = Session()
        self._devices: dict[str, tuple[str, WebSocket]] = {}
        self._reply: asyncio.Task | None = None
        self._reply_info: tuple[str, str, str] | None = None  # reply_id, utterance_id, device_id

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

    async def register(self, device_id: str, role: str, ws: WebSocket) -> str | None:
        """Add a device (replacing any same-id connection). Returns the previous voice owner."""
        previous = self.voice_owner()
        old = self._devices.get(device_id)
        self._devices[device_id] = (role, ws)
        if old is not None:
            with contextlib.suppress(Exception):
                await old[1].close(code=4409)
        return previous

    async def unregister(self, device_id: str, ws: WebSocket) -> None:
        current = self._devices.get(device_id)
        if current is None or current[1] is not ws:
            return  # already replaced
        previous = self.voice_owner()
        del self._devices[device_id]
        if self._reply_info and self._reply_info[2] == device_id:
            await self._cancel_reply(notify=False)
        await self.announce(previous)

    async def announce(self, previous: str | None, *, exclude: str | None = None) -> None:
        """Tell every connected device its voice role, if the owner changed."""
        owner = self.voice_owner()
        if owner == previous:
            return
        for device_id in list(self._devices):
            if device_id != exclude:
                await self.send(device_id, p.VoiceRole(active=device_id == owner))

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
        owner = self.voice_owner()
        if notice.speak and owner is not None:
            await self.send(owner, notice)

    # ---- replies --------------------------------------------------------
    async def on_utterance(self, device_id: str, u: p.Utterance) -> None:
        if device_id != self.voice_owner():
            log.info("ignoring utterance from non-owner device %s", device_id)
            return
        await self._cancel_reply(notify=True)
        reply_id = uuid.uuid4().hex
        self._reply_info = (reply_id, u.utterance_id, device_id)
        self._reply = asyncio.create_task(self._run_reply(reply_id, u, device_id))

    async def on_interrupt(self, i: p.Interrupt) -> None:
        if self._reply_info and self._reply_info[0] == i.reply_id:
            await self._cancel_reply(notify=True)

    async def _run_reply(self, reply_id: str, u: p.Utterance, device_id: str) -> None:
        try:
            async for chunk in self.brain.respond(u.text, self.session, device=device_id):
                await self.send(device_id, p.ReplyChunk(
                    reply_id=reply_id, utterance_id=u.utterance_id, text=chunk, final=False))
            await self.send(device_id, p.ReplyChunk(
                reply_id=reply_id, utterance_id=u.utterance_id, text="", final=True))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("reply failed (%s)", type(exc).__name__)
            await self.send(device_id, p.ReplyChunk(
                reply_id=reply_id, utterance_id=u.utterance_id, text="", final=True))

    async def _cancel_reply(self, *, notify: bool) -> None:
        task, info = self._reply, self._reply_info
        self._reply = self._reply_info = None
        if task is None or info is None or task.done():
            return
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task
        if notify:
            reply_id, utterance_id, device_id = info
            await self.send(device_id, p.ReplyChunk(
                reply_id=reply_id, utterance_id=utterance_id, text="", final=True))

    async def shutdown(self) -> None:
        await self._cancel_reply(notify=False)
