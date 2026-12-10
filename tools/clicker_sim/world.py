"""A tiny deterministic discrete-event scheduler. Time is in integer microseconds."""

from __future__ import annotations

import heapq
import random
from collections.abc import Callable


class World:
    def __init__(self, seed: int = 1):
        self.now = 0
        self.rng = random.Random(seed)
        self._heap: list[tuple[int, int, Callable[[], None]]] = []
        self._n = 0

    def at(self, t: int, fn: Callable[[], None]) -> None:
        heapq.heappush(self._heap, (max(t, self.now), self._n, fn))
        self._n += 1

    def after(self, delay: int, fn: Callable[[], None]) -> None:
        self.at(self.now + delay, fn)

    def every(self, period: int, fn: Callable[[], None], *, first: int | None = None) -> None:
        def run() -> None:
            fn()
            self.after(period, run)
        self.after(period if first is None else first, run)

    def run_until(self, t: int) -> None:
        while self._heap and self._heap[0][0] <= t:
            when, _, fn = heapq.heappop(self._heap)
            self.now = when
            fn()
        self.now = max(self.now, t)
