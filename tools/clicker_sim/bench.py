"""Wiring of a complete simulated chain: clickers, master, bridge, server.

Used by the tests and usable as a command line check: `python -m clicker_sim.bench`.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

from clicker_bridge.core import Bridge
from clicker_bridge.queue import DurableQueue
from clicker_server import db
from clicker_server.ingest import BridgeSession

from .clicker import SimClicker
from .master import SimMaster
from .world import World

LINK_LATENCY_US = 5_000


class Bench:
    """Clickers --radio--> master --serial--> bridge --link--> server session."""

    def __init__(self, tmp: Path, *, n_clickers: int = 40, seed: int = 1, loss: float = 0.1,
                 with_release: bool = False, bridge_clock_skew_us: int = 123_456_789,
                 server_clock_skew_us: int = -987_654_321):
        self.tmp = tmp
        self.world = World(seed)
        self.master = SimMaster(self.world)
        self.bridge_skew = bridge_clock_skew_us
        self.server_skew = server_clock_skew_us
        self.server_conn = db.connect(tmp / "server.sqlite", durable=False)
        self.session: BridgeSession | None = None
        self.link_up = True
        self.bridge_id = "bridge-test"
        self.bridge_alive = False
        self.bridge: Bridge | None = None
        self.queue_path = tmp / "bridge-queue.sqlite"
        self.truth: dict[tuple[str, int, int], tuple[int, int]] = {}   # identity -> (t_true, btn)
        self.clickers = [
            SimClicker(self.world, self.master, f"AA:00:00:00:{i // 256:02X}:{i % 256:02X}",
                       loss=loss, with_release=with_release)
            for i in range(n_clickers)
        ]
        self.master.serial_out = self._to_bridge
        self.master.start()
        self.start_bridge()
        self.world.every(50_000, self._tick)

    # ---- server side ------------------------------------------------------------------

    def server_now(self) -> int:
        return self.world.now + self.server_skew

    def bridge_now(self) -> int:
        return self.world.now + self.bridge_skew

    def _connect_link(self) -> None:
        self.session = BridgeSession(self.server_conn, self.server_now)
        if self.bridge and self.bridge_alive:
            self.bridge.on_server_connected()

    def set_link(self, up: bool) -> None:
        if up == self.link_up:
            return
        self.link_up = up
        if up:
            self._connect_link()
        elif self.bridge:
            self.bridge.on_server_disconnected()

    def _bridge_to_server(self, msg: dict) -> None:
        if not self.link_up or self.session is None:
            return
        session = self.session

        def deliver() -> None:
            if not self.link_up or session is not self.session:
                return
            for reply in session.handle(msg):
                self.world.after(LINK_LATENCY_US, lambda r=reply: self._server_to_bridge(r))
        self.world.after(LINK_LATENCY_US, deliver)

    def _server_to_bridge(self, msg: dict) -> None:
        if self.link_up and self.bridge_alive and self.bridge:
            self.bridge.on_server_message(msg)

    # ---- bridge side -------------------------------------------------------------------

    def start_bridge(self) -> None:
        """(Re)start the bridge process: new object, same queue file on disk."""
        queue = DurableQueue(self.queue_path, durable=False)
        self.bridge = Bridge(
            queue, self.bridge_id,
            send_master=lambda m: self.master.on_serial_line(__import__("json").dumps(m)),
            send_server=self._bridge_to_server,
            now_us=self.bridge_now,
            name="test bridge",
        )
        self.bridge_alive = True
        self.master.serial_connected = True
        if self.link_up:
            self._connect_link()

    def stop_bridge(self) -> None:
        """Kill the bridge: nobody reads the USB port, pending timers do nothing."""
        self.bridge_alive = False
        self.master.serial_connected = False
        if self.bridge:
            self.bridge.queue.close()
        self.bridge = None

    def _to_bridge(self, text: str) -> None:
        if self.bridge_alive and self.bridge:
            self.bridge.on_master_line(text)

    def _tick(self) -> None:
        if self.bridge_alive and self.bridge:
            self.bridge.tick()

    # ---- driving the test -----------------------------------------------------------------

    def press(self, clicker: SimClicker, btn: int, ev: str = "down") -> None:
        ident = clicker.press(btn, ev)
        if ident:
            self.truth[ident] = (self.world.now, btn)

    def run(self, seconds: float) -> None:
        self.world.run_until(self.world.now + int(seconds * 1_000_000))

    def true_master_time(self, mboot: int, t_true: int) -> int:
        return t_true - self.master.boots[mboot]

    def stored_events(self) -> list:
        return self.server_conn.execute("SELECT * FROM events ORDER BY ts_master_us").fetchall()


def _main() -> int:
    import random
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        bench = Bench(Path(d), n_clickers=40)
        bench.run(3)
        rng = random.Random(7)
        for _ in range(1000):
            bench.press(rng.choice(bench.clickers), rng.randint(1, 6))
            bench.run(rng.random() * 0.01)
        bench.run(30)
        stored = {(r["mac"], r["boot"], r["seq"]) for r in bench.stored_events()}
        missing = set(bench.truth) - stored
        print(f"pressed {len(bench.truth)}, stored {len(stored)}, missing {len(missing)}")
        return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(_main())
