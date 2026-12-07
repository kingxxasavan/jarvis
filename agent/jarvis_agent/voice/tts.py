"""The Hail mary Jarvis voice (Piper), on CUDA when it works, else on the CPU."""
from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

log = logging.getLogger(__name__)

Loader = Callable[[Path, bool], Any]


def _piper_loader(model_path: Path, use_cuda: bool) -> Any:
    from piper_tts import PiperVoice as _Piper  # heavy import, only when the voice loads

    return _Piper.load(str(model_path), use_cuda=use_cuda)


def _cuda_available() -> bool:
    try:
        import onnxruntime

        return "CUDAExecutionProvider" in onnxruntime.get_available_providers()
    except Exception:
        return False


class PiperVoice:
    def __init__(
        self, model_path: Path, *, use_cuda: bool | None = None, loader: Loader | None = None,
    ) -> None:
        load = loader or _piper_loader
        want_cuda = _cuda_available() if use_cuda is None else use_cuda
        self.device = "cpu"
        if want_cuda:
            try:
                self._voice = load(Path(model_path), True)
                self.device = "cuda"
                return
            except Exception as exc:
                log.warning("voice on CUDA failed (%s); using the CPU", type(exc).__name__)
        self._voice = load(Path(model_path), False)

    @property
    def sample_rate(self) -> int:
        return int(self._voice.config.sample_rate)

    def synth(self, text: str) -> tuple[np.ndarray, int]:
        rate = self.sample_rate
        if not text.strip():
            return np.zeros(0, dtype=np.float32), rate
        parts = [np.asarray(c.audio_float_array, dtype=np.float32) for c in self._voice.synthesize(text)]
        audio = np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)
        return audio, rate
