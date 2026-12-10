"""Reading stored button events as the game sees them."""

from __future__ import annotations

import sqlite3

from . import sessions
from .numbers import Event


def load_events(conn: sqlite3.Connection, mac: str, mboot: int, ts_from: int | None = None,
                ts_to: int | None = None) -> list[Event]:
    """The events of one clicker within one master boot, with the clicker's button map applied.

    The database keeps the raw button; this is the one place where it becomes the logical
    button. Use it (not the `events` table directly) for pairing, numbers and game scores.
    Times are master times (µs) and only comparable within one `mboot`.
    """
    mapping = sessions.get_button_map(conn, mac)
    sql = "SELECT ev, btn, ts_master_us FROM events WHERE mac = ? AND mboot = ?"
    args: list = [mac, mboot]
    if ts_from is not None:
        sql += " AND ts_master_us >= ?"
        args.append(ts_from)
    if ts_to is not None:
        sql += " AND ts_master_us <= ?"
        args.append(ts_to)
    rows = conn.execute(sql + " ORDER BY ts_master_us", args)
    return [Event(r["ev"], sessions.logical_button(mapping, r["btn"]), r["ts_master_us"]) for r in rows]
