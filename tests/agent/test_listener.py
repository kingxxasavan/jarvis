"""Listener: wake word, conversation follow-up, turn end, barge-in (scripted fake engines)."""
from __future__ import annotations

import numpy as np

from jarvis_agent.audio.listener import BargeIn, Listener, UtteranceReady, WakeHeard

FRAME = 512
DT = FRAME / 16000  # 32 ms

SIL, SPEECH, WAKE = 0.0, 1.0, 2.0  # what a scripted frame "contains"


def frame(kind: float) -> np.ndarray:
    return np.full(FRAME, kind, dtype=np.float32)


class FakeWake:
    def __init__(self) -> None:
        self.resets = 0

    def score(self, f: np.ndarray) -> float:
        return 1.0 if f[0] == WAKE else 0.0

    def reset(self) -> None:
        self.resets += 1


class FakeVad:
    def prob(self, f: np.ndarray) -> float:
        return 1.0 if f[0] >= SPEECH else 0.0

    def reset(self) -> None:
        pass


class FakeTurn:
    def __init__(self, done: bool = True) -> None:
        self.done = done
        self.calls: list[float] = []

    def complete(self, audio: np.ndarray, pause_s: float) -> bool:
        self.calls.append(pause_s)
        return self.done


class FakeStt:
    def __init__(self, text: str = "what do you know about Deval") -> None:
        self.text = text
        self.heard: list[np.ndarray] = []

    def transcribe(self, audio: np.ndarray) -> str:
        self.heard.append(audio)
        return self.text


class Rig:
    def __init__(self, *, turn_done: bool = True, text: str = "what do you know about Deval",
                 **kw) -> None:
        self.playing = False
        self.turn = FakeTurn(turn_done)
        self.stt = FakeStt(text)
        self.wake = FakeWake()
        self.listener = Listener(
            self.wake, FakeVad(), self.turn, self.stt,
            playing=lambda: self.playing, **kw)
        self.now = 100.0
        self.events: list = []

    def feed(self, kind: float, n: int) -> list:
        out = []
        for _ in range(n):
            self.now += DT
            out += self.listener.on_frame(frame(kind), self.now)
        self.events += out
        return out

    def of(self, cls) -> list:
        return [e for e in self.events if isinstance(e, cls)]


def test_wake_then_speech_then_turn_end_gives_one_utterance():
    r = Rig()
    r.feed(SIL, 10)
    r.feed(WAKE, 10)
    r.feed(SPEECH, 30)
    last_speech = r.now
    r.feed(SIL, 40)
    assert len(r.of(WakeHeard)) == 1
    utts = r.of(UtteranceReady)
    assert len(utts) == 1
    u = utts[0]
    assert u.wake is True and u.text == "what do you know about Deval"
    assert abs(u.ended_at - last_speech) < 1e-6
    assert r.events.index(r.of(WakeHeard)[0]) < r.events.index(u)
    assert len(r.stt.heard) == 1
    assert len(r.stt.heard[0]) >= 30 * FRAME  # the whole request went to speech-to-text


def test_speech_without_wake_gives_nothing():
    r = Rig()
    r.feed(SPEECH, 30)
    r.feed(SIL, 60)
    assert r.events == []
    assert r.stt.heard == []


def test_follow_up_within_window_needs_no_wake():
    r = Rig(follow_up_s=8)
    r.playing = True
    r.feed(SIL, 20)
    r.playing = False  # the reply finished
    r.feed(SIL, int(2.0 / DT))
    r.feed(SPEECH, 20)
    r.feed(SIL, 40)
    utts = r.of(UtteranceReady)
    assert len(utts) == 1 and utts[0].wake is False


def test_follow_up_window_closes_after_8s():
    r = Rig(follow_up_s=8)
    r.playing = True
    r.feed(SIL, 20)
    r.playing = False
    r.feed(SIL, int(9.0 / DT))
    r.feed(SPEECH, 20)
    r.feed(SIL, 40)
    assert r.of(UtteranceReady) == []


