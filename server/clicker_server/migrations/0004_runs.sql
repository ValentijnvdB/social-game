-- A game being played in a session ("run") and its actions (the windows in which choices count).
-- All state is here, not in memory (decision B11): a restart or a switch to the reserve loses nothing.

CREATE TABLE runs (
    id          TEXT PRIMARY KEY,
    session_id  TEXT NOT NULL REFERENCES sessions (id),
    game_id     TEXT NOT NULL,
    page_index  INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL DEFAULT 'playing' CHECK (status IN ('playing', 'ended')),
    started_us  INTEGER NOT NULL,
    ended_us    INTEGER
);
-- At most one game plays in a session at a time.
CREATE UNIQUE INDEX one_playing_run_per_session ON runs (session_id) WHERE status = 'playing';

-- An action starts when its page is shown, or when the leader clears the choices.
-- Choices are the last number of each participant inside [start_us, end_us] (server clock).
CREATE TABLE actions (
    id          TEXT PRIMARY KEY,
    run_id      TEXT NOT NULL REFERENCES runs (id),
    page_index  INTEGER NOT NULL,
    start_us    INTEGER NOT NULL,
    end_us      INTEGER
);
CREATE INDEX actions_by_run ON actions (run_id, start_us);
