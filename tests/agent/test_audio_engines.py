"""The real listening engines: mic framing, Silero VAD, wake word, smart-turn, Whisper."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from jarvis_agent.audio.mic import FrameSplitter, Mic
from jarvis_agent.audio.stt import WhisperStt
from jarvis_agent.audio.turn import SilenceTurn, SmartTurn, whisper_features
from jarvis_agent.audio.vad import SileroVad
from jarvis_agent.audio.wake import WakeEngine

MODELS = Path(__file__).resolve().parents[2] / "agent" / "models"
RATE = 16000


def need(path: Path) -> Path:
    if not path.exists():
        pytest.skip(f"model not installed: {path.name}")
    return path


def noise(seconds: float, level: float = 0.01, seed: int = 1) -> np.ndarray:
    return (np.random.default_rng(seed).standard_normal(int(seconds * RATE)) * level).astype(np.float32)


# ---- mic -----------------------------------------------------------------

def test_frame_splitter_makes_fixed_frames_from_any_block_size():
    s = FrameSplitter(512)
    out = s.push(np.arange(300, dtype=np.float32))
    assert out == []
    out = s.push(np.arange(300, 1400, dtype=np.float32))
    assert [f.size for f in out] == [512, 512]
    assert out[0][0] == 0 and out[1][0] == 512
    out = s.push(np.zeros(500, dtype=np.float32))
    assert len(out) == 1 and out[0][0] == 1024


def test_mic_callback_feeds_frames_to_the_queue():
    opened = {}

    class FakeIn:
        def __init__(self, callback):
            self.callback = callback
            self.started = False

        def start(self):
            self.started = True

        def stop(self):
            self.started = False

        def close(self):
            pass

    def factory(samplerate, blocksize, callback):
        opened.update(samplerate=samplerate, blocksize=blocksize)
        opened["stream"] = FakeIn(callback)
        return opened["stream"]

    got: list[np.ndarray] = []
    mic = Mic(got.append, stream_factory=factory)
    mic.start()
    assert opened["samplerate"] == 16000 and opened["stream"].started
    opened["stream"].callback(np.ones((1024, 1), dtype=np.float32), 1024, None, None)
    assert [f.size for f in got] == [512, 512]
    mic.close()


# ---- VAD -----------------------------------------------------------------

def test_bundled_silero_says_silence_and_noise_are_not_speech():
    vad = SileroVad()  # faster-whisper ships this model, so it is always there
    probs = [vad.prob(np.zeros(512, dtype=np.float32)) for _ in range(10)]
    probs += [vad.prob(f) for f in noise(0.64).reshape(-1, 512)]
    assert all(0.0 <= p < 0.5 for p in probs)
    vad.reset()


def test_hail_mary_silero_model_runs_when_installed():
    vad = SileroVad(need(MODELS / "silero_vad.onnx"))
    probs = [vad.prob(f) for f in noise(0.64).reshape(-1, 512)]
    assert all(0.0 <= p < 0.5 for p in probs)


class FakeSession:
    def __init__(self, names, shapes):
        self._inputs = [type("I", (), {"name": n, "shape": s})() for n, s in zip(names, shapes)]
        self.fed: list[dict] = []

    def get_inputs(self):
        return self._inputs

    def run(self, outputs, feed):
        self.fed.append(feed)
        state = [v for k, v in feed.items() if k not in ("input", "sr")]
        return [np.array([[0.9]], dtype=np.float32), *state]


def test_silero_v5_gets_context_state_and_rate():
    sess = FakeSession(["input", "state", "sr"], [[None, None], [2, None, 128], []])
    vad = SileroVad(session=sess)
    assert vad.prob(np.ones(512, dtype=np.float32)) == pytest.approx(0.9)
    vad.prob(np.full(512, 2.0, dtype=np.float32))
    first, second = sess.fed
    assert first["input"].shape == (1, 576) and first["state"].shape == (2, 1, 128)
    assert int(first["sr"]) == 16000
    assert np.all(second["input"][0, :64] == 1.0)  # last 64 samples of the frame before


def test_silero_v4_gets_h_c_and_no_context():
    sess = FakeSession(["input", "sr", "h", "c"], [[None, None], [1], [2, None, 64], [2, None, 64]])
    vad = SileroVad(session=sess)
    vad.prob(np.ones(512, dtype=np.float32))
    fed = sess.fed[0]
    assert fed["input"].shape == (1, 512) and fed["h"].shape == (2, 1, 64)


# ---- wake word -------------------------------------------------------------

class FakeOww:
    def __init__(self):
        self.seen: list[np.ndarray] = []
        self.resets = 0

    def predict(self, x):
        self.seen.append(x)
        return {"hey_jarvis_v0.1": 0.2, "jarvis": 0.7}

    def reset(self):
        self.resets += 1


def test_wake_engine_feeds_int16_and_takes_best_model():
    fake = FakeOww()
    w = WakeEngine(model=fake)
    assert w.score(np.full(512, 0.5, dtype=np.float32)) == pytest.approx(0.7)
    assert fake.seen[0].dtype == np.int16 and fake.seen[0][0] == 16384
    w.reset()
    assert fake.resets == 1


def test_real_hey_jarvis_model_stays_quiet_on_noise():
    oww = MODELS / "openwakeword"
    w = WakeEngine.from_dir(need(oww / "hey_jarvis_v0.1.onnx").parent)
    scores = [w.score(f) for f in noise(2.048).reshape(-1, 512)]
    assert max(scores) < 0.5


# ---- turn end --------------------------------------------------------------

def test_whisper_features_shape_for_smart_turn():
    feats = whisper_features(noise(3.0))
    assert feats.shape == (1, 80, 800) and feats.dtype == np.float32


def test_silence_turn_needs_a_real_pause():
    t = SilenceTurn(pause_s=0.6)
    assert not t.complete(noise(1.0), 0.3)
    assert t.complete(noise(1.0), 0.6)


def test_smart_turn_model_runs_when_installed():
    t = SmartTurn(need(MODELS / "smart-turn-v3.2-cpu.onnx"))
    p = t.probability(noise(2.0))
    assert 0.0 <= p <= 1.0
    assert isinstance(t.complete(noise(2.0), 0.3), bool)


def test_smart_turn_ends_on_long_pause_whatever_the_model_says():
    class Never:
        def run(self, outputs, feed):
            return [np.array([[0.01]], dtype=np.float32)]

        def get_inputs(self):
            return [type("I", (), {"name": "input_features"})()]

    t = SmartTurn(session=Never(), give_up_s=1.0)
    assert not t.complete(noise(1.0), 0.3)
    assert t.complete(noise(1.0), 1.0)


# ---- speech to text ----------------------------------------------------------

class FakeSeg:
    def __init__(self, text):
        self.text = text


class FakeWhisper:
    def __init__(self, texts):
        self.texts = texts
        self.kwargs = None

    def transcribe(self, audio, **kwargs):
        self.kwargs = kwargs
        return iter([FakeSeg(t) for t in self.texts]), None


def test_whisper_falls_back_to_cpu_small_model():
    tried = []

    def factory(model, device, compute_type):
        tried.append((model, device, compute_type))
        if device == "cuda":
            raise RuntimeError("no CUDA")
        return FakeWhisper([" What is", " due?"])

    stt = WhisperStt("whisper-large-v3-turbo", factory=factory)
    assert tried == [("whisper-large-v3-turbo", "cuda", "float16"), ("small.en", "cpu", "int8")]
    assert stt.device == "cpu"
    assert stt.transcribe(noise(1.0)) == "What is due?"


def test_whisper_cpu_only_skips_cuda():
    tried = []

    def factory(model, device, compute_type):
        tried.append((model, device))
        return FakeWhisper(["hi"])

    stt = WhisperStt("whisper-large-v3-turbo", device="cpu", factory=factory)
    assert tried == [("small.en", "cpu")]
    stt.transcribe(noise(0.5))


def test_whisper_asks_for_english_without_its_own_vad():
    fake = FakeWhisper(["ok"])
    stt = WhisperStt("x", factory=lambda m, d, c: fake)
    stt.transcribe(noise(0.5))
    assert fake.kwargs["language"] == "en" and fake.kwargs["vad_filter"] is False


def test_whisper_cuda_that_breaks_on_first_use_falls_back():
    class Broken(FakeWhisper):
        def transcribe(self, audio, **kwargs):
            raise RuntimeError("cudnn library missing")

    def factory(model, device, compute_type):
        return Broken([]) if device == "cuda" else FakeWhisper(["ok"])

    stt = WhisperStt("x", factory=factory)
    assert stt.device == "cpu" and stt.transcribe(noise(0.5)) == "ok"


def test_real_models_hear_hey_jarvis_and_end_the_turn():
    """espeak saying "Hey Jarvis, what do you know about Deval?" through the real models."""
    import wave

    from jarvis_agent.audio.listener import Listener, UtteranceReady, WakeHeard

    oww = need(MODELS / "openwakeword" / "hey_jarvis_v0.1.onnx").parent
    turn = SmartTurn(need(MODELS / "smart-turn-v3.2-cpu.onnx"))
    with wave.open(str(Path(__file__).parent / "fixtures" / "hey_jarvis_espeak.wav")) as w:
        speech = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    audio = np.concatenate([np.zeros(RATE, np.float32), speech, np.zeros(2 * RATE, np.float32)])
    audio = audio[: audio.size // 512 * 512]

    class Stt:
        heard = 0

        def transcribe(self, a):
            Stt.heard = a.size
            return "what do you know about Deval"

    listener = Listener(WakeEngine.from_dir(oww), SileroVad(), turn, Stt())
    events, t = [], 0.0
    for f in audio.reshape(-1, 512):
        t += 512 / RATE
        events += listener.on_frame(f, t)
    assert [type(e) for e in events] == [WakeHeard, UtteranceReady]
    assert events[1].wake is True
    assert Stt.heard >= 2 * RATE  # the request after the wake word was captured
    assert t - events[1].ended_at > 0  # ended after his speech, not in the middle


@pytest.mark.hardware
def test_whisper_runs_on_the_pc_gpu():
    local = MODELS / "whisper-large-v3-turbo"
    stt = WhisperStt(local if local.is_dir() else "large-v3-turbo")
    assert stt.device == "cuda"
    assert stt.transcribe(np.zeros(RATE, np.float32)) is not None


def test_mic_asks_for_low_latency(monkeypatch):
    import sys
    import types

    from jarvis_agent.audio import mic as mic_mod

    seen = {}
    fake = types.SimpleNamespace(InputStream=lambda **kw: seen.update(kw) or object())
    monkeypatch.setitem(sys.modules, "sounddevice", fake)
    mic_mod._sounddevice_input(16000, 512, lambda *a: None)
    assert seen["latency"] == "low" and seen["samplerate"] == 16000


def test_whisper_drops_text_it_made_up_from_noise():
    class Seg:
        def __init__(self, text, no_speech_prob, avg_logprob):
            self.text, self.no_speech_prob, self.avg_logprob = text, no_speech_prob, avg_logprob

    class Model:
        def transcribe(self, audio, **kwargs):
            return iter([Seg(" Thank you.", 0.92, -1.4), Seg(" what's due", 0.05, -0.2)]), None

    stt = WhisperStt("x", device="cpu", factory=lambda m, d, c: Model())
    assert stt.transcribe(noise(0.5)) == "what's due"
