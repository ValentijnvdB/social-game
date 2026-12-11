-- Quizzes that leaders make on the website, and the pictures in their questions.
-- A quiz is not tied to a session. When a quiz starts, the run keeps a copy of it (runs.content),
-- so editing or deleting the quiz never changes a game that is playing or was played.

CREATE TABLE quizzes (
    id              TEXT PRIMARY KEY,
    title           TEXT NOT NULL,
    default_seconds REAL,                       -- time limit for questions without their own; NULL = none
    questions       TEXT NOT NULL,              -- JSON list of {text, options, answer, seconds, image}
    created_us      INTEGER NOT NULL,
    updated_us      INTEGER NOT NULL
);

-- Pictures are never changed. They are kept when a quiz is deleted: copies and played runs may use them.
CREATE TABLE images (
    id          TEXT PRIMARY KEY,
    mime        TEXT NOT NULL,
    data        BLOB NOT NULL,
    created_us  INTEGER NOT NULL
);

ALTER TABLE runs ADD COLUMN content TEXT;      -- JSON copy of the quiz (or other content) the run plays

-- The questions that came with the first version of the quiz game, as an example.
INSERT INTO quizzes (id, title, default_seconds, questions, created_us, updated_us)
VALUES ('voorbeeld', 'Voorbeeldquiz', NULL, '[{"text": "Wat is de hoofdstad van Nederland?", "options": ["Rotterdam", "Amsterdam", "Den Haag", "Utrecht"], "answer": 2, "seconds": null, "image": null}, {"text": "Hoeveel poten heeft een spin?", "options": ["Zes", "Acht", "Tien"], "answer": 2, "seconds": null, "image": null}, {"text": "Welke kleur krijg je door blauw en geel te mengen?", "options": ["Groen", "Oranje", "Paars", "Bruin"], "answer": 1, "seconds": null, "image": null}, {"text": "In welk jaar begon de eerste Top 2000 op de radio?", "options": ["1989", "1999", "2009"], "answer": 2, "seconds": 30, "image": null}]', 0, 0);
