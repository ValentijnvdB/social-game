"""Bridge core: connects one master (USB serial) to the server, without lost lines.

The core knows nothing about serial ports or sockets. It is given two send functions and
is fed incoming lines/messages, which makes it testable with the simulator.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

from .clock import ClockSync
from .queue import DurableQueue

RESEND_AFTER_US = 5_000_000        # resend unacknowledged lines to the server after this long
CLOCK_ROUND_US = 10_000_000        # start a new clock measurement round this often
MASTER_QUERY_US = 500_000          # time queries to the master, during a round
MASTER_QUERIES_PER_ROUND = 8
CLOCK_REQS_PER_ROUND = 8


log = logging.getLogger("clicker_bridge")

SLOW_LINE_US = 200_000             # warn when a press needs longer than this to reach the bridge


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


class Bridge:
    def __init__(
        self,
        queue: DurableQueue,
        bridge_id: str,
        send_master: Callable[[dict], None],
        send_server: Callable[[dict], None],
        now_us: Callable[[], int],
        name: str = "",
    ):
        self.queue = queue
        self.bridge_id = bridge_id
        self.name = name
        self._send_master = send_master
        self._send_server = send_server
        self._now = now_us
        self.clock = ClockSync()

        self.connected = False
        self._sent_upto = 0               # highest qseq sent on this connection
        self._last_send_us = 0
        self._round_start_us = -CLOCK_ROUND_US
        self._master_queries_left = 0
        self._next_master_query_us = 0
        self._clock_reqs_left = 0

    # ---- master side -----------------------------------------------------------------

    def on_master_line(self, raw: str) -> None:
        """One text line from the master. Ignores anything that is not a JSON object."""
        try:
            msg = json.loads(raw)
        except ValueError:
            return                         # empty or partial line, see firmware README
        if not isinstance(msg, dict):
            return
        kind = msg.get("t")
        if kind in ("press", "hello"):
            mboot, line_id = msg.get("mboot"), msg.get("id")
            if not (_is_int(mboot) and _is_int(line_id)):
                return
            is_new = self.queue.put(mboot, line_id, msg)              # on disk first ...
            if is_new and kind == "press":
                self._check_delay(msg)
            self._send_master({"t": "ack", "mboot": mboot, "id": line_id})  # ... then acknowledge, also copies
            self.flush()
        elif kind == "time":
            if _is_int(msg.get("q")) and _is_int(msg.get("mboot")) and _is_int(msg.get("ts")):
                self.clock.on_master_reply(msg["q"], msg["mboot"], msg["ts"], self._now())
                self._maybe_send_clock()
        elif kind == "ready":
            self._send_server_if_connected({"t": "master_ready", "line": msg})
        elif kind == "warn":
            self._send_server_if_connected({"t": "master_warn", "line": msg})

    def _check_delay(self, msg: dict) -> None:
        """Warn when a press took long to get here. Separates trouble on the radio/USB side
        (slow here) from trouble on the network side (slow only at the server)."""
        ts, mboot = msg.get("ts"), msg.get("mboot")
        if not (_is_int(ts) and _is_int(mboot)):
            return
        pressed = self.clock.master_to_bridge(mboot, ts)
        if pressed is None:
            return
        delay = self._now() - pressed
        if delay > SLOW_LINE_US:
            log.warning("press %s seq %s reached the bridge %.0f ms after it was made (stale=%s)",
                        msg.get("mac"), msg.get("seq"), delay / 1000, msg.get("stale"))

    # ---- server side -----------------------------------------------------------------

    def on_server_connected(self) -> None:
        self.connected = True
        self._sent_upto = 0               # send everything that is not acknowledged yet
        self.clock.reset_server()
        self._send_server({"t": "hello_bridge", "bridge_id": self.bridge_id, "name": self.name})
        self.flush()
        self._round_start_us = -CLOCK_ROUND_US   # measure the server clock soon

    def on_server_disconnected(self) -> None:
        self.connected = False

    def on_server_message(self, msg: dict) -> None:
        kind = msg.get("t")
        if kind == "ack" and _is_int(msg.get("qseq")):
            self.queue.mark_done(msg["qseq"])
        elif kind == "to_master":
            cmd = msg.get("msg")
            if isinstance(cmd, dict) and cmd.get("t") == "led":      # only LED commands may pass
                self._send_master(cmd)
        elif kind == "clock_resp" and _is_int(msg.get("b0")) and _is_int(msg.get("s1")):
            self.clock.on_server_reply(msg["b0"], msg["s1"], self._now())
            self._maybe_send_clock()

    def flush(self) -> None:
        """Send lines that were not sent yet on this connection."""
        if not self.connected:
            return
        while True:
            batch = self.queue.pending(self._sent_upto)
            if not batch:
                return
            for qseq, line in batch:
                self._send_server({"t": "line", "qseq": qseq, "line": line})
                self._sent_upto = qseq
            self._last_send_us = self._now()

    # ---- periodic work ----------------------------------------------------------------

    def tick(self) -> None:
        """Call regularly (for example every 50 ms)."""
        now = self._now()
        if self.connected and self.queue.pending_count() and now - self._last_send_us >= RESEND_AFTER_US:
            self._sent_upto = 0           # something was lost or the server is slow: send again
            self.flush()
        if now - self._round_start_us >= CLOCK_ROUND_US:
            self._round_start_us = now
            self.clock.restart_round()
            self._master_queries_left = MASTER_QUERIES_PER_ROUND
            self._clock_reqs_left = CLOCK_REQS_PER_ROUND if self.connected else 0
            self._next_master_query_us = now
        if self._master_queries_left and now >= self._next_master_query_us:
            self._master_queries_left -= 1
            self._next_master_query_us = now + MASTER_QUERY_US
            self._send_master({"t": "time", "q": self.clock.new_master_query(now)})
            if self._clock_reqs_left and self.connected:
                self._clock_reqs_left -= 1
                self._send_server({"t": "clock_req", "b0": now})

    def _maybe_send_clock(self) -> None:
        sample = self.clock.sample()
        if sample and self.connected:
            self._send_server(sample)

    def _send_server_if_connected(self, msg: dict) -> None:
        if self.connected:
            self._send_server(msg)
