"""Sessions, participants, clicker assignments and pairing codes.

Plain functions over the database; no web code in here. Every function that changes data
commits before it returns. Time is passed in (`now_us`) so tests control it.
"""

from __future__ import annotations

import json
import secrets
import sqlite3
import uuid

BUTTONS = 6
IDENTITY_MAP = list(range(1, BUTTONS + 1))
PAIR_CODE_LENGTH = 4
PAIR_CODE_TTL_US = 30_000_000          # a code is valid for 30 seconds
PAIR_DIGIT_GAP_US = 3_000_000          # max time between two digits of a code
CLICKER_COLOR_DEFAULT = (0, 10, 0)     # LED colour of a clicker nobody has
CLICKER_COLOR_PAIRED = (0, 40, 0)      # a brighter green once it belongs to a participant


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


def _uid() -> str:
    return str(uuid.uuid4())


def _row(conn: sqlite3.Connection, sql: str, *args) -> sqlite3.Row:
    row = conn.execute(sql, args).fetchone()
    if row is None:
        raise NotFound(sql.split("FROM")[1].split()[0])
    return row


# ---- sessions ---------------------------------------------------------------------------

def create_session(conn: sqlite3.Connection, name: str, now_us: int) -> dict:
    name = name.strip()
    if not name:
        raise ValueError("name is empty")
    sid = _uid()
    conn.execute("INSERT INTO sessions (id, name, created_us) VALUES (?, ?, ?)", (sid, name, now_us))
    return get_session(conn, sid)


def list_sessions(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT s.*, "
        "(SELECT COUNT(*) FROM participants p WHERE p.session_id = s.id AND p.status = 'active') AS active, "
        "(SELECT COUNT(*) FROM participants p WHERE p.session_id = s.id AND p.status = 'stopped') AS stopped "
        "FROM sessions s ORDER BY s.created_us DESC")
    return [dict(r) for r in rows]


def get_session(conn: sqlite3.Connection, session_id: str) -> dict:
    s = dict(_row(conn, "SELECT * FROM sessions WHERE id = ?", session_id))
    s["participants"] = [participant_view(conn, r["id"]) for r in conn.execute(
        "SELECT id FROM participants WHERE session_id = ? ORDER BY created_us, name", (session_id,))]
    return s


def update_session(conn: sqlite3.Connection, session_id: str, *, hide_presses: bool | None = None) -> dict:
    _row(conn, "SELECT id FROM sessions WHERE id = ?", session_id)
    if hide_presses is not None:
        conn.execute("UPDATE sessions SET hide_presses = ? WHERE id = ?", (int(hide_presses), session_id))
    return get_session(conn, session_id)


# ---- participants -------------------------------------------------------------------------

def add_participant(conn: sqlite3.Connection, session_id: str, name: str, now_us: int) -> dict:
    _row(conn, "SELECT id FROM sessions WHERE id = ?", session_id)
    name = name.strip()
    if not name:
        raise ValueError("name is empty")
    pid = _uid()
    conn.execute("INSERT INTO participants (id, session_id, name, created_us) VALUES (?, ?, ?, ?)",
                 (pid, session_id, name, now_us))
    return participant_view(conn, pid)


def participant_view(conn: sqlite3.Connection, participant_id: str) -> dict:
    p = dict(_row(conn, "SELECT * FROM participants WHERE id = ?", participant_id))
    a = conn.execute("SELECT clicker_mac, from_us FROM clicker_assignments WHERE participant_id = ? AND to_us IS NULL",
                     (participant_id,)).fetchone()
    p["clicker_mac"] = a["clicker_mac"] if a else None
    code = conn.execute("SELECT code, expires_us FROM pairing_codes WHERE participant_id = ? "
                        "AND claimed_us IS NULL AND cancelled = 0 ORDER BY expires_us DESC LIMIT 1",
                        (participant_id,)).fetchone()
    p["open_code"] = dict(code) if code else None     # the caller decides if it has expired
    return p


def update_participant(conn: sqlite3.Connection, participant_id: str, now_us: int, *,
                       name: str | None = None, status: str | None = None) -> dict:
    p = _row(conn, "SELECT * FROM participants WHERE id = ?", participant_id)
    if name is not None:
        if not name.strip():
            raise ValueError("name is empty")
        conn.execute("UPDATE participants SET name = ? WHERE id = ?", (name.strip(), participant_id))
    if status is not None and status != p["status"]:
        if status not in ("active", "stopped"):
            raise ValueError("bad status")
        conn.execute("UPDATE participants SET status = ? WHERE id = ?", (status, participant_id))
        if status == "stopped":                        # the clicker is free again (design: "Stoppen en instromen")
            release_clicker(conn, participant_id, now_us)
            cancel_pairing(conn, participant_id)
    return participant_view(conn, participant_id)


# ---- clickers -------------------------------------------------------------------------------

