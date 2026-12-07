"""The listening state machine: wake word, follow-up window, turn end and barge-in.

Fed one 16 kHz mono frame at a time. The engines (wake, vad, turn, stt) are passed in, so
the logic is tested with scripted fakes and runs with the real models on the PC.
"""
from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, Protocol

import numpy as np

RATE = 16000


class WakeEngine(Protocol):
    def score(self, frame: np.ndarray) -> float: ...
    def reset(self) -> None: ...


class VadEngine(Protocol):
    def prob(self, frame: np.ndarray) -> float: ...
    def reset(self) -> None: ...


class TurnEngine(Protocol):
    def complete(self, audio: np.ndarray, pause_s: float) -> bool: ...


class SttEngine(Protocol):
    def transcribe(self, audio: np.ndarray) -> str: ...


@dataclass(frozen=True)
class WakeHeard:
    pass


@dataclass(frozen=True)
class UtteranceReady:
    text: str
    wake: bool
    ended_at: float


@dataclass(frozen=True)
class BargeIn:
    pass


Event = WakeHeard | UtteranceReady | BargeIn


class Listener:
    def __init__(
        self,
        wake: WakeEngine,
        vad: VadEngine,
        turn: TurnEngine,
        stt: SttEngine,
        *,
        follow_up_s: float = 8,
        barge_in_ms: int = 250,
        barge_in: Literal["speech", "wake"] = "speech",
        wake_threshold: float = 0.5,
        speech_threshold: float = 0.5,
        playing: Callable[[], bool] = lambda: False,
        min_pause_s: float = 0.25,
        max_pause_s: float = 1.2,
        turn_check_every_s: float = 0.2,
        start_speech_s: float = 0.09,
        max_utterance_s: float = 30.0,
        preroll_s: float = 0.4,
        wake_cooldown_s: float = 1.5,
        echo_tail_s: float = 0.4,
    ) -> None:
        self._wake, self._vad, self._turn, self._stt = wake, vad, turn, stt
        self._follow_up_s = follow_up_s
        self._barge_in_s = barge_in_ms / 1000
        self._barge_in_mode = barge_in
        self._wake_threshold = wake_threshold
        self._speech_threshold = speech_threshold
        # True while Jarvis talks. The voice loop swaps in its own "speaking" so that the
        # gap between two sentences still counts.
        self.playing = playing
        self._min_pause_s = min_pause_s
        self._max_pause_s = max_pause_s
        self._turn_every_s = turn_check_every_s
        self._start_speech_s = start_speech_s
        self._max_utt_s = max_utterance_s
        self._preroll_s = preroll_s
        self._wake_cooldown_s = wake_cooldown_s
        self._echo_tail_s = echo_tail_s
        self._echo_until = float("-inf")

        self._preroll: deque[np.ndarray] = deque()
        self._preroll_len = 0
        self._was_playing = False
        self._follow_until = float("-inf")
        self._wake_quiet_until = float("-inf")
        self._speech_run = 0.0  # seconds of unbroken speech (outside a capture)
        # capture state
        self._capturing = False
        self._cap: list[np.ndarray] = []
        self._cap_wake = False
        self._cap_start = 0.0
        self._last_speech = 0.0
        self._next_turn_check = 0.0

    @property
    def capturing(self) -> bool:
        return self._capturing

    def on_frame(self, frame: np.ndarray, now: float) -> list[Event]:
        frame = np.asarray(frame, dtype=np.float32).reshape(-1)
        dur = frame.size / RATE
        playing = self.playing()
        if self._was_playing and not playing:
            # The reply just finished. The speaker and the mic lag the player a little, so
            # what the mic hears for a moment is still Jarvis: forget it and don't count it.
            self._follow_until = now + self._follow_up_s
            self._echo_until = now + self._echo_tail_s
            self._speech_run = 0.0
        self._was_playing = playing
        in_echo = now < self._echo_until

        woke = self._wake.score(frame) >= self._wake_threshold and now >= self._wake_quiet_until
        speech = self._vad.prob(frame) >= self._speech_threshold
        if in_echo:
            self._preroll.clear()
            self._preroll_len = 0
        else:
            self._remember(frame)

        if self._capturing:
            return self._continue_capture(frame, now, speech)

        events: list[Event] = []
        # In "wake" mode (speakers) the mic hears Jarvis while he talks: that is not Savan.
        counts = speech and not in_echo and not (playing and self._barge_in_mode == "wake")
        self._speech_run = self._speech_run + dur if counts else 0.0
        if woke:
            self._wake.reset()
            self._wake_quiet_until = now + self._wake_cooldown_s
            if playing:
                events.append(BargeIn())
            events.append(WakeHeard())
            self._start_capture(now, wake=True)
        elif playing:
            if self._barge_in_mode == "speech" and self._speech_run >= self._barge_in_s:
                events.append(BargeIn())
                self._start_capture(now, wake=False)
        elif now < self._follow_until and self._speech_run >= self._start_speech_s:
            self._start_capture(now, wake=False)
        return events

    # ---- internals -------------------------------------------------------

    def _remember(self, frame: np.ndarray) -> None:
        self._preroll.append(frame)
        self._preroll_len += frame.size
        while self._preroll and self._preroll_len - self._preroll[0].size >= self._preroll_s * RATE:
            self._preroll_len -= self._preroll.popleft().size

    def _start_capture(self, now: float, *, wake: bool) -> None:
        # Every capture starts on speech (the wake phrase, or speech already heard),
        # which the preroll holds; "Hey Jarvis" alone is sent, so he can answer "Sir?".
        self._capturing = True
        self._cap = list(self._preroll)
        self._cap_wake = wake
        self._cap_start = now
        self._last_speech = now
        self._next_turn_check = 0.0
        self._speech_run = 0.0

    def _continue_capture(self, frame: np.ndarray, now: float, speech: bool) -> list[Event]:
        self._cap.append(frame)
        if speech:
            self._last_speech = now
            self._next_turn_check = 0.0
            if now - self._cap_start >= self._max_utt_s:
                return self._finish(now)
            return []
        pause = now - self._last_speech
        if pause >= self._max_pause_s or now - self._cap_start >= self._max_utt_s:
            return self._finish(now)
        if pause >= self._min_pause_s and now >= self._next_turn_check:
            self._next_turn_check = now + self._turn_every_s
            if self._turn.complete(np.concatenate(self._cap), pause):
                return self._finish(now)
        return []

    def _finish(self, now: float) -> list[Event]:
        audio = np.concatenate(self._cap) if self._cap else np.zeros(0, dtype=np.float32)
        wake, ended_at = self._cap_wake, self._last_speech
        self._capturing = False
        self._cap = []
        self._speech_run = 0.0
        self._vad.reset()
        text = self._stt.transcribe(audio).strip()
        if not text:
            return []
        self._follow_until = now + self._follow_up_s  # the conversation stays open
        return [UtteranceReady(text=text, wake=wake, ended_at=ended_at)]
