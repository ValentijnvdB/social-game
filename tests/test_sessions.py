"""Sessions, participants, clicker assignments and pairing by code."""

import pytest
from starlette.testclient import TestClient

from clicker_bridge.core import Bridge
from clicker_bridge.queue import DurableQueue
from clicker_server import db, sessions
from clicker_server.app import create_app
from clicker_server.ingest import BridgeSession
from clicker_sim.bench import Bench

MAC_A = "AA:00:00:00:00:01"
MAC_B = "AA:00:00:00:00:02"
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


@pytest.fixture
def env(tmp_path):
    return Env(tmp_path)


def make_participant(env, name="Anna", session_name="Quiz"):
    s = sessions.create_session(env.conn, session_name, env.now)
    return sessions.add_participant(env.conn, s["id"], name, env.now)


# ---- sessions and participants --------------------------------------------------------------

def test_create_session_and_participants(env):
    s = sessions.create_session(env.conn, "  Friday quiz ", env.now)
    assert s["name"] == "Friday quiz"
    sessions.add_participant(env.conn, s["id"], "Anna", env.now)
    sessions.add_participant(env.conn, s["id"], "Bram", env.now + 1)
    got = sessions.get_session(env.conn, s["id"])
    assert [p["name"] for p in got["participants"]] == ["Anna", "Bram"]
    with pytest.raises(ValueError):
        sessions.add_participant(env.conn, s["id"], "  ", env.now)
    with pytest.raises(sessions.NotFound):
        sessions.add_participant(env.conn, "nope", "X", env.now)


# ---- assigning clickers ------------------------------------------------------------------------

def test_assign_replace_release(env):
    env.hello(MAC_A); env.hello(MAC_B)
    anna = make_participant(env)
    assert sessions.assign_clicker(env.conn, anna["id"], MAC_A, env.now)["clicker_mac"] == MAC_A
    assert sessions.assign_clicker(env.conn, anna["id"], MAC_B, env.now + 1)["clicker_mac"] == MAC_B   # replaces
    assert sessions.participant_of_clicker(env.conn, MAC_A) is None                                # A is free again
    assert sessions.participant_of_clicker(env.conn, MAC_B)["name"] == "Anna"
    assert sessions.release_clicker(env.conn, anna["id"], env.now + 2)["clicker_mac"] is None
    assert sessions.participant_of_clicker(env.conn, MAC_B) is None


def test_a_clicker_never_belongs_to_two_participants(env):
    env.hello(MAC_A)
    anna = make_participant(env)
    bram = sessions.add_participant(env.conn, anna["session_id"], "Bram", env.now)
    sessions.assign_clicker(env.conn, anna["id"], MAC_A, env.now)
    with pytest.raises(sessions.Conflict):
        sessions.assign_clicker(env.conn, bram["id"], MAC_A, env.now)
    sessions.release_clicker(env.conn, anna["id"], env.now)
    assert sessions.assign_clicker(env.conn, bram["id"], MAC_A, env.now)["clicker_mac"] == MAC_A


def test_history_of_assignments_is_kept(env):
    env.hello(MAC_A); env.hello(MAC_B)
    anna = make_participant(env)
    sessions.assign_clicker(env.conn, anna["id"], MAC_A, 10)
    sessions.assign_clicker(env.conn, anna["id"], MAC_B, 20)
    rows = env.conn.execute("SELECT clicker_mac, from_us, to_us FROM clicker_assignments ORDER BY from_us").fetchall()
    assert [(r["clicker_mac"], r["from_us"], r["to_us"]) for r in rows] == [(MAC_A, 10, 20), (MAC_B, 20, None)]


def test_stopping_a_participant_frees_the_clicker(env):
    env.hello(MAC_A)
    anna = make_participant(env)
    sessions.assign_clicker(env.conn, anna["id"], MAC_A, env.now)
    p = sessions.update_participant(env.conn, anna["id"], env.now, status="stopped")
    assert p["clicker_mac"] is None
    with pytest.raises(sessions.Conflict):
        sessions.assign_clicker(env.conn, anna["id"], MAC_A, env.now)     # a stopped participant cannot get one
    assert sessions.update_participant(env.conn, anna["id"], env.now, status="active")["status"] == "active"