def list_clickers(conn: sqlite3.Connection) -> list[dict]:
    """Every clicker the server has seen, with its current participant."""
    rows = conn.execute(
        "SELECT c.mac, c.firmware, c.number, c.defective, c.last_seen_us, c.button_map, p.id AS participant_id, "
        "p.name AS participant_name, p.session_id AS session_id "
        "FROM clickers c "
        "LEFT JOIN clicker_assignments a ON a.clicker_mac = c.mac AND a.to_us IS NULL "
        "LEFT JOIN participants p ON p.id = a.participant_id "
        "ORDER BY c.last_seen_us DESC")
    result = []
    for r in rows:
        d = dict(r)
        d["button_map"] = json.loads(d["button_map"]) if d["button_map"] else None
        result.append(d)
    return result


def assign_clicker(conn: sqlite3.Connection, participant_id: str, mac: str, now_us: int) -> dict:
    """Give a clicker to a participant. Replaces the participant's earlier clicker.
    A clicker that belongs to another participant is a conflict: release it there first."""
    p = _row(conn, "SELECT * FROM participants WHERE id = ?", participant_id)
    if p["status"] != "active":
        raise Conflict("participant has stopped")
    c = _row(conn, "SELECT * FROM clickers WHERE mac = ?", mac)
    if c["defective"]:
        raise Conflict("clicker is marked defective")
    conn.execute("BEGIN")
    try:
        holder = conn.execute("SELECT participant_id FROM clicker_assignments WHERE clicker_mac = ? AND to_us IS NULL",
                              (mac,)).fetchone()
        if holder and holder["participant_id"] != participant_id:
            raise Conflict("clicker already belongs to another participant")
        if not holder:
            conn.execute("UPDATE clicker_assignments SET to_us = ? WHERE participant_id = ? AND to_us IS NULL",
                         (now_us, participant_id))
            conn.execute("INSERT INTO clicker_assignments (id, participant_id, clicker_mac, from_us) VALUES (?, ?, ?, ?)",
                         (_uid(), participant_id, mac, now_us))
        conn.execute("UPDATE pairing_codes SET cancelled = 1 WHERE participant_id = ? AND claimed_us IS NULL",
                     (participant_id,))
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return participant_view(conn, participant_id)


def release_clicker(conn: sqlite3.Connection, participant_id: str, now_us: int) -> dict:
    _row(conn, "SELECT id FROM participants WHERE id = ?", participant_id)
    conn.execute("UPDATE clicker_assignments SET to_us = ? WHERE participant_id = ? AND to_us IS NULL",
                 (now_us, participant_id))
    return participant_view(conn, participant_id)


def set_number(conn: sqlite3.Connection, mac: str, number: int | None) -> None:
    """The number on the clicker's sticker. Two clickers cannot share a number."""
    _row(conn, "SELECT id FROM clickers WHERE mac = ?", mac)
    if number is not None:
        if number < 1:
            raise ValueError("number must be positive")
        other = conn.execute("SELECT mac FROM clickers WHERE number = ? AND mac != ?", (number, mac)).fetchone()
        if other:
            raise Conflict(f"number {number} is already used by another clicker")
    conn.execute("UPDATE clickers SET number = ? WHERE mac = ?", (number, mac))


def get_button_map(conn: sqlite3.Connection, mac: str) -> list[int]:
    """The 6 logical buttons for the 6 physical buttons of a clicker (identity if none is set)."""
    row = conn.execute("SELECT button_map FROM clickers WHERE mac = ?", (mac,)).fetchone()
    return json.loads(row["button_map"]) if row and row["button_map"] else list(IDENTITY_MAP)


def set_button_map(conn: sqlite3.Connection, mac: str, mapping: list[int] | None) -> None:
    """Set how the physical buttons of one clicker count, for a clicker that is wired differently.
    `mapping[i]` is the logical button for physical button i + 1. None (or the identity) clears it."""
    _row(conn, "SELECT id FROM clickers WHERE mac = ?", mac)
    if mapping is not None:
        if len(mapping) != BUTTONS or not all(isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= BUTTONS for v in mapping):
            raise ValueError(f"the map needs {BUTTONS} numbers between 1 and {BUTTONS}")
        if mapping == IDENTITY_MAP:
            mapping = None
    conn.execute("UPDATE clickers SET button_map = ? WHERE mac = ?", (json.dumps(mapping) if mapping else None, mac))


def logical_button(mapping: list[int], raw_btn: int) -> int:
    return mapping[raw_btn - 1]


