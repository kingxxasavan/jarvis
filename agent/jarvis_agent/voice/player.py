"""Plays mono float audio on the default speaker and can go silent at once (barge-in)."""
from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable
from typing import Any

import numpy as np

BLOCKSIZE = 1024  # 46 ms at 22050 Hz: stop() is heard within one block at worst

StreamFactory = Callable[[int, int, Callable[..., None]], Any]


def _sounddevice_stream(samplerate: int, blocksize: int, callback: Callable[..., None]) -> Any:
    import sounddevice as sd  # imported late: needs the PortAudio library

    return sd.OutputStream(
        samplerate=samplerate, blocksize=blocksize, channels=1,
        dtype="float32", latency="low", callback=callback,
    )


class Player:
    def __init__(
        self, *, stream_factory: StreamFactory | None = None, blocksize: int = BLOCKSIZE,
    ) -> None:
        self._factory = stream_factory or _sounddevice_stream
        self._blocksize = blocksize
        self._lock = threading.Lock()
        self._clips: deque[np.ndarray] = deque()
        self._pos = 0  # read offset into the first clip
        self._done = threading.Event()
        self._done.set()
        self._stream: Any = None
        self._rate: int | None = None

    @property
    def is_playing(self) -> bool:
        with self._lock:
            return bool(self._clips)

    def play(self, samples: np.ndarray, rate: int) -> None:
        """Queue a clip; returns at once. Clips play in order."""
        clip = np.asarray(samples, dtype=np.float32).reshape(-1)
        if clip.size == 0:
            return
        if self._rate is not None and rate != self._rate:
            self.wait_done(30)  # finish the old rate before switching
            self._close_stream()
        with self._lock:
            self._clips.append(clip)
            self._done.clear()
        if self._stream is None:
            self._rate = rate
            self._stream = self._factory(rate, self._blocksize, self._callback)
        if not getattr(self._stream, "active", False):
            self._stream.start()

    def stop(self) -> None:
        """Drop everything queued and cut the sound now."""
        with self._lock:
            self._clips.clear()
            self._pos = 0
            self._done.set()
        stream = self._stream
        if stream is not None and getattr(stream, "active", False):
            try:
                stream.abort()  # throws away what the device has buffered
            except Exception:
                pass

    def wait_done(self, timeout: float | None = None) -> bool:
        """Block until the queue has played out (or stop() was called)."""
        return self._done.wait(timeout)

    def close(self) -> None:
        self.stop()
        self._close_stream()

    def _close_stream(self) -> None:
        stream, self._stream, self._rate = self._stream, None, None
        if stream is not None:
            try:
                stream.close()
            except Exception:
                pass

    def _callback(self, outdata, frames, time_info, status) -> None:  # audio thread
        out = outdata[:, 0] if outdata.ndim == 2 else outdata
        filled = 0
        with self._lock:
            while filled < frames and self._clips:
                clip = self._clips[0]
                take = min(frames - filled, clip.size - self._pos)
                out[filled:filled + take] = clip[self._pos:self._pos + take]
                filled += take
                self._pos += take
                if self._pos >= clip.size:
                    self._clips.popleft()
                    self._pos = 0
            if not self._clips:
                self._done.set()
        out[filled:] = 0
