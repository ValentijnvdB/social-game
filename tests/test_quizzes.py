"""Quizzes made on the website: storing, checking, pictures and playing them."""

import json

import pytest
from starlette.testclient import TestClient

from clicker_server import play, quizzes, sessions
from clicker_server.app import create_app
from clicker_server.games import GameRegistry
from helpers import SEC, Env

MAC_A = "AA:00:00:00:00:01"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 20


def question(text="Hoeveel?", options=("Een", "Twee"), answer=2, **extra):
    return {"text": text, "options": list(options), "answer": answer, **extra}


@pytest.fixture
def env(tmp_path):
    env = Env(tmp_path)
    env.clock(0)
    env.hello(MAC_A)
    env.registry = GameRegistry()
    s = sessions.create_session(env.conn, "Avond", env.now)
    anna = sessions.add_participant(env.conn, s["id"], "Anna", env.now)
    sessions.assign_clicker(env.conn, anna["id"], MAC_A, env.now)
    env.sid = s["id"]
    return env


def st(env):
    return play.state(env.conn, env.registry, env.sid, env.now)


def next_page(env):
    play.command(env.conn, env.registry, env.sid, "next", env.now, page=st(env)["run"]["page_index"])
    return st(env)["run"]


# ---- storing and checking ---------------------------------------------------------------------------

def test_the_example_quiz_is_there(env):
    assert [(q["id"], q["title"], q["question_count"]) for q in quizzes.list_quizzes(env.conn)] == [("voorbeeld", "Voorbeeldquiz", 4)]


def test_create_update_delete(env):
    q = quizzes.create_quiz(env.conn, " Dieren ", 15, [question(seconds=None)], env.now)
    assert q["title"] == "Dieren" and q["default_seconds"] == 15
    assert q["questions"] == [{"text": "Hoeveel?", "options": ["Een", "Twee"], "answer": 2, "seconds": None, "image": None}]
    q = quizzes.update_quiz(env.conn, q["id"], "Dieren", None, [question(), question("Welke?", ("A", "B", "C"), 3, seconds=0)], env.now)
    assert len(q["questions"]) == 2 and q["questions"][1]["seconds"] == 0
    quizzes.delete_quiz(env.conn, q["id"])
    with pytest.raises(quizzes.NotFound):
        quizzes.get_quiz(env.conn, q["id"])


@pytest.mark.parametrize("title,questions,message", [
    ("", [question()], "no title"),
    ("Q", [], "no questions"),
    ("Q", [question(text=" ")], "question 1: the question is empty"),
    ("Q", [question(), question(options=("Een",), answer=1)], "question 2: needs 2 to 6 answers"),
    ("Q", [question(options=list("1234567"), answer=1)], "needs 2 to 6 answers"),
    ("Q", [question(options=("Een", ""))], "an answer is empty"),
    ("Q", [question(answer=3)], "the right answer"),
    ("Q", [question(seconds=-1)], "seconds"),
    ("Q", [question(image="nope")], "unknown picture"),
])
def test_bad_quizzes_are_refused(env, title, questions, message):
    with pytest.raises(ValueError, match=message):
        quizzes.create_quiz(env.conn, title, None, questions, env.now)


def test_pictures(env):
    iid = quizzes.add_image(env.conn, "image/png", PNG, env.now)
    assert quizzes.get_image(env.conn, iid) == ("image/png", PNG)
    q = quizzes.create_quiz(env.conn, "Met plaatje", None, [question(image=iid)], env.now)
    assert q["questions"][0]["image"] == iid
    with pytest.raises(ValueError, match="PNG, JPEG"):
        quizzes.add_image(env.conn, "image/svg+xml", b"<svg/>", env.now)
    with pytest.raises(ValueError, match="5 MB"):
        quizzes.add_image(env.conn, "image/jpeg", b"x" * (quizzes.MAX_IMAGE_BYTES + 1), env.now)


# ---- playing --------------------------------------------------------------------------------------------

