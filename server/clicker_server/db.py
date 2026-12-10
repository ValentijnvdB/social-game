"""SQLite access with numbered SQL migrations (decision B9)."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def schema_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def migrate(conn: sqlite3.Connection) -> None:
    """Run all migrations newer than the database's schema version, in order."""
    current = schema_version(conn)
    files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    for f in files:
        match = re.match(r"(\d+)_", f.name)
        if not match:
            raise ValueError(f"bad migration file name: {f.name}")
        number = int(match.group(1))
        if number <= current:
            continue
        conn.executescript(f"BEGIN;\n{f.read_text(encoding='utf-8')}\nPRAGMA user_version = {number};\nCOMMIT;")


def connect(path: str | Path, *, durable: bool = True) -> sqlite3.Connection:
    """Open (and migrate) the database.

    durable=True uses synchronous=FULL: a commit survives power loss. This is what the
    "no lost presses" guarantee relies on, because the server acknowledges only after commit.
    Tests may pass durable=False for speed.

    The connection may be used from several threads, but callers must not use it from two
    threads at the same time (the server runs all handlers on one event loop).
    """
    conn = sqlite3.connect(str(path), isolation_level=None, check_same_thread=False)  # explicit transactions
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute(f"PRAGMA synchronous = {'FULL' if durable else 'NORMAL'}")
    migrate(conn)
    return conn
