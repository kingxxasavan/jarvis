"""Process-wide notice board: outages and warnings, spoken once and shown on /status."""
from __future__ import annotations

import asyncio
import time
from collections import deque
from collections.abc import Callable

from jarvis_shared.protocol import Notice
from jarvis_shared.redact import redact

DEDUPE_WINDOW_S = 600.0


class NoticeBoard:
    def __init__(
        self, clock: Callable[[], float] = time.monotonic, max_items: int = 200
    ) -> None:
        self._clock = clock
        self._items: deque[Notice] = deque(maxlen=max_items)
        self._seen: dict[str, tuple[float, Notice]] = {}
        self._subs: list[asyncio.Queue[Notice]] = []

    def post(self, text: str, level: str = "info", speak: bool = False) -> Notice:
        text = redact(text)
        now = self._clock()
        self._seen = {k: v for k, v in self._seen.items() if now - v[0] < DEDUPE_WINDOW_S}
        earlier = self._seen.get(text)
        if earlier is not None:
            return earlier[1]
        notice = Notice(text=text, level=level, speak=speak)  # type: ignore[arg-type]
        self._seen[text] = (now, notice)
        self._items.append(notice)
        for q in self._subs:
            q.put_nowait(notice)
        return notice

    def recent(self, n: int = 20) -> list[Notice]:
        return list(reversed(self._items))[:n]

    def subscribe(self) -> asyncio.Queue[Notice]:
        q: asyncio.Queue[Notice] = asyncio.Queue()
        self._subs.append(q)
        return q
