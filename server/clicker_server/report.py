"""Show what the server has stored: clickers, latest events, clock samples, diagnostics.

    python -m clicker_server.report --db data/server.sqlite            # one report
    python -m clicker_server.report --db data/server.sqlite --follow   # new events as they arrive
"""

from __future__ import annotations

import argparse
import sqlite3
import time
from datetime import datetime, timezone

from .ingest import master_to_server_us


def _clock(us: int) -> str:
    return datetime.fromtimestamp(us / 1e6, tz=timezone.utc).astimezone().strftime("%H:%M:%S.%f")[:-3]


def _event_line(conn: sqlite3.Connection, r: sqlite3.Row) -> str:
    server_us = master_to_server_us(conn, r["bridge_id"], r["mboot"], r["ts_master_us"])
    when = _clock(server_us) if server_us is not None else "no clock yet"
    late = f"{(r['received_us'] - server_us) / 1000:7.1f} ms" if server_us is not None else "      -   "
    return (f"{when}  {r['mac']}  btn {r['btn']} {r['ev']:<4}  seq {r['seq']:>5}  "
            f"master {r['ts_master_us'] / 1e6:10.6f} s  delay {late}  {'STALE' if r['stale'] else ''}")


def report(conn: sqlite3.Connection, limit: int) -> None:
    n_events = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    print(f"== Events: {n_events} stored")

    print("\n== Clickers")
    for r in conn.execute(
        "SELECT c.mac, c.firmware, c.last_seen_us, (SELECT COUNT(*) FROM events e WHERE e.mac = c.mac) AS n "
        "FROM clickers c ORDER BY c.last_seen_us DESC"
    ):
        print(f"  {r['mac']}  fw {r['firmware']}  {r['n']:>5} events  last seen {_clock(r['last_seen_us'])}")
    if not conn.execute("SELECT 1 FROM clickers").fetchone():
        print("  (none)")

    print(f"\n== Latest {limit} events (delay = stored minus pressed, includes the clock error)")
    rows = conn.execute("SELECT * FROM events ORDER BY received_us DESC, ts_master_us DESC LIMIT ?", (limit,)).fetchall()
    for r in reversed(rows):
        print("  " + _event_line(conn, r))
    if not rows:
        print("  (none)")

    print("\n== Clock samples (master time to server time)")
    for r in conn.execute(
        "SELECT bridge_id, mboot, COUNT(*) AS n, MIN(rtt_us) AS best, AVG(rtt_us) AS mean, MAX(master_us) AS last "
        "FROM clock_samples GROUP BY bridge_id, mboot ORDER BY MAX(master_us) DESC LIMIT 5"
    ):
        print(f"  bridge {r['bridge_id'][:8]}  mboot {r['mboot']}: {r['n']} samples, "
              f"round trip best {r['best'] / 1000:.2f} ms, mean {r['mean'] / 1000:.2f} ms, "
              f"master clock at {r['last'] / 1e6:.0f} s")
    if not conn.execute("SELECT 1 FROM clock_samples").fetchone():
        print("  (none yet: the first round takes about 10 s after the bridge connects)")

    print("\n== Diagnostics (latest 10)")
    for r in conn.execute("SELECT kind, payload, created_us FROM diagnostics ORDER BY created_us DESC LIMIT 10"):
        print(f"  {_clock(r['created_us'])}  {r['kind']}  {r['payload'][:150]}")
    if not conn.execute("SELECT 1 FROM diagnostics").fetchone():
        print("  (none)")


def follow(conn: sqlite3.Connection) -> None:
    last = conn.execute("SELECT COALESCE(MAX(rowid), 0) FROM events").fetchone()[0]
    print("Waiting for events, Ctrl+C to stop.")
    while True:
        for r in conn.execute("SELECT rowid, * FROM events WHERE rowid > ? ORDER BY rowid", (last,)):
            last = r["rowid"]
            print(_event_line(conn, r), flush=True)
        time.sleep(0.2)


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect the server database (read only)")
    parser.add_argument("--db", default="data/server.sqlite")
    parser.add_argument("-n", type=int, default=20, help="number of latest events to show")
    parser.add_argument("--follow", action="store_true", help="keep printing new events")
    args = parser.parse_args()
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        follow(conn) if args.follow else report(conn, args.n)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
