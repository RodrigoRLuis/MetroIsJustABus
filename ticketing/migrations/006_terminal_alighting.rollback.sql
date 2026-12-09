ALTER TABLE trip_occupancy_observations DROP CONSTRAINT terminal_is_empty, DROP COLUMN is_terminal;
DROP TRIGGER trip_terminal_at_on_snapshot ON trip_read_model;
DROP FUNCTION maintain_trip_terminal_at();
ALTER TABLE trip_read_model DROP COLUMN terminal_at;