def test_conversation_stays_open_after_an_utterance():
    r = Rig(follow_up_s=8)
    r.feed(WAKE, 5)
    r.feed(SPEECH, 20)
    r.feed(SIL, 40)
    assert len(r.of(UtteranceReady)) == 1
    r.feed(SIL, int(1.0 / DT))  # waiting for the reply
    r.feed(SPEECH, 20)
    r.feed(SIL, 40)
    utts = r.of(UtteranceReady)
    assert len(utts) == 2 and utts[1].wake is False


def test_barge_in_after_250ms_of_speech_while_playing():
    r = Rig(barge_in_ms=250)
    r.playing = True
    r.feed(SIL, 10)
    assert r.feed(SPEECH, 7) == []  # 224 ms: not yet
    out = r.feed(SPEECH, 1)  # 256 ms
    assert [type(e) for e in out] == [BargeIn]
    r.playing = False  # the voice loop stops the player
    r.feed(SPEECH, 20)
    r.feed(SIL, 40)
    assert len(r.of(BargeIn)) == 1
    utts = r.of(UtteranceReady)
    assert len(utts) == 1 and utts[0].wake is False
    assert len(r.stt.heard[0]) >= 28 * FRAME  # the speech that barged in is kept


def test_short_noise_while_playing_is_not_barge_in():
    r = Rig(barge_in_ms=250)
    r.playing = True
    for _ in range(5):
        r.feed(SPEECH, 4)
        r.feed(SIL, 3)
    assert r.of(BargeIn) == []


def test_wake_mode_ignores_plain_speech_but_wake_barges_in():
    r = Rig(barge_in="wake")
    r.playing = True
    r.feed(SPEECH, 30)
    assert r.of(BargeIn) == []
    out = r.feed(WAKE, 1)
    assert [type(e) for e in out] == [BargeIn, WakeHeard]


def test_empty_transcript_gives_nothing():
    r = Rig(text="   ")
    r.feed(WAKE, 5)
    r.feed(SPEECH, 20)
    r.feed(SIL, 40)
    assert r.of(UtteranceReady) == []
    assert len(r.stt.heard) == 1


def test_turn_not_complete_waits_until_max_pause():
    r = Rig(turn_done=False, max_pause_s=1.2)
    r.feed(WAKE, 5)
    r.feed(SPEECH, 20)
    r.feed(SIL, int(1.0 / DT))
    assert r.of(UtteranceReady) == []
    assert r.turn.calls  # the turn model was asked
    r.feed(SIL, int(0.4 / DT))
    assert len(r.of(UtteranceReady)) == 1


def test_wake_alone_is_sent_so_jarvis_can_answer():
    r = Rig(text="Hey Jarvis.")
    r.feed(SIL, 20)
    r.feed(WAKE, 1)  # the detector fires at the end of the phrase
    r.feed(SIL, 40)
    utts = r.of(UtteranceReady)
    assert len(utts) == 1 and utts[0].wake is True
    assert len(r.stt.heard[0]) >= int(0.3 * 16000)  # the phrase itself (preroll) was kept


def test_own_voice_tail_after_playback_is_not_a_follow_up():
    """Speakers: the mic still hears Jarvis for a moment after the player's queue empties."""
    r = Rig(barge_in="wake")
    r.playing = True
    r.feed(SPEECH, 60)  # his own voice through the mic
    r.playing = False
    r.feed(SPEECH, 4)  # the last ~130 ms still coming out of the speaker
    r.feed(SIL, 60)
    assert r.of(UtteranceReady) == []
    assert r.stt.heard == []


def test_follow_up_still_works_once_the_echo_has_died_down():
    r = Rig(barge_in="wake")
    r.playing = True
    r.feed(SPEECH, 60)
    r.playing = False
    r.feed(SPEECH, 4)
    r.feed(SIL, 20)
    r.feed(SPEECH, 20)  # Savan answers
    r.feed(SIL, 40)
    utts = r.of(UtteranceReady)
    assert len(utts) == 1 and utts[0].wake is False
    heard = r.stt.heard[0]
    # his 20 frames of words and some quiet around them, none of Jarvis's 64 echo frames
    assert int((heard == SPEECH).sum()) == 20 * FRAME
