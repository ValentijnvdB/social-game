"""End-to-end checks of the press chain with simulated hardware (control point of build step 1)."""

import random

from clicker_server.ingest import master_to_server_us
from clicker_sim.bench import Bench

TOLERANCE_US = 10          # simulated clock error of a clicker


def _press_storm(bench: Bench, count: int, seed: int = 7) -> None:
    rng = random.Random(seed)
    for _ in range(count):
        bench.press(rng.choice(bench.clickers), rng.randint(1, 6))
        bench.run(rng.random() * 0.01)


def _assert_all_stored_once(bench: Bench) -> None:
    rows = bench.stored_events()
    keys = [(r["mac"], r["boot"], r["seq"]) for r in rows]
    assert len(keys) == len(set(keys)), "duplicate events stored"
    missing = set(bench.truth) - set(keys)
    assert not missing, f"{len(missing)} presses lost"
    assert set(keys) == set(bench.truth), "events stored that were never pressed"
    for r in rows:
        t_true, btn = bench.truth[(r["mac"], r["boot"], r["seq"])]
        assert r["btn"] == btn
        assert abs(r["ts_master_us"] - bench.true_master_time(r["mboot"], t_true)) <= TOLERANCE_US


def test_40_clickers_1000_presses_with_packet_loss(tmp_path):
    bench = Bench(tmp_path, n_clickers=40, loss=0.2)
    bench.run(3)
    _press_storm(bench, 1000)
    bench.run(60)
    assert len(bench.truth) == 1000
    _assert_all_stored_once(bench)
    assert all(c.lost_presses == 0 for c in bench.clickers)


def test_order_follows_press_time_not_arrival(tmp_path):
    bench = Bench(tmp_path, n_clickers=10, loss=0.3)
    bench.run(3)
    for i in range(200):               # at least 1 ms apart: far above the clock error
        bench.press(bench.clickers[i % 10], 1 + i % 6)
        bench.run(0.001)
    bench.run(60)
    rows = bench.stored_events()
    by_time = [(r["mac"], r["boot"], r["seq"]) for r in rows]
    by_truth = sorted(bench.truth, key=lambda k: bench.truth[k][0])
    assert by_time == by_truth


def test_bridge_restart_loses_nothing(tmp_path):
    bench = Bench(tmp_path, n_clickers=40)
    bench.run(3)
    _press_storm(bench, 300, seed=1)
    bench.stop_bridge()                # nobody reads the USB port for a while
    _press_storm(bench, 300, seed=2)
    bench.run(2)
    bench.start_bridge()               # new process, same queue on disk
    _press_storm(bench, 300, seed=3)
    bench.run(60)
    _assert_all_stored_once(bench)


def test_server_outage_loses_nothing_and_clickers_do_not_resend_forever(tmp_path):
    bench = Bench(tmp_path, n_clickers=40)
    bench.run(3)
    bench.set_link(False)
    _press_storm(bench, 400, seed=4)
    bench.run(5)
    assert bench.bridge.queue.pending_count() > 0
    bench.set_link(True)
    bench.run(30)
    _assert_all_stored_once(bench)
    assert bench.bridge.queue.pending_count() == 0
    assert all(not c._queue for c in bench.clickers)


def test_master_restart_loses_nothing(tmp_path):
    bench = Bench(tmp_path, n_clickers=20)
    bench.run(3)
    _press_storm(bench, 200, seed=5)
    bench.master.restart()             # queue in RAM is gone, new mboot, clock back to 0
    _press_storm(bench, 200, seed=6)
    bench.run(60)
    assert len(bench.master.boots) == 2
    _assert_all_stored_once(bench)


def test_duplicate_lines_are_stored_once(tmp_path):
    bench = Bench(tmp_path, n_clickers=5)
    bench.run(3)
    bench.press(bench.clickers[0], 3)
    bench.run(0.5)
    line = bench.bridge.queue.pending()[0][1] if bench.bridge.queue.pending_count() else None
    bench.run(10)
    rows = bench.stored_events()
    assert len(rows) == 1
    # The same line delivered again, as the master does until it gets an ack.
    session = bench.session
    session.handle({"t": "line", "qseq": 999, "line": {
        "t": "press", "mboot": rows[0]["mboot"], "id": 1, "mac": rows[0]["mac"], "boot": rows[0]["boot"],
        "seq": rows[0]["seq"], "btn": 3, "ts": rows[0]["ts_master_us"], "stale": 0, "fw": 2}})
    assert len(bench.stored_events()) == 1


def test_release_events_are_stored(tmp_path):
    bench = Bench(tmp_path, n_clickers=3, with_release=True)
    bench.run(3)
    bench.press(bench.clickers[0], 2, "down")
    bench.run(0.7)
    bench.press(bench.clickers[0], 2, "up")
    bench.run(10)
    rows = bench.stored_events()
    assert [r["ev"] for r in rows] == ["down", "up"]
    assert rows[1]["ts_master_us"] - rows[0]["ts_master_us"] > 600_000


def test_clock_mapping_master_to_server(tmp_path):
    bench = Bench(tmp_path, n_clickers=1)
    bench.run(40)                      # a few measurement rounds
    mboot = bench.master.mboot
    for master_us in (5_000_000, 20_000_000, 35_000_000):
        server_us = master_to_server_us(bench.server_conn, bench.bridge_id, mboot, master_us)
        assert server_us is not None
        expected = master_us + bench.master.t0 + bench.server_skew     # the world time is the same everywhere
        assert abs(server_us - expected) < 3_000
