-- depends: 005_validation_submitted_at

ALTER TABLE trip_read_model ADD COLUMN terminal_at TIMESTAMPTZ;

CREATE FUNCTION maintain_trip_terminal_at() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    expected TEXT;
BEGIN
    NEW.terminal_at := NULL;
    IF NEW.payload->>'status' = 'scheduled'
       AND jsonb_typeof(NEW.payload->'stops') = 'array' THEN
        SELECT stop->>'expected_at' INTO expected
        FROM jsonb_array_elements(NEW.payload->'stops') WITH ORDINALITY AS entries(stop, ordinal)
        WHERE stop->>'not_served' = 'false'
           OR (stop->>'not_served' = 'true'
               AND jsonb_typeof(stop->'alternative_stop_id') = 'string')
        ORDER BY ordinal DESC
        LIMIT 1;
        IF expected ~ '[Tt].*([Zz]|[+-][0-9]{2}:[0-9]{2})$'
           AND pg_input_is_valid(expected, 'timestamp with time zone') THEN
            NEW.terminal_at := expected::TIMESTAMPTZ;
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trip_terminal_at_on_snapshot
BEFORE INSERT OR UPDATE OF payload ON trip_read_model
FOR EACH ROW EXECUTE FUNCTION maintain_trip_terminal_at();

UPDATE trip_read_model SET payload = payload WHERE payload->>'status' = 'scheduled';

CREATE INDEX trip_read_model_terminal_idx ON trip_read_model (terminal_at, trip_id)
    WHERE terminal_at IS NOT NULL;

ALTER TABLE trip_occupancy_observations
    ADD COLUMN is_terminal BOOLEAN NOT NULL DEFAULT FALSE,
    ADD CONSTRAINT terminal_is_empty
        CHECK (NOT is_terminal OR (occupancy = 0 AND validation_id IS NULL));

CREATE UNIQUE INDEX one_terminal_observation_per_trip
    ON trip_occupancy_observations (trip_id) WHERE is_terminal;
