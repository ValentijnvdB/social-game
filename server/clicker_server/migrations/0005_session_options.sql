-- Session options the leader can change while the session runs.
-- hide_presses: 1 = the screen does not show who pressed what while a question is open.
ALTER TABLE sessions ADD COLUMN hide_presses INTEGER NOT NULL DEFAULT 0;
