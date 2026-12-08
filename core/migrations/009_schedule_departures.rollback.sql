-- Dropping departure_minutes would discard departures that cannot be recovered, and applying 009 again
-- would then fail on NOT NULL. Refuse while any template trip exists; the recovery path keeps 009 applied
-- (design, Migration Plan of add-schedules-and-trips).
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM schedule_trips) THEN
        RAISE EXCEPTION 'schedule_trips holds departures: 009_schedule_departures is not rolled back';
    END IF;
END
$$;

ALTER TABLE schedule_trips
    DROP CONSTRAINT schedule_trips_departure_minutes_check,
    DROP COLUMN departure_minutes;