def test_defective_clicker_cannot_be_assigned(env):
    env.hello(MAC_A)
    anna = make_participant(env)
    sessions.set_defective(env.conn, MAC_A, True)
    with pytest.raises(sessions.Conflict):
        sessions.assign_clicker(env.conn, anna["id"], MAC_A, env.now)


# ---- pairing by code -------------------------------------------------------------------------------

def test_code_has_four_digits_between_1_and_6_and_is_unique(env):
    s = sessions.create_session(env.conn, "Q", env.now)
    codes = []
    for i in range(300):
        p = sessions.add_participant(env.conn, s["id"], f"P{i}", env.now)
        codes.append(sessions.start_pairing(env.conn, p["id"], env.now)["code"])
    assert all(len(c) == 4 and set(c) <= set("123456") for c in codes)
    assert len(set(codes)) == 300


def test_pairing_by_typing_the_code(env):
    env.hello(MAC_A)
    anna = make_participant(env)
    pair = sessions.start_pairing(env.conn, anna["id"], env.now)
    replies = env.type_code(MAC_A, pair["code"])
    assert sessions.participant_of_clicker(env.conn, MAC_A)["id"] == anna["id"]
    assert replies[-1]["t"] == "to_master" and replies[-1]["msg"]["mac"] == MAC_A     # LED turns brighter green
    assert replies[-1]["msg"]["g"] == sessions.CLICKER_COLOR_PAIRED[1]
    assert sessions.participant_view(env.conn, anna["id"])["open_code"] is None       # the code is used up


def test_two_participants_pair_at_the_same_time(env):
    env.hello(MAC_A); env.hello(MAC_B)
    s = sessions.create_session(env.conn, "Q", env.now)
    anna = sessions.add_participant(env.conn, s["id"], "Anna", env.now)
    bram = sessions.add_participant(env.conn, s["id"], "Bram", env.now)
    ca = sessions.start_pairing(env.conn, anna["id"], env.now)["code"]
    cb = sessions.start_pairing(env.conn, bram["id"], env.now)["code"]
    env.type_code(MAC_B, cb)       # Bram's clicker first, with Anna's code still open
    env.type_code(MAC_A, ca)
    assert sessions.participant_of_clicker(env.conn, MAC_A)["name"] == "Anna"
    assert sessions.participant_of_clicker(env.conn, MAC_B)["name"] == "Bram"


def test_wrong_code_does_not_pair(env):
    env.hello(MAC_A)
    anna = make_participant(env)
    code = sessions.start_pairing(env.conn, anna["id"], env.now)["code"]
    wrong = "".join(str((int(c) % 6) + 1) for c in code)
    env.type_code(MAC_A, wrong)
    assert sessions.participant_of_clicker(env.conn, MAC_A) is None


def test_expired_code_does_not_pair(env):
    env.hello(MAC_A)
    anna = make_participant(env)
    code = sessions.start_pairing(env.conn, anna["id"], env.now)["code"]
    env.now += 31 * SEC
    env.type_code(MAC_A, code)
    assert sessions.participant_of_clicker(env.conn, MAC_A) is None


def test_digits_too_far_apart_do_not_pair(env):
    env.hello(MAC_A)
    anna = make_participant(env)
    code = sessions.start_pairing(env.conn, anna["id"], env.now)["code"]
    env.type_code(MAC_A, code, gap_s=3.5)
    assert sessions.participant_of_clicker(env.conn, MAC_A) is None


def test_extra_presses_before_the_code_do_not_matter(env):
    env.hello(MAC_A)
    anna = make_participant(env)
    code = sessions.start_pairing(env.conn, anna["id"], env.now)["code"]
    env.type_code(MAC_A, "55")
    env.type_code(MAC_A, code)
    assert sessions.participant_of_clicker(env.conn, MAC_A)["id"] == anna["id"]


