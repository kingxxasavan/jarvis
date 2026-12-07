"""The microphone: 16 kHz mono float frames of a fixed size, handed to a callback."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np

RATE = 16000
FRAME = 512  # 32 ms: the size Silero VAD wants

StreamFactory = Callable[[int, int, Callable[..., None]], Any]


class FrameSplitter:
    def __init__(self, size: int) -> None:
        self._size = size
        self._buf = np.zeros(0, dtype=np.float32)

    def push(self, block: np.ndarray) -> list[np.ndarray]:
        self._buf = np.concatenate([self._buf, np.asarray(block, dtype=np.float32).reshape(-1)])
        n = self._buf.size // self._size
        frames = [self._buf[i * self._size:(i + 1) * self._size].copy() for i in range(n)]
        self._buf = self._buf[n * self._size:]
        return frames


def _sounddevice_input(samplerate: int, blocksize: int, callback: Callable[..., None]) -> Any:
    import sounddevice as sd  # imported late: needs the PortAudio library

    return sd.InputStream(
        samplerate=samplerate, blocksize=blocksize, channels=1, dtype="float32",
        latency="low", callback=callback,  # the default "high" adds ~0.2 s to barge-in
    )


class Mic:
    def __init__(
        self, on_frame: Callable[[np.ndarray], None], *,
        stream_factory: StreamFactory | None = None, frame: int = FRAME,
    ) -> None:
        self._on_frame = on_frame
        self._factory = stream_factory or _sounddevice_input
        self._frame = frame
        self._split = FrameSplitter(frame)
        self._stream: Any = None

    def start(self) -> None:
        self._stream = self._factory(RATE, self._frame, self._callback)
        self._stream.start()

    def close(self) -> None:
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass

    def _callback(self, indata, frames, time_info, status) -> None:  # audio thread
        block = indata[:, 0] if indata.ndim == 2 else indata
        for f in self._split.push(block):
            self._on_frame(f)
