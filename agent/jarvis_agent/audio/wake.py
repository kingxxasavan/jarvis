"""Wake word: openWakeWord's "hey jarvis", plus a custom "jarvis" model when one is present."""
from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

import numpy as np

HEY_JARVIS = "hey_jarvis_v0.1.onnx"


class WakeEngine:
    def __init__(self, *, model: Any) -> None:
        self._model = model

    @classmethod
    def from_dir(cls, oww_dir: Path, extra: Iterable[Path] = ()) -> WakeEngine:
        from openwakeword.model import Model

        oww_dir = Path(oww_dir)
        paths = [oww_dir / HEY_JARVIS, *[Path(p) for p in extra if Path(p).exists()]]
        model = Model(
            wakeword_models=[str(p) for p in paths],
            inference_framework="onnx",
            melspec_model_path=str(oww_dir / "melspectrogram.onnx"),
            embedding_model_path=str(oww_dir / "embedding_model.onnx"),
        )
        return cls(model=model)

    def score(self, frame: np.ndarray) -> float:
        pcm = np.clip(np.asarray(frame, dtype=np.float32) * 32768, -32768, 32767).astype(np.int16)
        scores = self._model.predict(pcm)
        return float(max(scores.values(), default=0.0))

    def reset(self) -> None:
        self._model.reset()
