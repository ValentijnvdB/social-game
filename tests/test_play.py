"""Playing a game: runs, commands, choices, feedback and the live WebSocket."""

import json

import pytest
from starlette.testclient import TestClient

from clicker_server import play, sessions
from clicker_server.app import create_app
from clicker_server.games import GameRegistry
from helpers import SEC, Env

MAC_A = "AA:00:00:00:00:01"
MAC_B = "AA:00:00:00:00:02"
MAC_C = "AA:00:00:00:00:03"


@pytest.fixture
def registry():
    return GameRegistry()          # the games folder of the repository


@pytest.fixture
def table(tmp_path, registry):
    """A session with Anna (clicker A) and Bram (clicker B), and a third clicker nobody has."""
    env = Env(tmp_path)
    env.clock(0)                   # master time equals server time
    for mac in (MAC_A, MAC_B, MAC_C):
        env.hello(mac)
    s = sessions.create_session(env.conn, "Quiz", env.now)
    anna = sessions.add_participant(env.conn, s["id"], "Anna", env.now)
    bram = sessions.add_participant(env.conn, s["id"], "Bram", env.now)
    sessions.assign_clicker(env.conn, anna["id"], MAC_A, env.now)
    sessions.assign_clicker(env.conn, bram["id"], MAC_B, env.now)
    env.sid, env.anna, env.bram, env.registry = s["id"], anna, bram, registry
    return env


def st(env):
    return play.state(env.conn, env.registry, env.sid, env.now)


def cmd(env, name, **kw):
    play.command(env.conn, env.registry, env.sid, name, env.now, **kw)
    return st(env)


def go_to_action(env):
    play.start_run(env.conn, env.registry, env.sid, "test-clicker", env.now)
    cmd(env, "next", page=0)
    return cmd(env, "next", page=1)


# ---- runs and navigation -----------------------------------------------------------------------

def test_start_run_and_navigate(table):
    assert st(table)["run"] is None
    play.start_run(table.conn, table.registry, table.sid, "test-clicker", table.now)
    run = st(table)["run"]
    assert run["game"]["name"] == "Test je clicker" and run["page"]["kind"] == "intro" and run["page_count"] == 4
    assert [t for t in run["titles"]][0] == "Test je clicker"
    assert cmd(table, "next", page=0)["run"]["page"]["kind"] == "explain"
    assert cmd(table, "prev", page=1)["run"]["page_index"] == 0
    assert cmd(table, "prev", page=0)["run"]["page_index"] == 0          # nothing before the first page


def test_start_run_errors(table):
    with pytest.raises(play.NotFound):
        play.start_run(table.conn, table.registry, table.sid, "nope", table.now)
    with pytest.raises(play.NotFound):
        play.start_run(table.conn, table.registry, "nope", "test-clicker", table.now)
    play.start_run(table.conn, table.registry, table.sid, "test-clicker", table.now)
    with pytest.raises(play.Conflict):
        play.start_run(table.conn, table.registry, table.sid, "test-clicker", table.now)


def test_two_leaders_pressing_next_at_the_same_time_skip_nothing(table):
    play.start_run(table.conn, table.registry, table.sid, "test-clicker", table.now)
    cmd(table, "next", page=0)
    assert cmd(table, "next", page=0)["run"]["page_index"] == 1          # same state again: ignored
    assert cmd(table, "next", page=1)["run"]["page_index"] == 2


def test_end_is_idempotent_and_a_new_game_can_start(table):
    play.start_run(table.conn, table.registry, table.sid, "test-clicker", table.now)
    assert cmd(table, "end")["run"] is None
    assert cmd(table, "end")["run"] is None
    with pytest.raises(play.Conflict):
        play.command(table.conn, table.registry, table.sid, "next", table.now, page=0)
    play.start_run(table.conn, table.registry, table.sid, "test-clicker", table.now)
    assert st(table)["run"]["page_index"] == 0


# ---- presses ------------------------------------------------------------------------------------------

def test_last_press_shows_name_and_number_and_ignores_unpaired_clickers(table):
    play.start_run(table.conn, table.registry, table.sid, "test-clicker", table.now)
    table.now += 5 * SEC
    table.press(MAC_A, 4)
    table.now += 1 * SEC
    table.press(MAC_C, 6)                       # nobody has this clicker (decision B5)
    last = st(table)["last_presses"]
    assert [(p["participant"], p["digits"]) for p in last] == [("Anna", "4")]
    table.now += 1 * SEC
    table.press(MAC_B, 2)
    assert [(p["participant"], p["digits"]) for p in st(table)["last_presses"]] == [("Bram", "2"), ("Anna", "4")]
    table.now += 40 * SEC                       # presses older than 30 s disappear
    assert st(table)["last_presses"] == []