def test_cancelled_and_replaced_codes_do_not_pair(env):
    env.hello(MAC_A)
    anna = make_participant(env)
    first = sessions.start_pairing(env.conn, anna["id"], env.now)["code"]
    sessions.start_pairing(env.conn, anna["id"], env.now)       # new code replaces the first
    if first != env.conn.execute("SELECT code FROM pairing_codes WHERE cancelled = 0").fetchone()["code"]:
        env.type_code(MAC_A, first)
        assert sessions.participant_of_clicker(env.conn, MAC_A) is None
    sessions.cancel_pairing(env.conn, anna["id"])
    env.type_code(MAC_A, env.conn.execute("SELECT code FROM pairing_codes ORDER BY rowid DESC").fetchone()["code"])
    assert sessions.participant_of_clicker(env.conn, MAC_A) is None


def test_release_events_and_duplicates_do_not_count_as_digits(env):
    env.hello(MAC_A)
    anna = make_participant(env)
    code = sessions.start_pairing(env.conn, anna["id"], env.now)["code"]
    for ch in code[:3]:
        env.now += SEC // 2
        env.press(MAC_A, int(ch))
        env.press(MAC_A, int(ch), ev="up")
    assert sessions.participant_of_clicker(env.conn, MAC_A) is None
    env.now += SEC // 2
    env.press(MAC_A, int(code[3]))
    assert sessions.participant_of_clicker(env.conn, MAC_A)["id"] == anna["id"]


def test_paired_clicker_gets_its_colour_again_after_a_restart(env):
    env.hello(MAC_A)
    anna = make_participant(env)
    sessions.assign_clicker(env.conn, anna["id"], MAC_A, env.now)
    reply = env.hello(MAC_A)
    assert reply and reply[0]["msg"]["g"] == sessions.CLICKER_COLOR_PAIRED[1]


# ---- bridge passes only LED commands to the master ------------------------------------------------------

def test_bridge_forwards_only_led_commands(tmp_path):
    to_master = []
    bridge = Bridge(DurableQueue(tmp_path / "q.sqlite", durable=False), "b", to_master.append, lambda m: None, lambda: 0)
    bridge.on_server_message({"t": "to_master", "msg": {"t": "led", "mac": MAC_A, "r": 0, "g": 40, "b": 0}})
    bridge.on_server_message({"t": "to_master", "msg": {"t": "reboot"}})
    assert to_master == [{"t": "led", "mac": MAC_A, "r": 0, "g": 40, "b": 0}]


# ---- HTTP API --------------------------------------------------------------------------------------------

def test_api_flow(tmp_path):
    clock = {"now": 1_000 * SEC}
    app = create_app(tmp_path / "s.sqlite", durable=False, now_us=lambda: clock["now"])
    with TestClient(app) as client, client.websocket_connect("/ws/bridge") as ws:
        ws.send_json({"t": "hello_bridge", "bridge_id": "b"})
        assert ws.receive_json() == {"t": "welcome"}
        for i, mac in enumerate((MAC_A, MAC_B), start=1):          # two clickers announce themselves
            ws.send_json({"t": "line", "qseq": i, "line": {"t": "hello", "mboot": 1, "id": i, "mac": mac, "boot": 1, "fw": 2}})
            assert ws.receive_json()["t"] == "ack"

        s = client.post("/api/sessions", json={"name": "Quiz"}).json()
        anna = client.post(f"/api/sessions/{s['id']}/participants", json={"name": "Anna"}).json()
        bram = client.post(f"/api/sessions/{s['id']}/participants", json={"name": "Bram"}).json()
        assert {c["mac"] for c in client.get("/api/clickers").json()} == {MAC_A, MAC_B}

        # choose from the list: the master gets an LED command
        r = client.put(f"/api/participants/{anna['id']}/clicker", json={"mac": MAC_A})
        assert r.status_code == 200 and r.json()["clicker_mac"] == MAC_A
        assert ws.receive_json() == {"t": "to_master", "msg": {"t": "led", "mac": MAC_A, "r": 0, "g": 40, "b": 0}}
        assert client.put(f"/api/participants/{bram['id']}/clicker", json={"mac": MAC_A}).status_code == 409
        assert client.put(f"/api/participants/{bram['id']}/clicker", json={"mac": "AA:00:00:00:00:99"}).status_code == 404
        owners = {c["mac"]: c["participant_name"] for c in client.get("/api/clickers").json()}
        assert owners == {MAC_A: "Anna", MAC_B: None}

        # release: colour goes back
        client.delete(f"/api/participants/{anna['id']}/clicker")
        assert ws.receive_json()["msg"]["g"] == 10

        # pairing code, which expires
        code = client.post(f"/api/participants/{bram['id']}/pairing").json()
        assert len(code["code"]) == 4
        got = client.get(f"/api/sessions/{s['id']}").json()["participants"]
        assert [p["open_code"]["code"] for p in got if p["name"] == "Bram"] == [code["code"]]
        clock["now"] += 31 * SEC
        got = client.get(f"/api/sessions/{s['id']}").json()["participants"]
        assert all(p["open_code"] is None for p in got)

        assert client.get("/api/sessions/nope").status_code == 404
        assert client.post("/api/sessions", json={"name": " "}).status_code == 422
        assert client.patch(f"/api/participants/{bram['id']}", json={"status": "weird"}).status_code == 422


