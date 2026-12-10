"""Fan-out of messages to the connected bridges (for example LED commands)."""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from collections.abc import Callable

log = logging.getLogger("clicker_server")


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


class Watchers:
    """Screens and leader pages that follow a session live.

    Every watcher has a mailbox that holds only the newest state, so a slow phone never makes
    the server build up a backlog. `notify()` asks for a refresh; refreshes are at most
    `min_interval` apart, and there is at least one per `tick` second (for countdowns).
    """

    def __init__(self) -> None:
        self._clients: dict[str, set[asyncio.Queue]] = defaultdict(set)
        self._wake: asyncio.Event | None = None

    def attach_loop(self) -> None:
        self._wake = asyncio.Event()

    def register(self, session_id: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=1)
        self._clients[session_id].add(q)
        return q

    def unregister(self, session_id: str, q: asyncio.Queue) -> None:
        self._clients[session_id].discard(q)

    def notify(self) -> None:
        if self._wake is not None:
            self._wake.set()

    def count(self) -> int:
        return sum(len(v) for v in self._clients.values())

    @staticmethod
    def _put_latest(q: asyncio.Queue, item: dict) -> None:
        if q.full():
            q.get_nowait()
        q.put_nowait(item)

    async def pump(self, build_state: Callable[[str], dict], *, min_interval: float = 0.1, tick: float = 1.0) -> None:
        assert self._wake is not None
        while True:
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=tick)
            except asyncio.TimeoutError:
                pass
            self._wake.clear()
            for session_id, queues in list(self._clients.items()):
                if not queues:
                    continue
                try:
                    state = build_state(session_id)
                except Exception:
                    log.exception("building the state of session %s failed", session_id)
                    continue
                for q in list(queues):
                    self._put_latest(q, state)
            await asyncio.sleep(min_interval)
