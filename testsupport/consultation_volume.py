"""The nominal volume of NFR-PRF-01 as one set-based SQL script (TD-010 of
add-passenger-consultation).

One definition of "nominal" for both uses: the query-plan test executes the script through psycopg,
and `make test-performance` pipes it into the compose database with psql. It writes as the owner and
bypasses the trip planner, because it sets up volume, not behaviour:

- 400 stops and 20 active lines of 25 stops each. Line n serves stops 20n to 20n + 24 (wrapping at
  400), so neighbouring lines share five interchange stops. Stops are 2 minutes apart.
- Per line, one published schedule of 90 days, every day, with 55 departures from 05:00 every 20
  minutes; its 99,000 trips and their 2,475,000 stop times. About 1% of the trips are cancelled or
  withdrawn, so the status filters have something to skip.
- 40 disruptions over lines, stops and trips: delays, cancellations and diversions, a quarter each
  planned, active, resolved and withdrawn, relative to the start date.

Stop instants use PostgreSQL's `AT TIME ZONE 'Europe/Lisbon'`, which differs from core's gap rule
for one hour a year (TD-006 of add-core-schema-and-contracts); timing does not depend on it. The
script refuses to run when `lines` holds rows, so a second run cannot double the volume.

    python -m testsupport.consultation_volume --start 2026-12-08
"""

import argparse
from datetime import date

LINES, STOPS_PER_LINE, STOPS = 20, 25, 400
# Each line starts this many stops after the previous one: 25 - 20 = 5 stops shared with the next.
STRIDE = STOPS // LINES
DAYS, DEPARTURES, FIRST_DEPARTURE, HEADWAY = 90, 55, 5 * 60, 20
STOP_SPACING_MINUTES = 2
DISRUPTIONS = 40
EXPECTED_TRIPS = LINES * DAYS * DEPARTURES
EXPECTED_STOP_TIMES = EXPECTED_TRIPS * STOPS_PER_LINE
REFUSAL = "The database already holds lines: nominal volume is seeded into an empty network only."