def recent_events(conn: sqlite3.Connection, limit: int = 20) -> list[dict]:
    """The latest button events with the participant who has the clicker now. For the admin page."""
    rows = conn.execute(
        "SELECT e.mac, e.btn AS raw_btn, e.boot, e.seq, e.mboot, e.ts_master_us AS ts_us, e.ev, e.received_us, c.number, c.button_map, p.name AS participant_name "
        "FROM events e JOIN clickers c ON c.mac = e.mac "
        "LEFT JOIN clicker_assignments a ON a.clicker_mac = e.mac AND a.to_us IS NULL "
        "LEFT JOIN participants p ON p.id = a.participant_id "
        "ORDER BY e.received_us DESC, e.ts_master_us DESC LIMIT ?", (limit,))
    result = []
    for r in rows:
        d = dict(r)
        mapping = json.loads(d.pop("button_map")) if r["button_map"] else IDENTITY_MAP
        d["btn"] = logical_button(mapping, d["raw_btn"])       # what the game sees
        result.append(d)
    return result


def set_defective(conn: sqlite3.Connection, mac: str, defective: bool) -> None:
    _row(conn, "SELECT id FROM clickers WHERE mac = ?", mac)
    conn.execute("UPDATE clickers SET defective = ? WHERE mac = ?", (1 if defective else 0, mac))


def participant_of_clicker(conn: sqlite3.Connection, mac: str) -> sqlite3.Row | None:
    """The active participant a clicker belongs to, or None (decision B5: then its presses do not count)."""
    return conn.execute(
        "SELECT p.* FROM clicker_assignments a JOIN participants p ON p.id = a.participant_id "
        "WHERE a.clicker_mac = ? AND a.to_us IS NULL AND p.status = 'active'", (mac,)).fetchone()


# ---- pairing by code (decision B4) ---------------------------------------------------------------

def start_pairing(conn: sqlite3.Connection, participant_id: str, now_us: int) -> dict:
    """Open a code for a participant. Replaces an earlier open code of the same participant."""
    p = _row(conn, "SELECT * FROM participants WHERE id = ?", participant_id)
    if p["status"] != "active":
        raise Conflict("participant has stopped")
    conn.execute("BEGIN")
    try:
        conn.execute("UPDATE pairing_codes SET cancelled = 1 WHERE participant_id = ? AND claimed_us IS NULL",
                     (participant_id,))
        taken = {r["code"] for r in conn.execute(
            "SELECT code FROM pairing_codes WHERE claimed_us IS NULL AND cancelled = 0 AND expires_us >= ?", (now_us,))}
        for _ in range(100):
            code = "".join(str(1 + secrets.randbelow(6)) for _ in range(PAIR_CODE_LENGTH))   # digits 1 to 6 only
            if code not in taken:
                break
        else:
            raise Conflict("no free pairing code")        # 1296 codes: only with hundreds of open codes
        expires = now_us + PAIR_CODE_TTL_US
        conn.execute("INSERT INTO pairing_codes (id, code, participant_id, expires_us) VALUES (?, ?, ?, ?)",
                     (_uid(), code, participant_id, expires))
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return {"code": code, "expires_us": expires}


def cancel_pairing(conn: sqlite3.Connection, participant_id: str) -> None:
    conn.execute("UPDATE pairing_codes SET cancelled = 1 WHERE participant_id = ? AND claimed_us IS NULL", (participant_id,))


def try_claim(conn: sqlite3.Connection, mac: str, now_us: int) -> str | None:
    """Called after a new `down` event of a clicker. If this clicker belongs to nobody and its
    last digits form an open code, the clicker is given to that participant.
    Returns the participant id, or None."""
    if participant_of_clicker(conn, mac) is not None:
        return None
    if conn.execute("SELECT 1 FROM clicker_assignments WHERE clicker_mac = ? AND to_us IS NULL", (mac,)).fetchone():
        return None                                   # belongs to a participant who has stopped: release it first
    rows = conn.execute(
        "SELECT btn, mboot, ts_master_us FROM events WHERE mac = ? AND ev = 'down' "
        "ORDER BY received_us DESC LIMIT 8", (mac,)).fetchall()
    if len(rows) < PAIR_CODE_LENGTH:
        return None
    latest_mboot = rows[0]["mboot"]
    same = sorted((r for r in rows if r["mboot"] == latest_mboot), key=lambda r: r["ts_master_us"])
    last = same[-PAIR_CODE_LENGTH:]
    if len(last) < PAIR_CODE_LENGTH:
        return None
    if any(b["ts_master_us"] - a["ts_master_us"] > PAIR_DIGIT_GAP_US for a, b in zip(last, last[1:])):
        return None
    mapping = get_button_map(conn, mac)
    code = "".join(str(logical_button(mapping, r["btn"])) for r in last)
    row = conn.execute(
        "SELECT * FROM pairing_codes WHERE code = ? AND claimed_us IS NULL AND cancelled = 0 AND expires_us >= ?",
        (code, now_us)).fetchone()
    if row is None:
        return None
    try:
        assign_clicker(conn, row["participant_id"], mac, now_us)
    except (Conflict, NotFound):
        return None
    conn.execute("UPDATE pairing_codes SET claimed_us = ? WHERE id = ?", (now_us, row["id"]))
    return row["participant_id"]
