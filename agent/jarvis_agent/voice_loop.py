"""Wires the listener to the link and the voice: what he says goes to the core, replies are spoken."""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import Callable
from typing import Any

import numpy as np

from jarvis_agent.audio.listener import BargeIn, Event, UtteranceReady, WakeHeard
from jarvis_shared.protocol import (
    HelloAck,
    Interrupt,
    Message,
    Notice,
    ReplyChunk,
    Utterance,
    VoiceRole,
)
from jarvis_shared.speech_text import to_speech

log = logging.getLogger(__name__)

OFFLINE_LINE = "I can't reach the server right now, sir."
REPLY_STALE_S = 15  # a reply whose last chunk never came stops counting as speaking


class VoiceLoop:
    def __init__(
        self, link: Any, listener: Any, voice: Any, player: Any, *,
        device_id: str, clock: Callable[[], float] = time.monotonic, hub: Any = None,
    ) -> None:
        self._link = link
        self._listener = listener
        self._voice = voice
        self._player = player
        self._device_id = device_id
        self._clock = clock
        self._hub = hub  # optional StatusHub for the GUI
        self._thinking_since = float("-inf")
        self._latest_utt: str | None = None
        self._ended_at: dict[str, float] = {}  # utterance id -> end of speech (listener clock)
        self._reply_id: str | None = None
        self._cancelled: set[str] = set()
        self._speak_lock = asyncio.Lock()
        self._synth_busy = 0
        self._reply_open = False  # a reply has started and its final chunk hasn't come
        self._reply_seen_at = float("-inf")
        self._tasks: set[asyncio.Task] = set()
        self.latencies_ms: list[float] = []

    # ---- the GUI -------------------------------------------------------------

    def _hud_state(self, state: str) -> None:
        if self._hub is not None:
            self._hub.set_state(state)

    def _hud_event(self, kind: str, text: str) -> None:
        if self._hub is not None and text.strip():
            self._hub.add_event(kind, text)

    def observe_frame(self, frame: np.ndarray) -> None:
        """Mic level for the GUI meter (speech is about 0.02-0.2 RMS, so it is scaled up)."""
        if self._hub is not None and frame.size:
            rms = float(np.sqrt(np.mean(np.square(frame, dtype=np.float32))))
            self._hub.set_mic_level(rms * 5)

    def sync_state(self) -> None:
        """Bring the GUI state in line with what is really happening (called on every frame)."""
        hub = self._hub
        if hub is None:
            return
        state = hub.state
        if state in ("starting", "loading", "stopped"):
            return
        if getattr(self._listener, "capturing", False) is True:
            hub.set_state("hearing")
        elif state == "hearing":
            hub.set_state("waiting")  # woke up but he said nothing
        elif state == "speaking" and not self.speaking:
            hub.set_state("waiting")
        elif state == "thinking" and self._clock() - self._thinking_since > REPLY_STALE_S * 2:
            hub.set_state("waiting")  # no reply ever came
        elif state == "waiting" and self.speaking:
            hub.set_state("speaking")

    # ---- speaking ----------------------------------------------------------

    @property
    def speaking(self) -> bool:
        """Jarvis is talking: a reply is under way, a sentence is being made, or audio is queued."""
        reply = self._reply_open and self._clock() - self._reply_seen_at < REPLY_STALE_S
        return self._synth_busy > 0 or reply or bool(self._player.is_playing)

    async def say(self, text: str) -> None:
        text = to_speech(text)
        if text:
            await self._speak(text)

    def notice(self, text: str) -> None:
        """For the link's own notices ("I've lost the server", "Back online"). Only the machine
        that has the voice says them, so the PC and the Lenovo don't talk at once."""
        if not self._link.voice_active:
            log.info("not the voice owner, not saying: %s", text)
            return
        task = asyncio.get_running_loop().create_task(self.say(text))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _speak(self, text: str, wanted: Callable[[], bool] = lambda: True) -> bool:
        self._synth_busy += 1
        try:
            async with self._speak_lock:  # keeps sentences in order
                if not wanted():
                    return False
                audio, rate = await asyncio.to_thread(self._voice.synth, text)
                if audio.size == 0 or not wanted():  # he may have talked over it meanwhile
                    return False
                self._player.play(audio, rate)
                return True
        finally:
            self._synth_busy -= 1

    # ---- from the core -----------------------------------------------------

    async def handle_message(self, msg: Message) -> None:
        if isinstance(msg, ReplyChunk):
            await self._on_chunk(msg)
        elif isinstance(msg, Notice):
            if msg.speak:
                await self.say(msg.text)
        elif isinstance(msg, (VoiceRole, HelloAck)):
            active = msg.active if isinstance(msg, VoiceRole) else msg.voice_active
            if not active:
                self._player.stop()  # the other machine has the voice now

    async def _on_chunk(self, c: ReplyChunk) -> None:
        if c.utterance_id != self._latest_utt or c.reply_id in self._cancelled:
            return  # an answer that was replaced or talked over
        self._reply_id = c.reply_id
        self._reply_open = not c.final
        self._reply_seen_at = self._clock()
        if not c.text.strip():
            return
        wanted = lambda: c.utterance_id == self._latest_utt and c.reply_id not in self._cancelled  # noqa: E731
        self._hud_event("reply", c.text)
        if await self._speak(c.text, wanted):
            self._hud_state("speaking")
            ended = self._ended_at.pop(c.utterance_id, None)
            if ended is not None:
                self.latencies_ms.append((self._clock() - ended) * 1000)

    # ---- from the mic ------------------------------------------------------

    async def process_frame(self, frame: np.ndarray, now: float) -> None:
        if not self._link.voice_active:
            return
        await self.handle_events(self._listener.on_frame(frame, now))

    async def handle_events(self, events: list[Event]) -> None:
        for ev in events:
            if isinstance(ev, BargeIn):
                self._reply_open = False
                self._player.stop()
                rid = self._reply_id
                if rid is not None and rid not in self._cancelled:
                    self._cancelled.add(rid)
                    await self._link.send(Interrupt(device_id=self._device_id, reply_id=rid))
            elif isinstance(ev, WakeHeard):
                log.info("wake word heard")
                self._hud_state("hearing")
            elif isinstance(ev, UtteranceReady):
                await self._send_utterance(ev)

    async def _send_utterance(self, ev: UtteranceReady) -> None:
        utt_id = uuid.uuid4().hex
        msg = Utterance(device_id=self._device_id, utterance_id=utt_id, text=ev.text,
                        wake=ev.wake, ended_at=time.time())
        self._latest_utt = utt_id
        self._reply_id = None
        self._reply_open = False
        if await self._link.send(msg):
            self._ended_at = {utt_id: ev.ended_at}
            log.info("heard: %d words", len(ev.text.split()))
            self._hud_event("heard", ev.text)
            self._thinking_since = self._clock()
            self._hud_state("thinking")
        else:
            self._hud_event("heard", ev.text)
            await self.say(OFFLINE_LINE)

    # ---- running -------------------------------------------------------------

    async def run(self, frames: asyncio.Queue) -> None:
        """frames holds (frame, monotonic time) pairs from the mic."""

        async def from_core() -> None:
            while True:
                msg = await self._link.inbox.get()
                try:
                    await self.handle_message(msg)
                except Exception:  # one bad message must not silence Jarvis
                    log.exception("could not handle a %s from the core", type(msg).__name__)

        async def from_mic() -> None:
            while True:
                frame, now = await frames.get()
                if not self._link.voice_active:
                    continue
                try:
                    self.observe_frame(frame)
                    events = await asyncio.to_thread(self._listener.on_frame, frame, now)
                    await self.handle_events(events)
                    self.sync_state()
                except Exception:
                    log.exception("listening hit an error; still listening")

        await asyncio.gather(from_core(), from_mic())


def wire(link: Any, listener: Any, voice: Any, player: Any, *, device_id: str,
         hub: Any = None) -> VoiceLoop:
    """Build the loop and make the listener treat the whole reply as Jarvis talking."""
    loop = VoiceLoop(link, listener, voice, player, device_id=device_id, hub=hub)
    listener.playing = lambda: loop.speaking
    return loop