# The refusal runs before the transaction opens, so a refused run leaves no transaction behind.
SCRIPT = """
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM lines) THEN
        RAISE EXCEPTION '{refusal}';
    END IF;
END $$;

BEGIN;

CREATE TEMP TABLE nominal_stops ON COMMIT DROP AS
    SELECT n, gen_random_uuid() AS id FROM generate_series(0, {stops} - 1) AS n;
INSERT INTO stops (id, name, latitude, longitude)
    SELECT id, format('Nominal stop %s', lpad(n::text, 3, '0')),
           38.70 + n * 0.0002, -9.10 - n * 0.0002
    FROM nominal_stops;

CREATE TEMP TABLE nominal_lines ON COMMIT DROP AS
    SELECT n, gen_random_uuid() AS id FROM generate_series(0, {lines} - 1) AS n;
INSERT INTO lines (id, code, name)
    SELECT id, format('N%s', n + 1), format('Nominal line %s', n + 1) FROM nominal_lines;
INSERT INTO line_stops (line_id, sequence, stop_id, travel_minutes)
    SELECT l.id, k + 1, s.id, k * {spacing}
    FROM nominal_lines l
    CROSS JOIN generate_series(0, {stops_per_line} - 1) AS k
    JOIN nominal_stops s ON s.n = ({stride} * l.n + k) % {stops};

CREATE TEMP TABLE nominal_schedules ON COMMIT DROP AS
    SELECT n, id AS line_id, gen_random_uuid() AS id FROM nominal_lines;
INSERT INTO schedules (id, line_id, name, status, days_of_week, valid_from, valid_to, priority)
    SELECT id, line_id, 'Nominal every day', 'published', ARRAY[1, 2, 3, 4, 5, 6, 7],
           DATE '{start}', DATE '{start}' + {days} - 1, 0
    FROM nominal_schedules;

CREATE TEMP TABLE nominal_templates ON COMMIT DROP AS
    SELECT s.n, s.line_id, s.id AS schedule_id, j, gen_random_uuid() AS id,
           {first_departure} + {headway} * j AS departure_minutes
    FROM nominal_schedules s CROSS JOIN generate_series(0, {departures} - 1) AS j;
INSERT INTO schedule_trips (id, schedule_id, capacity, departure_minutes)
    SELECT id, schedule_id, 80, departure_minutes FROM nominal_templates;

CREATE TEMP TABLE nominal_trips ON COMMIT DROP AS
    SELECT t.n, t.line_id, t.schedule_id, t.id AS schedule_trip_id, t.j, d,
           gen_random_uuid() AS id, DATE '{start}' + d AS service_day, t.departure_minutes,
           CASE WHEN (d * {departures} + t.j + t.n) % 97 = 0 THEN 'cancelled'
                WHEN (d * {departures} + t.j + t.n) % 89 = 0 THEN 'withdrawn'
                ELSE 'scheduled' END AS status
    FROM nominal_templates t CROSS JOIN generate_series(0, {days} - 1) AS d;
INSERT INTO trips (id, schedule_trip_id, schedule_id, line_id, service_day, status, capacity)
    SELECT id, schedule_trip_id, schedule_id, line_id, service_day, status, 80 FROM nominal_trips;
INSERT INTO trip_stop_times (trip_id, sequence, stop_id, local_minutes, scheduled_at, expected_at)
    SELECT trip_id, sequence, stop_id, local_minutes, at, at
    FROM (
        SELECT t.id AS trip_id, ls.sequence, ls.stop_id,
               t.departure_minutes + ls.travel_minutes AS local_minutes,
               (t.service_day + make_interval(mins => t.departure_minutes + ls.travel_minutes))
                   AT TIME ZONE 'Europe/Lisbon' AS at
        FROM nominal_trips t JOIN line_stops ls ON ls.line_id = t.line_id
    ) AS computed;

-- i % 4: 0 planned, 1 active, 2 resolved, 3 withdrawn; i % 3: type.
CREATE TEMP TABLE nominal_disruptions ON COMMIT DROP AS
    SELECT i, gen_random_uuid() AS id, i % {lines} AS n,
           (ARRAY['cancellation', 'diversion', 'delay'])[i % 3 + 1] AS type,
           CASE i % 4
               WHEN 0 THEN (DATE '{start}' + 1 + i % 30) + TIME '06:00'
               WHEN 1 THEN (DATE '{start}' - 1) + TIME '06:00'
               WHEN 2 THEN (DATE '{start}' - 2) + TIME '06:00'
               ELSE (DATE '{start}' + 5) + TIME '06:00'
           END AT TIME ZONE 'Europe/Lisbon' AS starts_at
    FROM generate_series(0, {disruptions} - 1) AS i;
INSERT INTO disruptions (id, type, description, starts_at, ends_at, resolved_at, withdrawn_at,
                         delay_minutes, delay_from_sequence, trips_named)
    SELECT id, type, format('Nominal %s %s', type, i), starts_at,
           CASE WHEN i % 4 = 0 THEN starts_at + INTERVAL '14 hours' END,
           CASE WHEN i % 4 = 2 THEN starts_at + INTERVAL '1 day' END,
           CASE WHEN i % 4 = 3 THEN ((DATE '{start}' - 1) + TIME '00:00')
                                    AT TIME ZONE 'Europe/Lisbon' END,
           CASE WHEN type = 'delay' THEN 5 + i END,
           CASE WHEN type = 'delay' THEN 1 + i % {stops_per_line} END,
           type = 'delay'
    FROM nominal_disruptions;
INSERT INTO disruption_lines (disruption_id, line_id)
    SELECT d.id, l.id FROM nominal_disruptions d JOIN nominal_lines l ON l.n = d.n;
-- A diversion skips its line's tenth stop, with the eleventh as alternative.
INSERT INTO disruption_stops (disruption_id, stop_id, alternative_stop_id)
    SELECT d.id, skipped.stop_id, alternative.stop_id
    FROM nominal_disruptions d
    JOIN nominal_lines l ON l.n = d.n
    JOIN line_stops skipped ON skipped.line_id = l.id AND skipped.sequence = 10
    JOIN line_stops alternative ON alternative.line_id = l.id AND alternative.sequence = 11
    WHERE d.type = 'diversion';
-- Delays name one trip; half the cancellations name one too, the rest are line-wide.
INSERT INTO disruption_trips (disruption_id, trip_id)
    SELECT d.id, t.id
    FROM nominal_disruptions d
    JOIN nominal_trips t ON t.n = d.n AND t.j = d.i % {departures} AND t.d = d.i % 10
    WHERE d.type = 'delay' OR (d.type = 'cancellation' AND d.i % 2 = 0);

COMMIT;

ANALYZE stops, lines, line_stops, schedules, schedule_trips, trips, trip_stop_times, disruptions,
    disruption_lines, disruption_stops, disruption_trips;
"""


def nominal_sql(start: date) -> str:
    """The script for a schedule window starting on `start` (normally today in Lisbon)."""
    return SCRIPT.format(
        start=start.isoformat(),
        refusal=REFUSAL,
        stops=STOPS,
        lines=LINES,
        stops_per_line=STOPS_PER_LINE,
        stride=STRIDE,
        spacing=STOP_SPACING_MINUTES,
        days=DAYS,
        departures=DEPARTURES,
        first_departure=FIRST_DEPARTURE,
        headway=HEADWAY,
        disruptions=DISRUPTIONS,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--start", type=date.fromisoformat, required=True,
                        help="first service day of the schedules, YYYY-MM-DD")
    print(nominal_sql(parser.parse_args().start))


if __name__ == "__main__":
    main()
