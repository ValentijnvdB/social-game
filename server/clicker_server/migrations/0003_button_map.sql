-- Per clicker: which logical button each physical button counts as (JSON array of 6 numbers,
-- index 0 is physical button 1). NULL means "as reported", so nothing changes for normal clickers.
-- The events table keeps the raw button; the map is applied when events are read.
ALTER TABLE clickers ADD COLUMN button_map TEXT;
