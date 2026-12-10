-- Initial schema. All IDs are UUIDs stored as text (decision B6).

CREATE TABLE bridges (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL DEFAULT '',
    first_seen_us INTEGER NOT NULL,
    last_seen_us  INTEGER NOT NULL
);

CREATE TABLE clickers (
    id            TEXT PRIMARY KEY,
    mac           TEXT NOT NULL UNIQUE,
    number        INTEGER,                      -- sticker number
    firmware      INTEGER,
    defective     INTEGER NOT NULL DEFAULT 0,
    battery_mv    INTEGER,
    first_seen_us INTEGER NOT NULL,
    last_seen_us  INTEGER NOT NULL
);

-- One row per button event (press or release). Never deleted during a session.
CREATE TABLE events (
    id           TEXT PRIMARY KEY,
    mac          TEXT NOT NULL,
    boot         INTEGER NOT NULL,              -- clicker boot id
    seq          INTEGER NOT NULL,              -- event number since that boot
    ev           TEXT NOT NULL CHECK (ev IN ('down', 'up')),
    btn          INTEGER NOT NULL CHECK (btn BETWEEN 1 AND 6),
    bridge_id    TEXT NOT NULL,
    mboot        INTEGER NOT NULL,              -- master boot id the timestamp refers to
    ts_master_us INTEGER NOT NULL,              -- time on the master clock
    stale        INTEGER NOT NULL,              -- 1 = clock sync was unsure
    fw           INTEGER,
    received_us  INTEGER NOT NULL,              -- server clock when stored
    UNIQUE (mac, boot, seq)
);
CREATE INDEX events_by_time ON events (bridge_id, mboot, ts_master_us);

-- Samples to map master time to server time (see docs/protocol.md).
CREATE TABLE clock_samples (
    id         TEXT PRIMARY KEY,
    bridge_id  TEXT NOT NULL,
    mboot      INTEGER NOT NULL,
    master_us  INTEGER NOT NULL,
    server_us  INTEGER NOT NULL,
    rtt_us     INTEGER NOT NULL
);
CREATE INDEX clock_samples_lookup ON clock_samples (bridge_id, mboot, master_us);

-- Warnings and lines that could not be processed.
CREATE TABLE diagnostics (
    id         TEXT PRIMARY KEY,
    bridge_id  TEXT NOT NULL,
    kind       TEXT NOT NULL,
    payload    TEXT NOT NULL,
    created_us INTEGER NOT NULL
);
