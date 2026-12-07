-- Network consistency rules of add-network-management (TD-005, TD-006, TD-008). Additive for the
-- previous release, which never writes stops, lines or line_stops, so nothing needs a backfill.

-- Line codes are stored as entered ("15E") but unique regardless of case. lines_code_key of 004 stays:
-- it rejects nothing this index allows, and dropping it would be a removal for a later release.
CREATE UNIQUE INDEX lines_code_lower_key ON lines (lower(code));

-- Core trims input before writing; these stop any other writer from storing surrounding spaces.
ALTER TABLE lines
    ADD CONSTRAINT lines_code_trimmed_check CHECK (code = btrim(code)),
    ADD CONSTRAINT lines_name_trimmed_check CHECK (name = btrim(name));

-- Every stop has a position for the staff and passenger screens.
ALTER TABLE stops
    ADD CONSTRAINT stops_name_trimmed_check CHECK (name = btrim(name)),
    ALTER COLUMN latitude SET NOT NULL,
    ALTER COLUMN longitude SET NOT NULL;

-- Minutes from the line's first stop (TD-008). That they never decrease along a sequence spans rows,
-- so core's service enforces it under the line's row lock. At most 1440 (24 h): with departures at
-- 00:00-23:59 (FEAT-CORE-04), departure plus travel time never exceeds 47:59, the bound of
-- trip_stop_times.local_minutes in 006.
ALTER TABLE line_stops
    ADD COLUMN travel_minutes INTEGER NOT NULL,
    ADD CONSTRAINT line_stops_travel_minutes_check CHECK (travel_minutes BETWEEN 0 AND 1440);
