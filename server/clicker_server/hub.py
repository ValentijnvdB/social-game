"""Fan-out of messages to the connected bridges (for example LED commands)."""

from __future__ import annotations

import asyncio


class Hub:
    def __init__(self) -> None:
        self._queues: set[asyncio.Queue] = set()

    def register(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self._queues.add(q)
        return q

    def unregister(self, q: asyncio.Queue) -> None:
        self._queues.discard(q)

    def count(self) -> int:
        return len(self._queues)

    def broadcast(self, msg: dict) -> None:
        for q in self._queues:
            q.put_nowait(msg)
