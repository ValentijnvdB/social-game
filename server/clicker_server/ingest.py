"""Ingest of master lines coming from a bridge.

Every line is committed to the database before the server acknowledges it. Duplicates are
recognised by (mac, boot, seq) and silently ignored, but still acknowledged.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Callable
from typing import Any

from . import sessions

MAC_LEN = 17


def _uid() -> str:
    return str(uuid.uuid4())


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _valid_mac(v: Any) -> bool:
    return isinstance(v, str) and len(v) == MAC_LEN


def led_command(mac: str, *, paired: bool) -> dict:
    """A message for the bridge that makes it send an LED colour to the master."""
    r, g, b = sessions.CLICKER_COLOR_PAIRED if paired else sessions.CLICKER_COLOR_DEFAULT
    return {"t": "to_master", "msg": {"t": "led", "mac": mac, "r": r, "g": g, "b": b}}


class BridgeSession:
    """Server side of one bridge connection. Transport independent: feed it decoded messages
    and send back the messages it returns."""

    def __init__(self, conn: sqlite3.Connection, now_us: Callable[[], int]):
        self.conn = conn
        self.now_us = now_us
        self.bridge_id: str | None = None

    def handle(self, msg: dict) -> list[dict]:
        t = msg.get("t")
        if t == "hello_bridge":
            return self._hello_bridge(msg)
        if self.bridge_id is None:
            return [{"t": "error", "msg": "hello_bridge expected first"}]
        if t == "line":
            return self._line(msg)
        if t == "clock_req":
            return [{"t": "clock_resp", "b0": msg.get("b0"), "s1": self.now_us()}]
        if t == "clock":
            self._clock(msg)
            return []
        if t in ("master_ready", "master_warn"):
            self._diagnostic(t, msg.get("line"))
            return []
        return [{"t": "error", "msg": f"unknown message type {t!r}"}]

    # -- handlers ---------------------------------------------------------------------

    def _hello_bridge(self, msg: dict) -> list[dict]:
        bridge_id = msg.get("bridge_id")
        if not isinstance(bridge_id, str) or not bridge_id:
            return [{"t": "error", "msg": "bridge_id required"}]
        now = self.now_us()
        self.conn.execute(
            "INSERT INTO bridges (id, name, first_seen_us, last_seen_us) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET name = excluded.name, last_seen_us = excluded.last_seen_us",
            (bridge_id, str(msg.get("name", "")), now, now),
        )
        self.bridge_id = bridge_id
        return [{"t": "welcome"}]

    def _line(self, msg: dict) -> list[dict]:
        qseq = msg.get("qseq")
        line = msg.get("line")
        if not _is_int(qseq):
            return [{"t": "error", "msg": "qseq required"}]
        replies: list[dict] = []
        try:
            new_down = self._store_line(line)
            replies += self._after_store(line, new_down)
        except (ValueError, KeyError, TypeError) as exc:
            # A line we cannot use must not block the queue: log it and acknowledge.
            self._diagnostic("bad_line", {"error": str(exc), "line": line})
        return [{"t": "ack", "qseq": qseq}] + replies

    def _after_store(self, line: dict, new_down: bool) -> list[dict]:
        """Work that follows a committed line: pairing by code, and the LED colour of a clicker."""
        mac = line["mac"]
        if new_down and sessions.try_claim(self.conn, mac, self.now_us()):
            return [led_command(mac, paired=True)]
        if line.get("t") == "hello" and sessions.participant_of_clicker(self.conn, mac):
            return [led_command(mac, paired=True)]      # a restarted clicker has lost its colour
        return []

    def _store_line(self, line: Any) -> bool:
        """Store one line. Returns True if it was a new `down` event."""
        if not isinstance(line, dict):
            raise ValueError("line is not an object")
        kind = line.get("t")
        mac = line.get("mac")
        if not _valid_mac(mac):
            raise ValueError("bad mac")
        now = self.now_us()
        new_down = False
        self.conn.execute("BEGIN")
        try:
            self._touch_clicker(mac, line.get("fw"), now)
            if kind == "press":
                new_down = self._store_press(line, mac, now) and line.get("ev", "down") == "down"
            elif kind != "hello":
                raise ValueError(f"unexpected line type {kind!r}")
            self.conn.execute("COMMIT")
        except Exception:
            self.conn.execute("ROLLBACK")
            raise
        return new_down

    def _touch_clicker(self, mac: str, fw: Any, now: int) -> None:
        fw = fw if _is_int(fw) else None
        self.conn.execute(
            "INSERT INTO clickers (id, mac, firmware, first_seen_us, last_seen_us) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(mac) DO UPDATE SET last_seen_us = excluded.last_seen_us, "
            "firmware = COALESCE(excluded.firmware, firmware)",
            (_uid(), mac, fw, now, now),
        )

    def _store_press(self, line: dict, mac: str, now: int) -> bool:
        for key in ("boot", "seq", "btn", "ts", "mboot"):
            if not _is_int(line.get(key)):
                raise ValueError(f"press: {key} must be an integer")
        ev = line.get("ev", "down")  # firmware v2 has no release events
        if ev not in ("down", "up"):
            raise ValueError("press: bad ev")
        if not 1 <= line["btn"] <= 6:
            raise ValueError("press: btn out of range")
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO events (id, mac, boot, seq, ev, btn, bridge_id, mboot, ts_master_us, "
            "stale, fw, received_us) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                _uid(), mac, line["boot"], line["seq"], ev, line["btn"], self.bridge_id, line["mboot"],
                line["ts"], 1 if line.get("stale") else 0, line.get("fw") if _is_int(line.get("fw")) else None, now,
            ),
        )
        return cur.rowcount == 1

    def _clock(self, msg: dict) -> None:
        if not all(_is_int(msg.get(k)) for k in ("mboot", "master_us", "server_us", "rtt_us")):
            self._diagnostic("bad_clock", msg)
            return
        self.conn.execute(
            "INSERT INTO clock_samples (id, bridge_id, mboot, master_us, server_us, rtt_us) VALUES (?, ?, ?, ?, ?, ?)",
            (_uid(), self.bridge_id, msg["mboot"], msg["master_us"], msg["server_us"], msg["rtt_us"]),
        )

    def _diagnostic(self, kind: str, payload: Any) -> None:
        self.conn.execute(
            "INSERT INTO diagnostics (id, bridge_id, kind, payload, created_us) VALUES (?, ?, ?, ?, ?)",
            (_uid(), self.bridge_id, kind, json.dumps(payload, default=str), self.now_us()),
        )


def master_to_server_us(conn: sqlite3.Connection, bridge_id: str, mboot: int, master_us: int) -> int | None:
    """Map a master time to server time using the best clock sample near that time.

    Among the samples closest in time (the 5 nearest), the one with the smallest round trip
    is used. Returns None when there are no samples for this master boot.
    """
    row = conn.execute(
        "SELECT master_us, server_us FROM ("
        "  SELECT * FROM clock_samples WHERE bridge_id = ? AND mboot = ? "
        "  ORDER BY ABS(master_us - ?) LIMIT 5"
        ") ORDER BY rtt_us LIMIT 1",
        (bridge_id, mboot, master_us),
    ).fetchone()
    if row is None:
        return None
    return master_us + (row["server_us"] - row["master_us"])
