"""Simulation of the clicker firmware: queue, resend with backoff, conversion to master time."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from .master import SimMaster
from .world import World

RETRY_MIN_US = 30_000
RETRY_MAX_US = 1_000_000
QUEUE_SIZE = 64
RADIO_LATENCY_US = (1_000, 3_000)


@dataclass
class _Pending:
    btn: int
    ev: str
    seq: int
    t_true: int            # world time of the press


class SimClicker:
    def __init__(self, world: World, master: SimMaster, mac: str, *, loss: float = 0.1,
                 jitter_us: int = 10, with_release: bool = False, fw: int = 2):
        self.world = world
        self.master = master
        self.mac = mac
        self.loss = loss                        # chance that one radio packet is lost
        self.jitter_us = jitter_us              # error of the clock estimate, +- this many us
        self.with_release = with_release        # firmware that also reports releases (ev field)
        self.fw = fw
        self.boot = world.rng.getrandbits(32)
        self._seq = 0
        self._queue: deque[_Pending] = deque()
        self._known_mboot: int | None = None
        self._known_t0 = 0
        self._err = 0
        self._head_token = 0                    # invalidates old retry timers
        self._backoff = RETRY_MIN_US
        self.lost_presses = 0
        self.acked = 0
        master.clickers.append(self)

    # ---- user side -----------------------------------------------------------------

    def press(self, btn: int, ev: str = "down") -> tuple[str, int, int] | None:
        """Register a button event now. Returns its identity (mac, boot, seq), or None if lost."""
        if len(self._queue) >= QUEUE_SIZE:
            self.lost_presses += 1
            return None
        seq = self._seq
        self._seq += 1
        self._queue.append(_Pending(btn, ev, seq, self.world.now))
        if len(self._queue) == 1:
            self._start_head()
        return (self.mac, self.boot, seq)

    # ---- radio -----------------------------------------------------------------------

    def _radio(self, fn) -> None:
        """Deliver fn() after a radio delay, unless the packet is lost."""
        if self.world.rng.random() < self.loss:
            return
        self.world.after(self.world.rng.randint(*RADIO_LATENCY_US), fn)

    def on_beacon(self, mboot: int, t0: int) -> None:
        def got() -> None:
            first = self._known_mboot is None
            self._known_mboot, self._known_t0 = mboot, t0
            self._err = self.world.rng.randint(-self.jitter_us, self.jitter_us)
            if first:
                self._radio(lambda: self.master.on_hello(self.mac, self.boot, self.fw))
        self._radio(got)

    def receive_ack(self, boot: int, seq: int) -> None:
        def got() -> None:
            if boot == self.boot and self._queue and self._queue[0].seq == seq:
                self._queue.popleft()
                self.acked += 1
                self._start_head()
        self._radio(got)

    # ---- sending -----------------------------------------------------------------------

    def _start_head(self) -> None:
        self._head_token += 1
        self._backoff = RETRY_MIN_US
        if self._queue:
            self._send_head(self._head_token)

    def _send_head(self, token: int) -> None:
        if token != self._head_token or not self._queue:
            return
        head = self._queue[0]
        if self._known_mboot is not None:
            p = {
                "boot": self.boot, "seq": head.seq, "btn": head.btn, "stale": 0, "fw": self.fw,
                "mboot": self._known_mboot,
                "ts": head.t_true - self._known_t0 + self._err,   # time converted at every send
            }
            if self.with_release:
                p["ev"] = head.ev
            self._radio(lambda: self.master.on_press(self.mac, p))
        delay = self._backoff + self.world.rng.randint(0, RETRY_MIN_US)
        self._backoff = min(self._backoff * 2, RETRY_MAX_US)
        self.world.after(delay, lambda: self._send_head(token))