def test_button_map_applies_to_what_the_screen_shows(table):
    sessions.set_button_map(table.conn, MAC_A, [2, 1, 4, 3, 6, 5])
    play.start_run(table.conn, table.registry, table.sid, "test-clicker", table.now)
    table.now += SEC
    table.press(MAC_A, 1)
    assert st(table)["last_presses"][0]["digits"] == "2"


def test_leader_can_hide_presses_while_a_question_is_open(table):
    play.start_run(table.conn, table.registry, table.sid, "test-clicker", table.now)
    sessions.update_session(table.conn, table.sid, hide_presses=True)
    table.now += SEC
    table.press(MAC_A, 4)
    s = st(table)
    assert s["session"]["hide_presses"] is True
    assert s["last_presses"][0]["digits"] == "4"            # not a question page: still shown
    table.now += SEC
    cmd(table, "next", page=0)
    s = cmd(table, "next", page=1)
    table.now += SEC
    table.press(MAC_B, 2)
    s = st(table)
    assert s["run"]["page"]["kind"] == "action" and s["last_presses"] == []
    assert s["counts"]["chosen"] == 1                       # choices still count
    sessions.update_session(table.conn, table.sid, hide_presses=False)   # switched off during the question
    assert [p["participant"] for p in st(table)["last_presses"]] == ["Bram", "Anna"]


# ---- actions ------------------------------------------------------------------------------------------

def test_choices_count_inside_the_action_and_clear_starts_over(table):
    table.now += 10 * SEC
    table.press(MAC_A, 3)                        # before the action: not a choice
    table.now += 5 * SEC
    s = go_to_action(table)
    action = s["run"]["action"]
    assert s["run"]["page"]["kind"] == "action" and action["remaining_sec"] is None and not action["ended"]
    assert s["counts"] == {"active": 2, "with_clicker": 2, "chosen": 0}

    table.now += 2 * SEC
    table.press(MAC_A, 5)
    table.now += SEC
    table.press(MAC_B, 5)
    table.now += SEC
    table.press(MAC_A, 2)                        # the last choice counts
    s = st(table)
    assert {p["name"]: p["choice"]["digits"] for p in s["participants"]} == {"Anna": "2", "Bram": "5"}
    assert s["run"]["feedback"]["bars"] == {"2": 1, "5": 1}
    assert s["counts"]["chosen"] == 2

    # clear: everything before is gone; a second clear from the old state does nothing
    table.now += SEC
    cleared = cmd(table, "clear", action_id=action["id"])
    assert cleared["counts"]["chosen"] == 0 and cleared["run"]["action"]["id"] != action["id"]
    again = cmd(table, "clear", action_id=action["id"])
    assert again["run"]["action"]["id"] == cleared["run"]["action"]["id"]
    table.now += SEC
    table.press(MAC_B, 6)
    assert st(table)["run"]["feedback"]["bars"] == {"6": 1}


def test_clear_needs_an_action_page(table):
    play.start_run(table.conn, table.registry, table.sid, "test-clicker", table.now)
    with pytest.raises(play.Conflict):
        play.command(table.conn, table.registry, table.sid, "clear", table.now, action_id="x")


def test_numbers_of_two_digits_with_long_press_and_invalid_numbers(table):
    go_to_action(table)

    def tap(mac, btn, at, long=False):
        table.press(mac, btn, at_s=at, ev=None)
        table.press(mac, btn, at_s=at + (0.8 if long else 0.1), ev="up")

    base = table.now / SEC
    table.now += 5 * SEC
    tap(MAC_A, 1, base + 1)
    tap(MAC_A, 2, base + 1.4, long=True)         # "12": the long press ends the number
    s = st(table)
    assert s["participants"][0]["choice"] == {"digits": "12", "final": True}
    assert s["run"]["feedback"]["bars"] == {"12": 1}

    table.now += 5 * SEC
    t3 = table.now / SEC
    tap(MAC_A, 1, t3 - 4)
    tap(MAC_A, 2, t3 - 3.6)
    tap(MAC_A, 3, t3 - 3.2, long=True)           # "123" is more than the game allows: "12" stays
    assert st(table)["participants"][0]["choice"]["digits"] == "12"


