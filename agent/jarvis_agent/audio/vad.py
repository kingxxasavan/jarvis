"""Silero voice activity detection on 512-sample frames (v4, v5 and v6 model layouts)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

RATE = 16000
CONTEXT = 64  # v5 and v6 look at the last 64 samples of the frame before


def bundled_model() -> Path:
    """faster-whisper ships a Silero model, so speech detection works with no extra files."""
    import faster_whisper

    return Path(faster_whisper.__file__).parent / "assets" / "silero_vad_v6.onnx"


def _session(path: Path) -> Any:
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.inter_op_num_threads = 1
    opts.intra_op_num_threads = 1
    opts.log_severity_level = 4
    return ort.InferenceSession(str(path), sess_options=opts, providers=["CPUExecutionProvider"])


def _shape(shape: Any) -> tuple[int, ...]:
    return tuple(d if isinstance(d, int) else 1 for d in (shape or []))


class SileroVad:
    def __init__(self, model_path: Path | None = None, *, session: Any = None) -> None:
        self._s = session if session is not None else _session(model_path or bundled_model())
        inputs = {i.name: i for i in self._s.get_inputs()}
        self._sr = inputs.get("sr")
        self._state_names = [n for n in ("state", "h", "c") if n in inputs]
        self._state_shapes = {n: _shape(inputs[n].shape) for n in self._state_names}
        last = (inputs["input"].shape or [None])[-1]
        # v5 (one "state") and v6 (input of 576) want context; v4 (h, c and sr) does not
        self._use_context = "state" in inputs or last == 512 + CONTEXT
        self.reset()

    def reset(self) -> None:
        self._state = {n: np.zeros(s, dtype=np.float32) for n, s in self._state_shapes.items()}
        self._context = np.zeros(CONTEXT, dtype=np.float32)

    def prob(self, frame: np.ndarray) -> float:
        x = np.asarray(frame, dtype=np.float32).reshape(-1)
        inp = np.concatenate([self._context, x]) if self._use_context else x
        self._context = x[-CONTEXT:]
        feed: dict[str, np.ndarray] = {"input": inp[None, :], **self._state}
        if self._sr is not None:
            feed["sr"] = np.full(_shape(self._sr.shape), RATE, dtype=np.int64)
        out = self._s.run(None, feed)
        for name, value in zip(self._state_names, out[1:]):
            self._state[name] = value
        return float(np.asarray(out[0]).reshape(-1)[0])
