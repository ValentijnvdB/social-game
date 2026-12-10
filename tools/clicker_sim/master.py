"""Simulation of the master firmware as seen by the bridge and the clickers.

It follows the behaviour described in the firmware README (version 2, ACK_AFTER_BRIDGE=1):
 - a time beacon every second, and a `time` line on serial at each beacon;
 - presses and hellos wait in a queue of 512 lines and are printed again every second
   until the bridge sends `ack`;
 - a press is acknowledged to the clicker only after the bridge acknowledged the line;
 - a restart (`restart()`) loses the queue and gives a new master boot id (`mboot`) and a
   clock that starts at 0.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field

from .world import World

QUEUE_LINES = 512
RESEND_US = 1_000_000
SERIAL_LATENCY_US = 1_000


@dataclass
class _Line:
    id: int
    kind: str                      # "press" or "hello"
    mac: str
    data: dict                     # fields of the press or hello
    acked: bool = False


@dataclass
class _Known:
    boot: int = -1
    last_seq: int = -1


class SimMaster:
    def __init__(self, world: World, ack_after_bridge: bool = True):
        self.world = world
        self.ack_after_bridge = ack_after_bridge
        self.serial_out: Callable[[str], None] = lambda s: None   # set by the test: to the bridge
        self.serial_connected = True        # False = nobody reads the USB port, lines are lost
        self.clickers: list = []            # SimClicker objects in radio range
        self.mboot = 0
        self.t0 = 0                         # world time when this boot started
        self.boots: dict[int, int] = {}     # mboot -> t0, so tests can convert true time to master time
        self._gen = 0
        self._queue: list[_Line] = []
        self._next_id = 1
        self._known: dict[str, _Known] = {}
        self.restarts = 0

    # ---- lifecycle ----------------------------------------------------------------

    def start(self) -> None:
        self._boot()

    def restart(self) -> None:
        self.restarts += 1
        self._boot()

    def _boot(self) -> None:
        self._gen += 1
        gen = self._gen
        self.mboot = self.world.rng.getrandbits(32)
        self.t0 = self.world.now
        self.boots[self.mboot] = self.t0
        self._queue = []
        self._next_id = 1
        self._known = {}
        self._emit({"t": "ready", "mboot": self.mboot, "fw": 2, "ack_after_bridge": int(self.ack_after_bridge)})
        self.world.every(1_000_000, lambda: self._beacon(gen), first=1_000_000)
        self.world.every(RESEND_US, lambda: self._resend(gen), first=RESEND_US)

    def master_us(self) -> int:
        return self.world.now - self.t0

    # ---- serial side --------------------------------------------------------------

    def _emit(self, msg: dict) -> None:
        if not self.serial_connected:
            return
        text = json.dumps(msg, separators=(",", ":"))
        self.world.after(SERIAL_LATENCY_US, lambda: self.serial_out(text))

    def on_serial_line(self, text: str) -> None:
        """A command line from the bridge."""
        self.world.after(SERIAL_LATENCY_US, lambda: self._serial_in(text))

    def _serial_in(self, text: str) -> None:
        msg = json.loads(text)
        kind = msg.get("t")
        if kind == "ack":
            if msg.get("mboot") != self.mboot:
                return                       # ack for a line from before a restart
            for line in self._queue:
                if line.id == msg.get("id") and not line.acked:
                    line.acked = True
                    if self.ack_after_bridge and line.kind == "press":
                        self._send_ack(line.mac, line.data["boot"], line.data["seq"])
                    break
            while self._queue and self._queue[0].acked:
                self._queue.pop(0)
        elif kind == "time":
            self._emit({"t": "time", "mboot": self.mboot, "ts": self.master_us(), "q": msg.get("q")})
        # "led" is accepted and ignored

    def _beacon(self, gen: int) -> None:
        if gen != self._gen:
            return                           # belongs to a boot that no longer exists
        self._emit({"t": "time", "mboot": self.mboot, "ts": self.master_us()})
        for c in self.clickers:
            c.on_beacon(self.mboot, self.t0)

    def _resend(self, gen: int) -> None:
        if gen != self._gen:
            return
        for line in self._queue:
            if not line.acked:
                self._print(line)

    def _print(self, line: _Line) -> None:
        msg = {"t": line.kind, "mboot": self.mboot, "id": line.id, "mac": line.mac, **line.data}
        self._emit(msg)

    # ---- radio side ----------------------------------------------------------------

    def on_press(self, mac: str, p: dict) -> None:
        """A press packet arrives. `p` has boot, seq, btn, ev, stale, fw, mboot, ts."""
        if p["mboot"] != self.mboot:
            return                           # time base of an old boot: the clicker resends later
        for line in self._queue:
            if not line.acked and line.kind == "press" and line.mac == mac \
                    and line.data["boot"] == p["boot"] and line.data["seq"] == p["seq"]:
                if not self.ack_after_bridge:
                    self._send_ack(mac, p["boot"], p["seq"])
                return                       # a copy of a line still waiting for the bridge
        k = self._known.setdefault(mac, _Known())
        if k.boot != p["boot"]:
            k.boot, k.last_seq = p["boot"], -1
        if p["seq"] <= k.last_seq:
            self._send_ack(mac, p["boot"], p["seq"])   # the bridge already has it
            return
        if len(self._queue) >= QUEUE_LINES:
            return                           # full: not acknowledged, the clicker keeps it
        line = _Line(self._next_id, "press", mac, {
            "boot": p["boot"], "seq": p["seq"], "btn": p["btn"], "ts": p["ts"],
            "stale": p["stale"], "fw": p["fw"], **({"ev": p["ev"]} if "ev" in p else {}),
        })
        self._next_id += 1
        self._queue.append(line)
        k.last_seq = p["seq"]
        self._print(line)
        if not self.ack_after_bridge:
            self._send_ack(mac, p["boot"], p["seq"])

    def on_hello(self, mac: str, boot: int, fw: int) -> None:
        if len(self._queue) >= QUEUE_LINES:
            return
        line = _Line(self._next_id, "hello", mac, {"boot": boot, "fw": fw})
        self._next_id += 1
        self._queue.append(line)
        self._print(line)

    def _send_ack(self, mac: str, boot: int, seq: int) -> None:
        for c in self.clickers:
            if c.mac == mac:
                c.receive_ack(boot, seq)