def test_a_quiz_plays_with_its_times_and_pictures(env):
    iid = quizzes.add_image(env.conn, "image/png", PNG, env.now)
    q = quizzes.create_quiz(env.conn, "Eigen quiz", 20, [
        question("Eerste", image=iid),                 # the default time of the quiz
        question("Tweede", seconds=45),                # its own time
        question("Derde", seconds=0),                  # no time limit
    ], env.now)
    play.start_run(env.conn, env.registry, env.sid, "quiz:" + q["id"], env.now)
    run = st(env)["run"]
    assert run["game"]["name"] == "Eigen quiz" and run["page"]["title"] == "Eigen quiz"
    next_page(env)
    first = next_page(env)
    assert first["page"]["instruction"] == "Eerste" and first["page"]["duration_sec"] == 20 and first["page"]["image"] == iid
    assert first["action"]["remaining_sec"] == 20
    reveal = next_page(env)
    assert reveal["page"]["image"] == iid and reveal["page"]["answer"] == 2
    assert next_page(env)["page"]["duration_sec"] == 45
    next_page(env)
    third = next_page(env)
    assert third["page"]["duration_sec"] is None and third["action"]["remaining_sec"] is None


def test_editing_or_deleting_a_quiz_does_not_change_a_game_that_plays(env):
    q = quizzes.create_quiz(env.conn, "Eerst", None, [question("Oud", answer=2)], env.now)
    play.start_run(env.conn, env.registry, env.sid, "quiz:" + q["id"], env.now)
    next_page(env)
    next_page(env)
    env.now += SEC
    env.press(MAC_A, 2)
    env.now += SEC
    quizzes.update_quiz(env.conn, q["id"], "Later", None, [question("Nieuw", answer=1), question()], env.now)
    quizzes.delete_quiz(env.conn, q["id"])
    s = st(env)
    assert s["run"]["page"]["instruction"] == "Oud" and s["run"]["page_count"] == 5
    next_page(env)
    assert [r["points"] for r in st(env)["standings"]] == [1]


def test_the_quiz_game_itself_cannot_start_without_a_quiz(env):
    with pytest.raises(play.NotFound):
        play.start_run(env.conn, env.registry, env.sid, "quiz", env.now)
    with pytest.raises(play.NotFound):
        play.start_run(env.conn, env.registry, env.sid, "quiz:nope", env.now)


# ---- API --------------------------------------------------------------------------------------------------

def test_quiz_api(tmp_path):
    app = create_app(tmp_path / "s.sqlite", durable=False, web_dir=None)
    with TestClient(app) as client:
        r = client.post("/api/images", content=PNG, headers={"content-type": "image/png"})
        assert r.status_code == 201
        iid = r.json()["id"]
        img = client.get(f"/api/images/{iid}")
        assert img.content == PNG and img.headers["content-type"] == "image/png"
        assert client.post("/api/images", content=b"<svg/>", headers={"content-type": "image/svg+xml"}).status_code == 422
        assert client.get("/api/images/nope").status_code == 404

        body = {"title": "API", "default_seconds": 10, "questions": [question(image=iid, seconds=None)]}
        q = client.post("/api/quizzes", json=body).json()
        assert q["questions"][0]["image"] == iid and q["default_seconds"] == 10
        body["title"] = "API 2"
        assert client.put(f"/api/quizzes/{q['id']}", json=body).json()["title"] == "API 2"
        assert client.post("/api/quizzes", json={**body, "questions": []}).status_code == 422

        games = {g["id"]: g for g in client.get("/api/games").json()}
        assert games["quiz:" + q["id"]]["name"] == "API 2" and games["quiz:" + q["id"]]["description"] == "Quiz met 1 vraag."
        assert "quiz" not in games

        sid = client.post("/api/sessions", json={"name": "S"}).json()["id"]
        state = client.post(f"/api/sessions/{sid}/run", json={"game_id": "quiz:" + q["id"]}).json()
        assert state["run"]["game"]["name"] == "API 2"
        assert "answer" not in json.dumps(state)

        assert client.delete(f"/api/quizzes/{q['id']}").status_code == 204
        assert client.get(f"/api/quizzes/{q['id']}").status_code == 404
        assert client.delete(f"/api/quizzes/{q['id']}").status_code == 404