def test_late_event_inside_the_action_changes_the_result(table):
    go_to_action(table)
    table.now += 3 * SEC
    start = table.now / SEC
    table.press(MAC_A, 4, at_s=start + 1)
    table.now += 3 * SEC
    assert st(table)["participants"][0]["choice"]["digits"] == "4"
    table.press(MAC_A, 6, at_s=start + 2)        # arrives late, but was pressed after the 4
    assert st(table)["participants"][0]["choice"]["digits"] == "6"


def test_game_with_a_time_limit(tmp_path):
    games = tmp_path / "games" / "timed"
    games.mkdir(parents=True)
    (games / "manifest.json").write_text(json.dumps({"id": "timed", "name": "Snel", "digits": 1}))
    (games / "game.py").write_text(
        "def pages(ctx):\n"
        "    return [{'kind': 'action', 'instruction': 'Snel!', 'duration_sec': 10}, {'kind': 'result'}]\n")
    env = Env(tmp_path)
    env.clock(0)
    env.hello(MAC_A)
    s = sessions.create_session(env.conn, "Q", env.now)
    anna = sessions.add_participant(env.conn, s["id"], "Anna", env.now)
    sessions.assign_clicker(env.conn, anna["id"], MAC_A, env.now)
    reg = GameRegistry(tmp_path / "games")
    play.start_run(env.conn, reg, s["id"], "timed", env.now)            # page 0 is an action: it starts at once
    start = env.now / SEC

    def state():
        return play.state(env.conn, reg, s["id"], env.now)

    env.now += 4 * SEC
    env.press(MAC_A, 3, at_s=start + 3)
    run = state()["run"]
    assert run["action"]["duration_sec"] == 10 and round(run["action"]["remaining_sec"]) == 6
    env.now += 7 * SEC                                                  # the time is over
    env.press(MAC_A, 5, at_s=start + 11)                                # too late
    after = state()
    assert after["run"]["action"]["ended"] and after["run"]["action"]["remaining_sec"] == 0
    assert after["participants"][0]["choice"]["digits"] == "3"
    # the default feedback (one bar per chosen number) is used when the game has no feedback()
    assert after["run"]["feedback"]["bars"] == {"3": 1}


def test_stopped_participant_and_clickers_without_owner_do_not_count(table):
    go_to_action(table)
    sessions.update_participant(table.conn, table.bram["id"], table.now, status="stopped")
    table.now += SEC
    table.press(MAC_B, 2)
    s = st(table)
    assert [p["name"] for p in s["participants"]] == ["Anna"]
    assert s["counts"] == {"active": 1, "with_clicker": 1, "chosen": 0}


# ---- API and WebSocket ----------------------------------------------------------------------------------

def test_api_and_live_websocket(tmp_path):
    app = create_app(tmp_path / "s.sqlite", durable=False, web_dir=None)
    with TestClient(app) as client:
        assert {g["id"] for g in client.get("/api/games").json()} == {"quiz:voorbeeld", "test-clicker"}
        sid = client.post("/api/sessions", json={"name": "Live"}).json()["id"]
        anna = client.post(f"/api/sessions/{sid}/participants", json={"name": "Anna"}).json()
        with client.websocket_connect("/ws/bridge") as bridge:
            bridge.send_json({"t": "hello_bridge", "bridge_id": "b"})
            bridge.receive_json()
            bridge.send_json({"t": "line", "qseq": 1, "line": {"t": "hello", "mboot": 1, "id": 1, "mac": MAC_A, "boot": 1, "fw": 2}})
            bridge.receive_json()
            assert client.put(f"/api/participants/{anna['id']}/clicker", json={"mac": MAC_A}).status_code == 200
            bridge.receive_json()                                          # the LED command

            with client.websocket_connect(f"/ws/session/{sid}") as screen:
                first = screen.receive_json()
                assert first["run"] is None and first["session"]["name"] == "Live"

                started = client.post(f"/api/sessions/{sid}/run", json={"game_id": "test-clicker"})
                assert started.status_code == 201 and started.json()["run"]["page"]["kind"] == "intro"
                update = screen.receive_json()
                while update["run"] is None:                              # skip refreshes from before the start
                    update = screen.receive_json()
                assert update["run"]["game"]["id"] == "test-clicker"

                bridge.send_json({"t": "line", "qseq": 2, "line": {"t": "press", "mboot": 1, "id": 2, "mac": MAC_A, "boot": 1,
                                                                  "seq": 0, "btn": 5, "ts": 5_000_000, "stale": 0, "fw": 2}})
                bridge.receive_json()
                seen = None
                for _ in range(30):
                    msg = screen.receive_json()
                    if msg["last_presses"] or msg["participants"][0]["choice"]:
                        seen = msg
                        break
                # the clock has no samples, so the press is placed by its arrival time: it is "now"
                assert seen and seen["last_presses"][0]["participant"] == "Anna" and seen["last_presses"][0]["digits"] == "5"

            r = client.post(f"/api/sessions/{sid}/run/command", json={"cmd": "next", "page": 0})
            assert r.status_code == 200 and r.json()["run"]["page_index"] == 1
            assert client.post(f"/api/sessions/{sid}/run/command", json={"cmd": "fly"}).status_code == 422
            assert client.post(f"/api/sessions/nope/run", json={"game_id": "test-clicker"}).status_code == 404

        with pytest.raises(Exception):
            with client.websocket_connect("/ws/session/nope"):
                pass


