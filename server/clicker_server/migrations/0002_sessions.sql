-- Sessions, participants, clicker assignments and pairing codes (decisions B4, B5, B20, B23).
-- No accounts yet: sessions have no owner. A participant belongs to exactly one session.

CREATE TABLE sessions (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    created_us  INTEGER NOT NULL
);

CREATE TABLE participants (
    id          TEXT PRIMARY KEY,
    session_id  TEXT NOT NULL REFERENCES sessions (id),
    name        TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'stopped')),
    created_us  INTEGER NOT NULL
);
CREATE INDEX participants_by_session ON participants (session_id);

-- Which clicker a participant had, and when. to_us IS NULL means "still has it".
CREATE TABLE clicker_assignments (
    id             TEXT PRIMARY KEY,
    participant_id TEXT NOT NULL REFERENCES participants (id),
    clicker_mac    TEXT NOT NULL,
    from_us        INTEGER NOT NULL,
    to_us          INTEGER
);
-- A clicker belongs to at most one participant at a time, and a participant has at most one clicker.
CREATE UNIQUE INDEX one_open_assignment_per_clicker ON clicker_assignments (clicker_mac) WHERE to_us IS NULL;
CREATE UNIQUE INDEX one_open_assignment_per_participant ON clicker_assignments (participant_id) WHERE to_us IS NULL;

-- An open code is shown to the session leader; the participant types it on a clicker.
CREATE TABLE pairing_codes (
    id             TEXT PRIMARY KEY,
    code           TEXT NOT NULL,
    participant_id TEXT NOT NULL REFERENCES participants (id),
    expires_us     INTEGER NOT NULL,
    claimed_us     INTEGER,                    -- set when used
    cancelled      INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX pairing_codes_open ON pairing_codes (code) WHERE claimed_us IS NULL AND cancelled = 0;
