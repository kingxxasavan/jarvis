"""Voice out: sentence chunker, interruptible player and the Piper voice."""
from __future__ import annotations

import threading
import time
from pathlib import Path

import numpy as np
import pytest

from jarvis_agent.voice.chunker import SentenceChunker
from jarvis_agent.voice.player import Player
from jarvis_agent.voice.tts import PiperVoice

MODELS = Path(__file__).resolve().parents[2] / "agent" / "models"


# ---- chunker ---------------------------------------------------------------

def test_chunker_splits_three_sentences():
    c = SentenceChunker()
    out = c.feed("Done. Leave at six. Mr. Haruska said hi.") + c.flush()
    assert out == ["Done.", "Leave at six.", "Mr. Haruska said hi."]


def test_chunker_streams_pieces_and_keeps_partial_sentence():
    c = SentenceChunker()
    assert c.feed("Done. Le") == ["Done."]
    assert c.feed("ave at six. Mr. Har") == ["Leave at six."]
    assert c.feed("uska said hi.") == []
    assert c.flush() == ["Mr. Haruska said hi."]
    assert c.flush() == []


def test_chunker_does_not_split_numbers_or_titles():
    c = SentenceChunker()
    out = c.feed("You have three point five hours. It is 3.5 really. Ask Mr. Smith. ")
    assert out == ["You have three point five hours.", "It is 3.5 really.", "Ask Mr. Smith."]
    assert c.flush() == []


# ---- player ----------------------------------------------------------------

class FakeStream:
    """Stands in for a sound card: a thread pulls one block per block period."""

    def __init__(self, samplerate: int, blocksize: int, callback) -> None:
        self.samplerate = samplerate
        self.blocksize = blocksize
        self.callback = callback
        self.loud_at: list[float] = []  # times a block with sound went out
        self.active = False
        self._thread: threading.Thread | None = None
        self.closed = False

    def start(self) -> None:
        self.active = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        period = self.blocksize / self.samplerate
        while self.active:
            out = np.zeros((self.blocksize, 1), dtype=np.float32)
            self.callback(out, self.blocksize, None, None)
            if np.any(out != 0) and self.active:
                self.loud_at.append(time.monotonic())
            time.sleep(period)

    def _halt(self) -> None:
        self.active = False
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(1)

    def stop(self) -> None:
        self._halt()

    def abort(self) -> None:
        self._halt()

    def close(self) -> None:
        self._halt()
        self.closed = True


@pytest.fixture
def streams():
    made: list[FakeStream] = []

    def factory(samplerate: int, blocksize: int, callback) -> FakeStream:
        s = FakeStream(samplerate, blocksize, callback)
        made.append(s)
        return s

    factory.made = made
    return factory


def test_player_plays_and_reports_done(streams):
    p = Player(stream_factory=streams)
    assert not p.is_playing
    p.play(np.full(2205, 0.5, dtype=np.float32), 22050)  # 0.1 s
    assert p.is_playing
    assert p.wait_done(2.0)
    assert not p.is_playing
    assert streams.made[0].samplerate == 22050
    assert streams.made[0].loud_at
    p.close()


def test_player_stop_is_silent_within_100ms(streams):
    p = Player(stream_factory=streams)
    p.play(np.full(22050 * 3, 0.5, dtype=np.float32), 22050)  # 3 s
    time.sleep(0.15)
    assert p.is_playing
    t0 = time.monotonic()
    p.stop()
    time.sleep(0.25)
    stream = streams.made[0]
    assert stream.loud_at and stream.loud_at[0] < t0
    assert all(t <= t0 + 0.1 for t in stream.loud_at)
    assert not p.is_playing
    p.close()


def test_player_plays_again_after_stop(streams):
    p = Player(stream_factory=streams)
    p.play(np.full(22050, 0.5, dtype=np.float32), 22050)
    p.stop()
    p.play(np.full(2205, 0.5, dtype=np.float32), 22050)
    assert p.wait_done(2.0)
    assert sum(len(s.loud_at) for s in streams.made) >= 1
    p.close()


def test_player_queues_clips_in_order(streams):
    seen: list[float] = []

    def factory(samplerate, blocksize, callback):
        def spy(out, frames, t, status):
            callback(out, frames, t, status)
            seen.extend(v for v in out[:, 0].tolist() if v != 0)
        return streams(samplerate, blocksize, spy)

    p = Player(stream_factory=factory)
    p.play(np.full(100, 0.25, dtype=np.float32), 22050)
    p.play(np.full(100, 0.75, dtype=np.float32), 22050)
    assert p.wait_done(2.0)
    assert seen == [0.25] * 100 + [0.75] * 100
    p.close()


# ---- Piper voice -----------------------------------------------------------

class FakeChunk:
    def __init__(self, n: int) -> None:
        self.audio_float_array = np.full(n, 0.1, dtype=np.float32)
        self.sample_rate = 22050


class FakeLoaded:
    class config:  # noqa: N801 - mirrors piper's attribute
        sample_rate = 22050

    def synthesize(self, text):
        return [FakeChunk(1000), FakeChunk(500)]


def test_piper_falls_back_to_cpu_when_cuda_fails(tmp_path):
    calls: list[bool] = []

    def loader(path, use_cuda):
        calls.append(use_cuda)
        if use_cuda:
            raise RuntimeError("no CUDA here")
        return FakeLoaded()

    v = PiperVoice(tmp_path / "jarvis-high.onnx", use_cuda=True, loader=loader)
    assert calls == [True, False]
    assert v.device == "cpu"
    audio, rate = v.synth("Good afternoon, sir.")
    assert rate == 22050 and audio.dtype == np.float32 and audio.shape == (1500,)


def test_piper_empty_text_gives_no_audio(tmp_path):
    v = PiperVoice(tmp_path / "x.onnx", use_cuda=False, loader=lambda p, use_cuda: FakeLoaded())
    audio, rate = v.synth("   ")
    assert audio.shape == (0,) and rate == 22050


@pytest.mark.hardware
def test_piper_real_voice_says_good_afternoon():
    model = MODELS / "jarvis-high.onnx"
    if not model.exists():
        pytest.skip("copy jarvis-high.onnx into agent/models first")
    audio, rate = PiperVoice(model).synth("Good afternoon, sir.")
    assert rate == 22050
    assert len(audio) / rate > 0.5
