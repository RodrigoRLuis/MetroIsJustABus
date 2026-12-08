-- Template trips are departures (TD-001 of add-schedules-and-trips). Additive for the previous release,
-- which never writes schedule_trips, so NOT NULL needs no default or backfill.

-- Minutes after the service day's local midnight in Europe/Lisbon, 00:00 to 23:59. A stop's local time is
-- departure_minutes plus its line_stops.travel_minutes (at most 1440), so at most 47:59, the bound of
-- trip_stop_times.local_minutes in 006.
ALTER TABLE schedule_trips
    ADD COLUMN departure_minutes INTEGER NOT NULL,
    ADD CONSTRAINT schedule_trips_departure_minutes_check CHECK (departure_minutes BETWEEN 0 AND 1439);

-- Revises the comment on trip_stop_times in 006, which cannot be edited: a trip's stop sequence,
-- local_minutes and scheduled_at are recomputed from its departure and its line's current stops and
-- travel times only while its first stop's expected_at is after now, and are fixed once it has started.
--
-- Retired: schedule_stops, schedule_trip_stop_times and schedules.outdated are no longer written or read.
-- Stop times are computed, never copied. They are dropped in a later release, so that this migration stays
-- compatible with the previous one.
