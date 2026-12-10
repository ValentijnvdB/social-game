"""Shared test helpers."""

from clicker_server import db
from clicker_server.ingest import BridgeSession

SEC = 1_000_000


class Env:
    """A database with one bridge session, a controllable clock and helpers to feed presses."""

    def __init__(self, tmp_path):
        self.conn = db.connect(tmp_path / "s.sqlite", durable=False)
        self.now = 1_000 * SEC
        self.session = BridgeSession(self.conn, lambda: self.now)
        self.session.handle({"t": "hello_bridge", "bridge_id": "b"})
        self._qseq = 0
        self._seq: dict[str, int] = {}
        self._line_id = 0

    def clock(self, offset_s=0):
        """Give the server a clock sample: master time + offset = server time."""
        self.session.handle({"t": "clock", "mboot": 1, "master_us": 1_000 * SEC,
                             "server_us": int((1_000 + offset_s) * SEC), "rtt_us": 1000})

    def hello(self, mac):
        self._line_id += 1
        return self._send({"t": "hello", "mboot": 1, "id": self._line_id, "mac": mac, "boot": 1, "fw": 2})

    def press(self, mac, btn, at_s=None, ev=None):
        """A press at master time `at_s` seconds (default: now)."""
        seq = self._seq.get(mac, 0)
        self._seq[mac] = seq + 1
        self._line_id += 1
        ts = int((self.now / SEC if at_s is None else at_s) * SEC)
        line = {"t": "press", "mboot": 1, "id": self._line_id, "mac": mac, "boot": 1, "seq": seq,
                "btn": btn, "ts": ts, "stale": 0, "fw": 2}
        if ev:
            line["ev"] = ev
        return self._send(line)

    def type_code(self, mac, code, gap_s=0.4):
        replies = []
        for ch in code:
            self.now += int(gap_s * SEC)
            replies += self.press(mac, int(ch))
        return replies

    def _send(self, line):
        self._qseq += 1
        return self.session.handle({"t": "line", "qseq": self._qseq, "line": line})[1:]   # without the ack
