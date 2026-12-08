-- Dropping travel_minutes would discard travel times that cannot be recovered, and applying 008
-- again would then fail on NOT NULL. Refuse while any line has a stop sequence; the recovery path
-- keeps 008 applied (design, Migration Plan of add-network-management).
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM line_stops) THEN
        RAISE EXCEPTION 'line_stops holds travel times: 008_network_rules is not rolled back';
    END IF;
END
$$;

ALTER TABLE line_stops
    DROP CONSTRAINT line_stops_travel_minutes_check,
    DROP COLUMN travel_minutes;

ALTER TABLE stops
    ALTER COLUMN longitude DROP NOT NULL,
    ALTER COLUMN latitude DROP NOT NULL,
    DROP CONSTRAINT stops_name_trimmed_check;

ALTER TABLE lines
    DROP CONSTRAINT lines_name_trimmed_check,
    DROP CONSTRAINT lines_code_trimmed_check;

DROP INDEX lines_code_lower_key;
