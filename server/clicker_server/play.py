"""Playing a game in a session: runs, actions, commands and the state that screens show.

Everything is stored in the database and everything the screens show is recomputed from the
button events (decision B11). A late event that falls inside an action therefore changes the
result on the next refresh without any special handling.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Callable
from typing import Any

from . import quizzes, sessions
from .events import load_events
from .games import Game, GameRegistry, public_page
from .ingest import master_to_server_us
from .numbers import GAP_US, LONG_US, assemble

QUIZ_GAME = "quiz"            # the game that plays the quizzes made on the website
QUIZ_PREFIX = "quiz:"         # game id of one quiz in listings: quiz:<quiz id>
RECENT_US = 30_000_000        # "last press" shows presses of the last 30 seconds
ASSUMED_DELAY_US = 20_000     # used to place events when no clock samples exist yet


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


def _uid() -> str:
    return str(uuid.uuid4())


# ---- runs and actions -------------------------------------------------------------------------

def get_run(conn: sqlite3.Connection, session_id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM runs WHERE session_id = ? AND status = 'playing'", (session_id,)).fetchone()


def _current_action(conn: sqlite3.Connection, run: sqlite3.Row) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM actions WHERE run_id = ? AND page_index = ? ORDER BY start_us DESC, rowid DESC LIMIT 1",
                        (run["id"], run["page_index"])).fetchone()


def run_game(registry: GameRegistry, run: sqlite3.Row) -> Game:
    """The game of a run, with the content (such as a quiz) that was copied into it at the start."""
    game = registry.get(run["game_id"])
    return game.with_content(json.loads(run["content"])) if run["content"] else game


def _resolve(conn: sqlite3.Connection, registry: GameRegistry, game_id: str) -> Game:
    """The game to start for a game id from the listing: a game folder, or quiz:<id>."""
    try:
        if game_id.startswith(QUIZ_PREFIX):
            quiz = quizzes.get_quiz(conn, game_id[len(QUIZ_PREFIX):])
            return registry.get(QUIZ_GAME).with_content(quizzes.content(quiz))
        game = registry.get(game_id)
    except (KeyError, quizzes.NotFound):
        raise NotFound("game") from None
    if not game.listed:
        raise NotFound("game")                       # needs content, such as a quiz, to start
    return game


def _ctx(conn: sqlite3.Connection, session_id: str, game: Game, now_us: int) -> dict:
    people = conn.execute("SELECT id, name FROM participants WHERE session_id = ? AND status = 'active' "
                          "ORDER BY created_us, name", (session_id,)).fetchall()
    return {"participants": [{"id": p["id"], "name": p["name"]} for p in people], "digits": game.digits, "now_us": now_us}


def _open_action(conn: sqlite3.Connection, run_id: str, page_index: int, now_us: int) -> None:
    conn.execute("INSERT INTO actions (id, run_id, page_index, start_us) VALUES (?, ?, ?, ?)",
                 (_uid(), run_id, page_index, now_us))


def _close_actions(conn: sqlite3.Connection, run_id: str, now_us: int) -> None:
    conn.execute("UPDATE actions SET end_us = ? WHERE run_id = ? AND end_us IS NULL", (now_us, run_id))


def start_run(conn: sqlite3.Connection, registry: GameRegistry, session_id: str, game_id: str, now_us: int) -> None:
    if conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,)).fetchone() is None:
        raise NotFound("session")
    game = _resolve(conn, registry, game_id)
    if get_run(conn, session_id) is not None:
        raise Conflict("a game is already playing in this session")
    pages = game.pages(_ctx(conn, session_id, game, now_us))
    run_id = _uid()
    conn.execute("BEGIN")
    try:
        conn.execute("INSERT INTO runs (id, session_id, game_id, started_us, content) VALUES (?, ?, ?, ?, ?)",
                     (run_id, session_id, game.id, now_us,
                      json.dumps(game.content) if game.content is not None else None))
        if pages[0]["kind"] == "action":
            _open_action(conn, run_id, 0, now_us)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def command(conn: sqlite3.Connection, registry: GameRegistry, session_id: str, cmd: str, now_us: int, *,
            page: int | None = None, action_id: str | None = None) -> None:
    """Apply a leader command (decision B12). A command says which state it was based on
    (`page` for next/prev, `action_id` for clear). If the state has moved on, for example because
    another leader pressed the same button, the command does nothing."""
    run = get_run(conn, session_id)
    if run is None:
        if cmd == "end":
            return                                   # already over
        raise Conflict("no game is playing")
    game = run_game(registry, run)
    pages = game.pages(_ctx(conn, session_id, game, now_us))

    if cmd in ("next", "prev"):
        if page != run["page_index"]:
            return
        target = run["page_index"] + (1 if cmd == "next" else -1)
        if not 0 <= target < len(pages):
            return
        conn.execute("BEGIN")
        try:
            _close_actions(conn, run["id"], now_us)
            conn.execute("UPDATE runs SET page_index = ? WHERE id = ?", (target, run["id"]))
            if pages[target]["kind"] == "action":
                _open_action(conn, run["id"], target, now_us)
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    elif cmd == "clear":
        action = _current_action(conn, run)
        if pages[run["page_index"]]["kind"] != "action" or action is None:
            raise Conflict("there is no action to clear")
        if action_id != action["id"]:
            return
        conn.execute("BEGIN")
        try:
            conn.execute("UPDATE actions SET end_us = ? WHERE id = ?", (now_us, action["id"]))
            _open_action(conn, run["id"], run["page_index"], now_us)
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    elif cmd == "end":
        conn.execute("BEGIN")
        try:
            _close_actions(conn, run["id"], now_us)
            conn.execute("UPDATE runs SET status = 'ended', ended_us = ? WHERE id = ?", (now_us, run["id"]))
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    else:
        raise ValueError(f"unknown command {cmd!r}")


# ---- numbers of a participant ----------------------------------------------------------------------

def participant_numbers(conn: sqlite3.Connection, mac: str, since_us: int, now_us: int, *,
                        long_us: int = LONG_US, gap_us: int = GAP_US) -> list[dict]:
    """The numbers a clicker produced since `since_us` (server time), oldest first.

    Events are stored on the master clock. They are placed on the server clock with the clock
    samples of the bridge. A clicker is read within its latest master boot only."""
    last = conn.execute("SELECT bridge_id, mboot, ts_master_us, received_us FROM events WHERE mac = ? "
                        "ORDER BY received_us DESC, ts_master_us DESC LIMIT 1", (mac,)).fetchone()
    if last is None:
        return []
    mapped = master_to_server_us(conn, last["bridge_id"], last["mboot"], last["ts_master_us"])
    offset = mapped - last["ts_master_us"] if mapped is not None else last["received_us"] - last["ts_master_us"] - ASSUMED_DELAY_US
    events = load_events(conn, mac, last["mboot"], ts_from=since_us - offset)
    numbers = assemble(events, now_us - offset, long_us=long_us, gap_us=gap_us)
    return [{"digits": n.digits, "ts_us": n.ts_us + offset, "final": n.final} for n in numbers]


def _choice(numbers: list[dict], game: Game, since_us: int, until_us: int | None) -> dict | None:
    """The last valid number that started inside the window."""
    chosen = None
    for n in numbers:
        if n["ts_us"] < since_us or (until_us is not None and n["ts_us"] > until_us):
            continue
        if game.is_valid_choice(n["digits"]):
            chosen = n
    return chosen


# ---- the state that screens show --------------------------------------------------------------------

def _windows(conn: sqlite3.Connection, run: sqlite3.Row, pages: list[dict], now_us: int) -> dict[int, tuple[int, int | None]]:
    """The time window of the latest action on every action page that has been visited.
    Going back to a page and clearing starts a new action there; the latest one counts."""
    out: dict[int, tuple[int, int | None]] = {}
    rows = conn.execute("SELECT page_index, start_us, end_us FROM actions WHERE run_id = ? ORDER BY start_us, rowid",
                        (run["id"],)).fetchall()
    for r in rows:
        if r["page_index"] >= len(pages):
            continue
        end = r["end_us"]
        duration = pages[r["page_index"]].get("duration_sec")
        if duration is not None:
            limit = r["start_us"] + int(duration * 1_000_000)
            end = limit if end is None else min(end, limit)
        out[r["page_index"]] = (r["start_us"], end)
    return out


def state(conn: sqlite3.Connection, registry: GameRegistry, session_id: str, now_us: int) -> dict:
    session = conn.execute("SELECT id, name, hide_presses FROM sessions WHERE id = ?", (session_id,)).fetchone()
    if session is None:
        raise NotFound("session")
    out: dict[str, Any] = {"session": {"id": session["id"], "name": session["name"],
                                       "hide_presses": bool(session["hide_presses"])},
                           "server_time_us": now_us,
                           "run": None, "participants": [], "last_presses": [], "standings": []}
    run = get_run(conn, session_id)
    game = run_game(registry, run) if run else None
    ctx = _ctx(conn, session_id, game, now_us) if game else None

    # Participants who have a clicker. Clickers that belong to nobody never count (decision B5).
    paired = conn.execute(
        "SELECT p.id, p.name, a.clicker_mac, c.number FROM participants p "
        "JOIN clicker_assignments a ON a.participant_id = p.id AND a.to_us IS NULL "
        "JOIN clickers c ON c.mac = a.clicker_mac "
        "WHERE p.session_id = ? AND p.status = 'active' ORDER BY p.created_us, p.name", (session_id,)).fetchall()
    total_active = conn.execute("SELECT COUNT(*) FROM participants WHERE session_id = ? AND status = 'active'",
                                (session_id,)).fetchone()[0]

    recent_since = now_us - RECENT_US
    pages: list[dict] = []
    page_index = None
    windows: dict[int, tuple[int, int | None]] = {}
    if run:
        pages = game.pages(ctx)
        page_index = run["page_index"]
        windows = _windows(conn, run, pages, now_us)
    since = min([recent_since] + [w[0] for w in windows.values()])

    choices_by_page: dict[int, dict[str, dict]] = {i: {} for i in windows}
    latest: list[dict] = []
    for p in paired:
        numbers = participant_numbers(conn, p["clicker_mac"], since, now_us)
        for i, (start, end) in windows.items():
            mine = _choice(numbers, game, start, end)
            if mine:
                choices_by_page[i][p["id"]] = mine
        recent = [n for n in numbers if n["ts_us"] >= recent_since]
        if recent:
            latest.append({"participant": p["name"], "participant_id": p["id"], "digits": recent[-1]["digits"],
                           "ts_us": recent[-1]["ts_us"], "final": recent[-1]["final"]})
        label = f"#{p['number']}" if p["number"] is not None else p["clicker_mac"][-8:]
        out["participants"].append({"id": p["id"], "name": p["name"], "clicker": label, "choice": None})
    latest.sort(key=lambda r: r["ts_us"], reverse=True)
    out["last_presses"] = latest[:5]

    def plain(chosen: dict) -> dict:
        return {pid: {"digits": c["digits"], "ts_us": c["ts_us"]} for pid, c in chosen.items()}

    if run:
        page = pages[page_index]
        out["run"] = {
            "id": run["id"], "game": {"id": game.id, "name": game.name, "digits": game.digits},
            "page_index": page_index, "page_count": len(pages), "page": public_page(page),
            "titles": [p.get("title") or p["kind"] for p in pages],
        }
        current = choices_by_page.get(page_index, {}) if page["kind"] == "action" else {}
        for entry in out["participants"]:
            c = current.get(entry["id"])
            entry["choice"] = {"digits": c["digits"], "final": c["final"]} if c else None
        out["counts"] = {"active": total_active, "with_clicker": len(paired), "chosen": len(current)}

        if page["kind"] == "action":
            start, end = windows[page_index]
            action = _current_action(conn, run)
            duration = page.get("duration_sec")
            out["run"]["action"] = {
                "id": action["id"], "start_us": start, "duration_sec": duration,
                "remaining_sec": None if duration is None or end is None else max(0.0, (end - now_us) / 1e6),
                "ended": end is not None and end <= now_us,
            }
            out["run"]["feedback"] = game.feedback(page, plain(current), ctx)
            if session["hide_presses"]:
                out["last_presses"] = []             # the leader chose not to show who pressed what
        elif page.get("about") is not None:
            out["run"]["feedback"] = game.feedback(page, plain(choices_by_page.get(page["about"], {})), ctx)

        # Standing: points of the action pages before the current page. The page that is open
        # now is left out, so the standing never gives away answers before the reveal.
        if game.has_score:
            total: dict[str, int] = {}
            for i, chosen in choices_by_page.items():
                if i >= page_index:
                    continue
                for pid, pts in game.score(pages[i], plain(chosen), ctx).items():
                    total[pid] = total.get(pid, 0) + pts
            names = {p["id"]: p["name"] for p in paired}
            ranking = sorted(((names.get(pid, pid), pts, pid) for pid, pts in total.items() if pid in names),
                             key=lambda r: (-r[1], r[0]))
            ranking += [(n, 0, pid) for pid, n in names.items() if pid not in total]
            out["standings"] = [{"participant_id": pid, "name": n, "points": pts} for n, pts, pid in ranking]
    else:
        out["counts"] = {"active": total_active, "with_clicker": len(paired), "chosen": 0}
    return out