# ---- the quiz -------------------------------------------------------------------------------------------

def to_page(env, index):
    run = st(env)["run"]
    while run["page_index"] < index:
        run = cmd(env, "next", page=run["page_index"])["run"]
    return run


def test_quiz_scores_reveals_and_never_leaks_the_answer(table):
    play.start_run(table.conn, table.registry, table.sid, "quiz:voorbeeld", table.now)
    run = to_page(table, 2)                                         # question 1: Amsterdam is option 2
    assert run["page"]["kind"] == "action" and run["page"]["options"][1] == "Amsterdam"
    assert not any(k.startswith("_") for k in run["page"])          # the answer is not in the state
    assert "answer" not in json.dumps(st(table))                    # ... anywhere in it

    table.now += SEC
    table.press(MAC_A, 2)
    table.now += SEC
    table.press(MAC_B, 3)
    table.now += SEC
    s = st(table)
    assert s["run"]["feedback"] == {}                               # no bars before the reveal
    assert s["counts"]["chosen"] == 2
    assert [r["points"] for r in s["standings"]] == [0, 0]          # the open question is not counted yet

    reveal = cmd(table, "next", page=2)
    assert reveal["run"]["page"]["answer"] == 2 and "Amsterdam" in reveal["run"]["page"]["text"]
    assert reveal["run"]["feedback"]["bars"] == {"1": 0, "2": 1, "3": 1, "4": 0}
    assert reveal["run"]["feedback"]["highlight"] == "2"
    assert [(r["name"], r["points"]) for r in reveal["standings"]] == [("Anna", 1), ("Bram", 0)]

    # question 2 (the spider, option 2): Bram is right, Anna changes her mind to the right one too
    cmd(table, "next", page=3)
    table.now += SEC
    table.press(MAC_A, 1)
    table.now += SEC
    table.press(MAC_A, 2)
    table.now += SEC
    table.press(MAC_B, 2)
    table.now += SEC
    cmd(table, "next", page=4)
    assert [(r["name"], r["points"]) for r in st(table)["standings"]] == [("Anna", 2), ("Bram", 1)]

    final = to_page(table, st(table)["run"]["page_count"] - 1)
    assert final["page"]["kind"] == "result"
    assert [(r["name"], r["points"]) for r in st(table)["standings"]] == [("Anna", 2), ("Bram", 1)]


def test_quiz_ranking_ties_and_people_who_never_answered(table):
    play.start_run(table.conn, table.registry, table.sid, "quiz:voorbeeld", table.now)
    to_page(table, 2)
    table.now += SEC
    table.press(MAC_B, 2)
    table.now += SEC
    cmd(table, "next", page=2)
    # Anna did not answer: she scores nothing but still appears in the standing
    assert [(r["name"], r["points"]) for r in st(table)["standings"]] == [("Bram", 1), ("Anna", 0)]


def test_quiz_choice_outside_the_options_is_wrong_and_counts_no_bar(table):
    play.start_run(table.conn, table.registry, table.sid, "quiz:voorbeeld", table.now)
    to_page(table, 4)                                               # question 2 has three options
    table.now += SEC
    table.press(MAC_A, 6)
    table.now += SEC
    reveal = cmd(table, "next", page=4)
    assert sum(reveal["run"]["feedback"]["bars"].values()) == 0
    assert [(r["name"], r["points"]) for r in reveal["standings"]] == [("Anna", 0), ("Bram", 0)]