# ---- through the whole simulated chain ----------------------------------------------------------------------

def test_pairing_through_the_simulated_chain(tmp_path):
    bench = Bench(tmp_path, n_clickers=3, loss=0.2)
    bench.run(3)                                           # the clickers say hello
    now = bench.server_now()
    s = sessions.create_session(bench.server_conn, "Q", now)
    anna = sessions.add_participant(bench.server_conn, s["id"], "Anna", now)
    code = sessions.start_pairing(bench.server_conn, anna["id"], now)["code"]
    clicker = bench.clickers[1]
    for ch in code:
        bench.press(clicker, int(ch))
        bench.run(0.4)
    bench.run(10)
    assert sessions.participant_of_clicker(bench.server_conn, clicker.mac)["name"] == "Anna"
    assert sessions.participant_of_clicker(bench.server_conn, bench.clickers[0].mac) is None


def test_api_status_recent_events_and_sticker_numbers(tmp_path):
    clock = {"now": 1_000 * SEC}
    app = create_app(tmp_path / "s.sqlite", durable=False, now_us=lambda: clock["now"], web_dir=None)
    with TestClient(app) as client:
        assert client.get("/api/status").json()["bridges"] == 0
        with client.websocket_connect("/ws/bridge") as ws:
            ws.send_json({"t": "hello_bridge", "bridge_id": "b1"})
            ws.receive_json()
            assert client.get("/api/status").json()["bridges"] == 1
            for i, mac in enumerate((MAC_A, MAC_B), start=1):
                ws.send_json({"t": "line", "qseq": i, "line": {
                    "t": "press", "mboot": 1, "id": i, "mac": mac, "boot": 1, "seq": 0, "btn": 2 + i, "ts": 10 * i, "stale": 0, "fw": 2}})
                ws.receive_json()
            clock["now"] += 5 * SEC
            recent = client.get("/api/events/recent?limit=5").json()
            assert [(r["mac"], r["btn"], r["seconds_ago"]) for r in recent] == [(MAC_B, 4, 5.0), (MAC_A, 3, 5.0)]
            assert recent[0]["participant_name"] is None

            assert client.put(f"/api/clickers/{MAC_A}/number", json={"number": 7}).status_code == 200
            assert client.put(f"/api/clickers/{MAC_B}/number", json={"number": 7}).status_code == 409
            assert client.put(f"/api/clickers/{MAC_B}/number", json={"number": 0}).status_code == 422
            assert client.put(f"/api/clickers/{MAC_A}/number", json={"number": None}).status_code == 200
            assert client.put("/api/clickers/AA:00:00:00:00:99/number", json={"number": 1}).status_code == 404
        assert client.get("/api/status").json()["bridges"] == 0


# ---- button map: a clicker wired differently ------------------------------------------------------------

PAIRS_SWAPPED = [2, 1, 4, 3, 6, 5]      # physical 1 counts as 2, 2 as 1, and so on


