import json

from clicker_bridge.core import Bridge
from clicker_bridge.queue import DurableQueue
from clicker_server import db
from clicker_server.ingest import BridgeSession


def test_migrations_are_idempotent(tmp_path):
    conn = db.connect(tmp_path / "a.sqlite", durable=False)
    assert db.schema_version(conn) == len(list(db.MIGRATIONS_DIR.glob('*.sql')))
    conn.close()
    conn = db.connect(tmp_path / "a.sqlite", durable=False)
    assert db.schema_version(conn) == len(list(db.MIGRATIONS_DIR.glob('*.sql')))


def test_queue_remembers_done_lines(tmp_path):
    q = DurableQueue(tmp_path / "q.sqlite", durable=False)
    assert q.put(1, 1, {"t": "press"})
    (qseq, _), = q.pending()
    q.mark_done(qseq)
    assert q.pending() == []
    assert not q.put(1, 1, {"t": "press"})        # a late copy from the master is not forwarded again
    assert q.pending() == []


def test_bridge_acks_master_only_after_storing_and_ignores_garbage(tmp_path):
    sent_master, sent_server = [], []
    q = DurableQueue(tmp_path / "q.sqlite", durable=False)
    bridge = Bridge(q, "b", sent_master.append, sent_server.append, now_us=lambda: 0)
    for junk in ("", "{\"t\":\"pre", "[1,2]", "{\"t\":\"press\"}"):
        bridge.on_master_line(junk)
    assert sent_master == [] and q.pending_count() == 0
    bridge.on_master_line(json.dumps({"t": "press", "mboot": 5, "id": 9, "mac": "AA:BB:CC:DD:EE:FF"}))
    assert sent_master == [{"t": "ack", "mboot": 5, "id": 9}]
    assert q.pending_count() == 1                  # stored although the server is not connected


def test_server_acknowledges_unusable_lines_so_they_cannot_block_the_queue(tmp_path):
    conn = db.connect(tmp_path / "s.sqlite", durable=False)
    session = BridgeSession(conn, lambda: 1)
    assert session.handle({"t": "hello_bridge", "bridge_id": "b"}) == [{"t": "welcome"}]
    bad = {"t": "press", "mboot": 1, "id": 1, "mac": "AA:BB:CC:DD:EE:FF", "boot": 1, "seq": 1, "btn": 9, "ts": 5}
    assert session.handle({"t": "line", "qseq": 4, "line": bad}) == [{"t": "ack", "qseq": 4}]
    assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM diagnostics WHERE kind = 'bad_line'").fetchone()[0] == 1


def test_server_requires_hello_first(tmp_path):
    conn = db.connect(tmp_path / "s.sqlite", durable=False)
    session = BridgeSession(conn, lambda: 1)
    assert session.handle({"t": "line", "qseq": 1, "line": {}})[0]["t"] == "error"
