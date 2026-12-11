-- Restoring the 90-day check would fail on, or force discarding, a schedule that spans more than 90 days.
-- Refuse while one exists, changing nothing; withdraw and shorten such schedules by hand first (design,
-- TD-009 of add-rolling-trip-generation).
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM schedules WHERE valid_to - valid_from >= 90) THEN
        RAISE EXCEPTION 'schedules spans more than 90 days: 013_schedule_window_year is not rolled back';
    END IF;
END
$$;

ALTER TABLE schedules
    DROP CONSTRAINT schedules_window_check,
    ADD CONSTRAINT schedules_window_check CHECK (valid_to >= valid_from AND valid_to - valid_from < 90);
