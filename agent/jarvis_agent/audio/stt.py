"""Speech to text: faster-whisper large-v3-turbo on the GPU, small.en on the CPU as a fallback."""
from __future__ import annotations

import glob
import logging
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

log = logging.getLogger(__name__)

Factory = Callable[[str, str, str], Any]
CPU_MODEL = "small.en"
RATE_WARMUP = 16000  # one second of silence
NO_SPEECH_PROB = 0.6  # whisper's own thresholds for "this segment was not speech"
LOW_LOGPROB = -1.0


def _add_cuda_dll_dirs() -> None:
    """On Windows, let ctranslate2 find cuBLAS and cuDNN from the nvidia-* pip packages."""
    if sys.platform != "win32":
        return
    for base in sys.path:
        for d in glob.glob(os.path.join(base, "nvidia", "*", "bin")):
            try:
                os.add_dll_directory(d)
                os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
            except OSError:
                pass


def _faster_whisper(model: str, device: str, compute_type: str) -> Any:
    _add_cuda_dll_dirs()
    from faster_whisper import WhisperModel

    return WhisperModel(model, device=device, compute_type=compute_type)


class WhisperStt:
    def __init__(
        self, model: str | Path = "large-v3-turbo", *, device: str = "auto",
        cpu_model: str = CPU_MODEL, factory: Factory | None = None,
    ) -> None:
        make = factory or _faster_whisper
        if device in ("auto", "cuda"):
            try:
                m = make(str(model), "cuda", "float16")
                self._run(m, np.zeros(RATE_WARMUP, dtype=np.float32))  # cuDNN loads on first use
                self._model, self.device = m, "cuda"
                return
            except Exception as exc:
                log.warning("speech-to-text on the GPU failed (%s); using %s on the CPU",
                            type(exc).__name__, cpu_model)
        self._model, self.device = make(cpu_model, "cpu", "int8"), "cpu"

    @staticmethod
    def _run(model: Any, audio: np.ndarray) -> str:
        segments, _ = model.transcribe(
            audio, language="en", beam_size=1, vad_filter=False,
            condition_on_previous_text=False, without_timestamps=True,
        )
        # Whisper invents "Thank you." from noise; its own no-speech test catches that.
        kept = [s.text for s in segments
                if not (getattr(s, "no_speech_prob", 0.0) > NO_SPEECH_PROB
                        and getattr(s, "avg_logprob", 0.0) < LOW_LOGPROB)]
        return "".join(kept).strip()

    def transcribe(self, audio: np.ndarray) -> str:
        return self._run(self._model, np.asarray(audio, dtype=np.float32).reshape(-1))

