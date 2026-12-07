"""Has he finished talking? smart-turn v3 on the audio so far, or plain silence as a fallback."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from jarvis_agent.audio._whisper_features import compute_whisper_log_mel_features

RATE = 16000
SECONDS = 8  # smart-turn looks at the last 8 s


def whisper_features(audio: np.ndarray) -> np.ndarray:
    """The last 8 s, zero-padded at the front, as (1, 80, 800) Whisper log-mel features."""
    n = SECONDS * RATE
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)[-n:]
    if audio.size < n:
        audio = np.pad(audio, (n - audio.size, 0))
    return compute_whisper_log_mel_features(audio, do_normalize=True)[None].astype(np.float32)


class SmartTurn:
    def __init__(
        self, model_path: Path | None = None, *, session: Any = None,
        threshold: float = 0.5, give_up_s: float = 1.2,
    ) -> None:
        if session is None:
            import onnxruntime as ort

            opts = ort.SessionOptions()
            opts.inter_op_num_threads = 1
            opts.intra_op_num_threads = 1
            opts.log_severity_level = 4
            session = ort.InferenceSession(
                str(model_path), sess_options=opts, providers=["CPUExecutionProvider"])
        self._s = session
        self._input = session.get_inputs()[0].name
        self._threshold = threshold
        self._give_up_s = give_up_s

    def probability(self, audio: np.ndarray) -> float:
        out = self._s.run(None, {self._input: whisper_features(audio)})
        p = float(np.asarray(out[0]).reshape(-1)[0])
        if not 0.0 <= p <= 1.0:  # a model that returns a logit
            p = float(1 / (1 + np.exp(-p)))
        return p

    def complete(self, audio: np.ndarray, pause_s: float) -> bool:
        if pause_s >= self._give_up_s:
            return True
        return self.probability(audio) >= self._threshold


class SilenceTurn:
    """Used when the smart-turn model is missing: a long enough pause ends the turn."""

    def __init__(self, pause_s: float = 0.6) -> None:
        self._pause_s = pause_s

    def complete(self, audio: np.ndarray, pause_s: float) -> bool:
        return pause_s >= self._pause_s