def test_button_map_validation_and_identity(env):
    env.hello(MAC_A)
    assert sessions.get_button_map(env.conn, MAC_A) == [1, 2, 3, 4, 5, 6]
    sessions.set_button_map(env.conn, MAC_A, PAIRS_SWAPPED)
    assert sessions.get_button_map(env.conn, MAC_A) == PAIRS_SWAPPED
    assert [c for c in sessions.list_clickers(env.conn) if c["mac"] == MAC_A][0]["button_map"] == PAIRS_SWAPPED
    for bad in ([1, 2, 3], [1, 2, 3, 4, 5, 7], [0, 1, 2, 3, 4, 5], [1, 2, 3, 4, 5, "6"], [True, 2, 3, 4, 5, 6]):
        with pytest.raises(ValueError):
            sessions.set_button_map(env.conn, MAC_A, bad)
    sessions.set_button_map(env.conn, MAC_A, [1, 2, 3, 4, 5, 6])      # the identity is stored as "no map"
    assert env.conn.execute("SELECT button_map FROM clickers WHERE mac = ?", (MAC_A,)).fetchone()[0] is None
    with pytest.raises(sessions.NotFound):
        sessions.set_button_map(env.conn, "AA:00:00:00:00:99", PAIRS_SWAPPED)


def test_events_keep_the_raw_button_and_are_read_through_the_map(env):
    from clicker_server.events import load_events
    env.hello(MAC_A)
    sessions.set_button_map(env.conn, MAC_A, PAIRS_SWAPPED)
    env.press(MAC_A, 1, at_s=10)
    env.press(MAC_A, 1, at_s=10.2, ev="up")
    env.press(MAC_A, 5, at_s=11)
    assert [r["btn"] for r in env.conn.execute("SELECT btn FROM events ORDER BY ts_master_us")] == [1, 1, 5]   # raw
    got = load_events(env.conn, MAC_A, mboot=1)
    assert [(e.ev, e.btn) for e in got] == [("down", 2), ("up", 2), ("down", 6)]
    # changing the map later corrects the old events too
    sessions.set_button_map(env.conn, MAC_A, None)
    assert [e.btn for e in load_events(env.conn, MAC_A, mboot=1)] == [1, 1, 5]


def test_pairing_code_is_read_through_the_map(env):
    env.hello(MAC_A)
    sessions.set_button_map(env.conn, MAC_A, PAIRS_SWAPPED)
    anna = make_participant(env)
    code = sessions.start_pairing(env.conn, anna["id"], env.now)["code"]
    for ch in code:                                  # the participant types the code on the physical buttons
        env.now += SEC // 2
        env.press(MAC_A, PAIRS_SWAPPED[int(ch) - 1])   # the swap is its own inverse
    assert sessions.participant_of_clicker(env.conn, MAC_A)["id"] == anna["id"]


def test_pairing_without_the_map_does_not_match_a_swapped_clicker(env):
    env.hello(MAC_A)
    anna = make_participant(env)
    code = sessions.start_pairing(env.conn, anna["id"], env.now)["code"]
    for ch in code:
        env.now += SEC // 2
        env.press(MAC_A, PAIRS_SWAPPED[int(ch) - 1])   # physical buttons as seen on a swapped clicker, no map set
    assert sessions.participant_of_clicker(env.conn, MAC_A) is None


def test_api_button_map_and_recent_events(tmp_path):
    app = create_app(tmp_path / "s.sqlite", durable=False, web_dir=None)
    with TestClient(app) as client, client.websocket_connect("/ws/bridge") as ws:
        ws.send_json({"t": "hello_bridge", "bridge_id": "b"})
        ws.receive_json()
        ws.send_json({"t": "line", "qseq": 1, "line": {"t": "press", "mboot": 1, "id": 1, "mac": MAC_A, "boot": 4, "seq": 9,
                                                        "btn": 1, "ts": 5, "stale": 0, "fw": 2}})
        ws.receive_json()
        assert client.put(f"/api/clickers/{MAC_A}/button-map", json={"map": PAIRS_SWAPPED}).json()["button_map"] == PAIRS_SWAPPED
        recent = client.get("/api/events/recent").json()[0]
        assert (recent["btn"], recent["raw_btn"], recent["boot"], recent["seq"]) == (2, 1, 4, 9)
        assert client.get("/api/clickers").json()[0]["button_map"] == PAIRS_SWAPPED
        assert client.put(f"/api/clickers/{MAC_A}/button-map", json={"map": [1, 2]}).status_code == 422
        assert client.put(f"/api/clickers/{MAC_A}/button-map", json={"map": None}).json()["button_map"] is None
        assert client.get("/api/events/recent").json()[0]["btn"] == 1
