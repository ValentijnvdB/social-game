"""Quizzes made on the website, and the pictures in their questions.

Plain functions over the database, like sessions.py. A quiz is played by the `quiz` game: when a
run starts, play.py stores a copy of the quiz in the run (see `content`).
"""

from __future__ import annotations

import json
import sqlite3
import uuid

MIN_OPTIONS = 2
MAX_OPTIONS = 6                     # a clicker has six buttons
IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}   # no SVG: it can carry scripts
MAX_IMAGE_BYTES = 5 * 1024 * 1024


class NotFound(Exception):
    pass


def _uid() -> str:
    return str(uuid.uuid4())


# ---- validation -------------------------------------------------------------------------------

def _seconds(value, where: str) -> float | None:
    """A time limit: None (none or "use the default"), or a number >= 0. 0 means "no limit"."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise ValueError(f"{where}: seconds must be a number of 0 or more")
    return float(value) if value != int(value) else int(value)


def clean(conn: sqlite3.Connection, title: str, default_seconds, questions: list) -> dict:
    """Check a quiz and return it in its stored form. Raises ValueError with what is wrong."""
    title = (title or "").strip()
    if not title:
        raise ValueError("the quiz has no title")
    if not questions:
        raise ValueError("the quiz has no questions")
    out = []
    for n, q in enumerate(questions, start=1):
        where = f"question {n}"
        text = (q.get("text") or "").strip()
        if not text:
            raise ValueError(f"{where}: the question is empty")
        options = [(o or "").strip() for o in q.get("options") or []]
        if not MIN_OPTIONS <= len(options) <= MAX_OPTIONS:
            raise ValueError(f"{where}: needs {MIN_OPTIONS} to {MAX_OPTIONS} answers")
        if not all(options):
            raise ValueError(f"{where}: an answer is empty")
        answer = q.get("answer")
        if isinstance(answer, bool) or not isinstance(answer, int) or not 1 <= answer <= len(options):
            raise ValueError(f"{where}: the right answer must be one of the answers")
        image = q.get("image") or None
        if image is not None and conn.execute("SELECT 1 FROM images WHERE id = ?", (image,)).fetchone() is None:
            raise ValueError(f"{where}: unknown picture")
        out.append({"text": text, "options": options, "answer": answer,
                    "seconds": _seconds(q.get("seconds"), where), "image": image})
    return {"title": title, "default_seconds": _seconds(default_seconds, "default"), "questions": out}


# ---- quizzes ----------------------------------------------------------------------------------

def _view(row: sqlite3.Row) -> dict:
    return {"id": row["id"], "title": row["title"], "default_seconds": row["default_seconds"],
            "questions": json.loads(row["questions"]), "created_us": row["created_us"], "updated_us": row["updated_us"]}


def list_quizzes(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM quizzes ORDER BY title COLLATE NOCASE, created_us").fetchall()
    out = []
    for r in rows:
        q = _view(r)
        q["question_count"] = len(q.pop("questions"))
        out.append(q)
    return out


def get_quiz(conn: sqlite3.Connection, quiz_id: str) -> dict:
    row = conn.execute("SELECT * FROM quizzes WHERE id = ?", (quiz_id,)).fetchone()
    if row is None:
        raise NotFound("quiz")
    return _view(row)


def create_quiz(conn: sqlite3.Connection, title: str, default_seconds, questions: list, now_us: int) -> dict:
    q = clean(conn, title, default_seconds, questions)
    qid = _uid()
    conn.execute("INSERT INTO quizzes (id, title, default_seconds, questions, created_us, updated_us) "
                 "VALUES (?, ?, ?, ?, ?, ?)",
                 (qid, q["title"], q["default_seconds"], json.dumps(q["questions"]), now_us, now_us))
    return get_quiz(conn, qid)


def update_quiz(conn: sqlite3.Connection, quiz_id: str, title: str, default_seconds, questions: list,
                now_us: int) -> dict:
    get_quiz(conn, quiz_id)
    q = clean(conn, title, default_seconds, questions)
    conn.execute("UPDATE quizzes SET title = ?, default_seconds = ?, questions = ?, updated_us = ? WHERE id = ?",
                 (q["title"], q["default_seconds"], json.dumps(q["questions"]), now_us, quiz_id))
    return get_quiz(conn, quiz_id)


def delete_quiz(conn: sqlite3.Connection, quiz_id: str) -> None:
    get_quiz(conn, quiz_id)
    conn.execute("DELETE FROM quizzes WHERE id = ?", (quiz_id,))


def content(quiz: dict) -> dict:
    """What a run keeps of a quiz: enough to play it, even after the quiz is changed or deleted."""
    return {"title": quiz["title"], "default_seconds": quiz["default_seconds"], "questions": quiz["questions"]}


# ---- pictures ---------------------------------------------------------------------------------

def add_image(conn: sqlite3.Connection, mime: str, data: bytes, now_us: int) -> str:
    mime = (mime or "").split(";")[0].strip().lower()
    if mime not in IMAGE_TYPES:
        raise ValueError("the picture must be PNG, JPEG, GIF or WebP")
    if not data:
        raise ValueError("the picture is empty")
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError("the picture is larger than 5 MB")
    iid = _uid()
    conn.execute("INSERT INTO images (id, mime, data, created_us) VALUES (?, ?, ?, ?)", (iid, mime, data, now_us))
    return iid


def get_image(conn: sqlite3.Connection, image_id: str) -> tuple[str, bytes]:
    row = conn.execute("SELECT mime, data FROM images WHERE id = ?", (image_id,)).fetchone()
    if row is None:
        raise NotFound("image")
    return row["mime"], bytes(row["data"])
