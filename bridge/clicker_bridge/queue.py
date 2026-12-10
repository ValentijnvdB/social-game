"""Durable queue on disk between the master and the server.

A line is stored here before the bridge acknowledges it to the master, and stays until the
server acknowledges it. Rows are kept (marked done) so a late duplicate from the master is
recognised and not forwarded again; old done rows can be pruned.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path


class DurableQueue:
    def __init__(self, path: str | Path, *, durable: bool = True):
        self.conn = sqlite3.connect(str(path), isolation_level=None, check_same_thread=False)
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.execute(f"PRAGMA synchronous = {'FULL' if durable else 'NORMAL'}")
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS q ("
            " qseq INTEGER PRIMARY KEY AUTOINCREMENT,"
            " mboot INTEGER NOT NULL,"
            " line_id INTEGER NOT NULL,"
            " payload TEXT NOT NULL,"
            " done INTEGER NOT NULL DEFAULT 0,"
            " UNIQUE (mboot, line_id))"
        )

    def put(self, mboot: int, line_id: int, line: dict) -> bool:
        """Store a line. Returns False if this (mboot, id) was seen before."""
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO q (mboot, line_id, payload) VALUES (?, ?, ?)",
            (mboot, line_id, json.dumps(line, separators=(",", ":"))),
        )
        return cur.rowcount == 1

    def pending(self, after_qseq: int = 0, limit: int = 500) -> list[tuple[int, dict]]:
        rows = self.conn.execute(
            "SELECT qseq, payload FROM q WHERE done = 0 AND qseq > ? ORDER BY qseq LIMIT ?",
            (after_qseq, limit),
        ).fetchall()
        return [(r[0], json.loads(r[1])) for r in rows]

    def mark_done(self, qseq: int) -> None:
        self.conn.execute("UPDATE q SET done = 1 WHERE qseq = ?", (qseq,))

    def pending_count(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM q WHERE done = 0").fetchone()[0]

    def prune(self, keep_last: int = 100_000) -> None:
        """Forget old done rows. Keep plenty so late duplicates are still recognised."""
        self.conn.execute(
            "DELETE FROM q WHERE done = 1 AND qseq <= (SELECT COALESCE(MAX(qseq), 0) FROM q) - ?",
            (keep_last,),
        )

    def close(self) -> None:
        self.conn.close()
