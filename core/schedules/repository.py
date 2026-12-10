"""Persistence of schedules, template trips and generated trips: SQL only, no business rules.

Locks follow TD-007 of add-schedules-and-trips: publication and withdrawal lock the line FOR NO KEY
UPDATE, then the schedule FOR UPDATE, then the trips they may change. Bulk statements run in
chunks, so that each one stays inside core's statement timeout however many trips a publication or
a line edit touches.
"""

import uuid
from collections.abc import Iterator, Sequence
from datetime import date, datetime
from typing import Any, TypeVar

import psycopg
from psycopg.rows import dict_row

from core.disruptions.model import Disruption
from core.disruptions.repository import DisruptionRepository
from core.network.model import LineStop
from core.schedules.model import PlannedTrip, Schedule, ScheduleConflict, TemplateTrip
from core.trips.repository import TripRepository

SCHEDULE_COLUMNS = (
    "id, line_id, name, status, days_of_week, valid_from, valid_to, priority, updated_at"
)
PLANNED_TRIP = """
    SELECT trips.id, trips.line_id, trips.schedule_id, trips.schedule_trip_id, trips.service_day,
           trips.status, trips.capacity, schedule_trips.departure_minutes,
           first_stop.expected_at AS first_expected_at
    FROM trips
    JOIN schedule_trips ON schedule_trips.id = trips.schedule_trip_id
    LEFT JOIN trip_stop_times first_stop
      ON first_stop.trip_id = trips.id AND first_stop.sequence = 1
"""
CHUNK = 500

T = TypeVar("T")


def chunks(items: Sequence[T]) -> Iterator[Sequence[T]]:
    for start in range(0, len(items), CHUNK):
        yield items[start:start + CHUNK]


def planned_trip(row: dict[str, Any]) -> PlannedTrip:
    return PlannedTrip(
        trip_id=row["id"],
        line_id=row["line_id"],
        schedule_id=row["schedule_id"],
        schedule_trip_id=row["schedule_trip_id"],
        service_day=row["service_day"],
        status=row["status"],
        capacity=row["capacity"],
        departure_minutes=row["departure_minutes"],
        first_expected_at=row["first_expected_at"],
    )


class ScheduleRepository:
    def __init__(self, connection: psycopg.Connection):
        self.connection = connection

    def _rows(self, query: str, params: tuple | dict = ()) -> list[dict[str, Any]]:
        return self.connection.cursor(row_factory=dict_row).execute(query, params).fetchall()

    def _one(self, query: str, params: tuple | dict = ()) -> dict[str, Any] | None:
        rows = self._rows(query, params)
        return rows[0] if rows else None

    # Lines -------------------------------------------------------------------------------------

    def find_line_status(self, line_id: uuid.UUID) -> str | None:
        row = self._one("SELECT status FROM lines WHERE id = %s", (line_id,))
        return row["status"] if row else None

    def lock_line(self, line_id: uuid.UUID) -> str | None:
        """FOR NO KEY UPDATE: waits for line edits and deactivations (FOR UPDATE) and for other
        publications and withdrawals of the line, but not for foreign-key inserts (TD-007)."""
        row = self._one(
            "SELECT status FROM lines WHERE id = %s FOR NO KEY UPDATE", (line_id,)
        )
        return row["status"] if row else None

    def line_status(self, line_id: uuid.UUID) -> str:
        status = self.find_line_status(line_id)
        assert status is not None
        return status

    def line_stops(self, line_id: uuid.UUID) -> list[LineStop]:
        rows = self._rows(
            "SELECT stop_id, travel_minutes FROM line_stops WHERE line_id = %s ORDER BY sequence",
            (line_id,),
        )
        return [LineStop(row["stop_id"], row["travel_minutes"]) for row in rows]

    # Schedules ---------------------------------------------------------------------------------

    def _schedules(self, rows: list[dict[str, Any]]) -> list[Schedule]:
        trips: dict[uuid.UUID, list[TemplateTrip]] = {row["id"]: [] for row in rows}
        if rows:
            for item in self._rows(
                "SELECT id, schedule_id, departure_minutes, capacity FROM schedule_trips"
                " WHERE schedule_id = ANY(%s::uuid[]) ORDER BY departure_minutes, created_at, id",
                (list(trips),),
            ):
                trips[item["schedule_id"]].append(
                    TemplateTrip(item["id"], item["departure_minutes"], item["capacity"])
                )
        return [
            Schedule(
                schedule_id=row["id"],
                line_id=row["line_id"],
                name=row["name"],
                status=row["status"],
                days_of_week=tuple(sorted(row["days_of_week"])),
                valid_from=row["valid_from"],
                valid_to=row["valid_to"],
                priority=row["priority"],
                updated_at=row["updated_at"],
                trips=tuple(trips[row["id"]]),
            )
            for row in rows
        ]

    def insert_schedule(
        self,
        line_id: uuid.UUID,
        name: str,
        days_of_week: list[int],
        valid_from: date,
        valid_to: date,
        priority: int,
        trips: list[tuple[int, int]],
        now: datetime,
    ) -> Schedule:
        row = self._one(
            "INSERT INTO schedules (line_id, name, days_of_week, valid_from, valid_to, priority,"
            " created_at, updated_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (line_id, name, days_of_week, valid_from, valid_to, priority, now, now),
        )
        assert row is not None
        with self.connection.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO schedule_trips (schedule_id, departure_minutes, capacity, created_at)"
                " VALUES (%s, %s, %s, %s)",
                [(row["id"], departure, capacity, now) for departure, capacity in trips],
            )
        schedule = self.find_schedule(row["id"])
        assert schedule is not None
        return schedule

    def find_schedule(self, schedule_id: uuid.UUID) -> Schedule | None:
        rows = self._rows(f"SELECT {SCHEDULE_COLUMNS} FROM schedules WHERE id = %s", (schedule_id,))
        return self._schedules(rows)[0] if rows else None

    def lock_schedule(self, schedule_id: uuid.UUID) -> Schedule | None:
        rows = self._rows(
            f"SELECT {SCHEDULE_COLUMNS} FROM schedules WHERE id = %s FOR UPDATE", (schedule_id,)
        )
        return self._schedules(rows)[0] if rows else None

    def list_schedules(self, line_id: uuid.UUID | None) -> list[Schedule]:
        where = " WHERE line_id = %s" if line_id else ""
        rows = self._rows(
            f"SELECT {SCHEDULE_COLUMNS} FROM schedules{where}"
            " ORDER BY valid_from, priority, name, id",
            (line_id,) if line_id else (),
        )
        return self._schedules(rows)

    def set_status(self, schedule_id: uuid.UUID, status: str, now: datetime) -> Schedule:
        try:
            self.connection.execute(
                "UPDATE schedules SET status = %s, updated_at = %s WHERE id = %s",
                (status, now, schedule_id),
            )
        except psycopg.errors.ExclusionViolation as error:
            raise ScheduleConflict() from error
        schedule = self.find_schedule(schedule_id)
        assert schedule is not None
        return schedule

    def published_schedules(self, line_id: uuid.UUID, first: date, last: date) -> list[Schedule]:
        rows = self._rows(
            f"SELECT {SCHEDULE_COLUMNS} FROM schedules WHERE line_id = %s"
            " AND status = 'published' AND valid_from <= %s AND valid_to >= %s",
            (line_id, last, first),
        )
        return self._schedules(rows)

    def lines_in_window(self, first: date, last: date) -> list[uuid.UUID]:
        """Active lines with a published schedule covering a day of [first, last], by id: the
        queue of the trip-window task (TD-002 of add-rolling-trip-generation)."""
        rows = self._rows(
            "SELECT DISTINCT lines.id FROM lines JOIN schedules ON schedules.line_id = lines.id"
            " WHERE lines.status = 'active' AND schedules.status = 'published'"
            " AND schedules.valid_from <= %s AND schedules.valid_to >= %s ORDER BY lines.id",
            (last, first),
        )
        return [row["id"] for row in rows]

    def lines_with_published_schedules(self) -> list[tuple[uuid.UUID, date]]:
        """Each active line with a published schedule, and the last day such a schedule covers:
        the range of `python -m core.trip_window --through-schedule-end`."""
        rows = self._rows(
            "SELECT lines.id, max(schedules.valid_to) AS last FROM lines"
            " JOIN schedules ON schedules.line_id = lines.id"
            " WHERE lines.status = 'active' AND schedules.status = 'published'"
            " GROUP BY lines.id ORDER BY lines.id"
        )
        return [(row["id"], row["last"]) for row in rows]

    # Trips -------------------------------------------------------------------------------------

    def lock_trips(self, line_id: uuid.UUID, first: date, last: date | None) -> None:
        """The line's trips from `first` (to `last`, if given) FOR UPDATE, before the request
        reads its now (TD-007)."""
        query = "SELECT id FROM trips WHERE line_id = %s AND service_day >= %s"
        params: list[Any] = [line_id, first]
        if last is not None:
            query += " AND service_day <= %s"
            params.append(last)
        self.connection.execute(query + " ORDER BY id FOR UPDATE", params)

    def trips_on_days(self, line_id: uuid.UUID, first: date, last: date) -> list[PlannedTrip]:
        # Locked again, so the planner never builds a snapshot from an unlocked read (TD-007).
        rows = self._rows(
            PLANNED_TRIP + " WHERE trips.line_id = %s AND trips.service_day BETWEEN %s AND %s"
            " FOR UPDATE OF trips",
            (line_id, first, last),
        )
        return [planned_trip(row) for row in rows]

    def trip_keys(
        self, line_id: uuid.UUID, first: date, last: date
    ) -> list[tuple[uuid.UUID, date]]:
        # A read for the projected list: no lock, so it never waits for nor holds back a writer.
        rows = self._rows(
            "SELECT schedule_trip_id, service_day FROM trips"
            " WHERE line_id = %s AND service_day BETWEEN %s AND %s",
            (line_id, first, last),
        )
        return [(row["schedule_trip_id"], row["service_day"]) for row in rows]

    def find_trips(self, trip_ids: Sequence[uuid.UUID]) -> list[PlannedTrip]:
        rows = self._rows(
            PLANNED_TRIP + " WHERE trips.id = ANY(%s::uuid[]) ORDER BY trips.id",
            (sorted(set(trip_ids)),),
        )
        return [planned_trip(row) for row in rows]

    def trips_between(
        self, line_ids: Sequence[uuid.UUID], start: datetime, end: datetime | None
    ) -> list[PlannedTrip]:
        """Trips of the lines, not withdrawn, with a stop scheduled in [start, end): every trip a
        line cancellation or a diversion can cover (add-disruption-management, TD-002)."""
        rows = self._rows(
            PLANNED_TRIP + " WHERE trips.line_id = ANY(%(lines)s::uuid[])"
            " AND trips.status <> 'withdrawn' AND EXISTS ("
            "   SELECT 1 FROM trip_stop_times stop WHERE stop.trip_id = trips.id"
            "   AND stop.scheduled_at >= %(start)s"
            "   AND (%(end)s::timestamptz IS NULL OR stop.scheduled_at < %(end)s))"
            " ORDER BY trips.id",
            {"lines": sorted(set(line_ids)), "start": start, "end": end},
        )
        return [planned_trip(row) for row in rows]

    def lock_trips_by_id(self, trip_ids: Sequence[uuid.UUID]) -> list[PlannedTrip]:
        """The trips FOR UPDATE in trip_id order, after their lines (TD-008 of
        add-disruption-management), in chunks for the statement timeout."""
        ordered = sorted(set(trip_ids))
        found: list[PlannedTrip] = []
        for part in chunks(ordered):
            rows = self._rows(
                PLANNED_TRIP + " WHERE trips.id = ANY(%s::uuid[]) ORDER BY trips.id"
                " FOR UPDATE OF trips",
                (list(part),),
            )
            found.extend(planned_trip(row) for row in rows)
        return found

    def unstarted_trips(
        self, line_id: uuid.UUID, now: datetime, first: date
    ) -> list[PlannedTrip]:
        """Scheduled trips whose first stop is expected after now; `first` (today in Lisbon) only
        narrows the scan, since every trip of an earlier day departed before today began."""
        rows = self._rows(
            PLANNED_TRIP + " WHERE trips.line_id = %s AND trips.status = 'scheduled'"
            " AND trips.service_day >= %s AND first_stop.expected_at > %s FOR UPDATE OF trips",
            (line_id, first, now),
        )
        return [planned_trip(row) for row in rows]

    def stop_times_of(self, trip_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[dict[str, Any]]]:
        trips = TripRepository(self.connection)
        result: dict[uuid.UUID, list[dict[str, Any]]] = {}
        for part in chunks(trip_ids):
            result.update(trips.stops_of(list(part)))
        return result

    def _insert_stop_times(self, trips: list[tuple[uuid.UUID, list[dict[str, Any]]]]) -> None:
        """Stop rows as the effects function gives them, with not_served and alternative_stop_id
        (TD-005 of add-disruption-management)."""
        with self.connection.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO trip_stop_times (trip_id, sequence, stop_id, local_minutes,"
                " scheduled_at, expected_at, not_served, alternative_stop_id)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                [
                    (trip_id, stop["sequence"], stop["stop_id"], stop["local_minutes"],
                     stop["scheduled_at"], stop["expected_at"], stop["not_served"],
                     stop["alternative_stop_id"])
                    for trip_id, stops in trips
                    for stop in stops
                ],
            )

    def insert_trips(
        self, trips: list[tuple[PlannedTrip, list[dict[str, Any]]]], now: datetime
    ) -> None:
        with self.connection.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO trips (id, schedule_trip_id, schedule_id, line_id, service_day,"
                " status, capacity, created_at, updated_at)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                [
                    (trip.trip_id, trip.schedule_trip_id, trip.schedule_id, trip.line_id,
                     trip.service_day, trip.status, trip.capacity, now, now)
                    for trip, _ in trips
                ],
            )
        self._insert_stop_times([(trip.trip_id, stops) for trip, stops in trips])

    def set_trip_status(self, trip_ids: list[uuid.UUID], status: str, now: datetime) -> None:
        for part in chunks(trip_ids):
            self.connection.execute(
                "UPDATE trips SET status = %s, updated_at = %s WHERE id = ANY(%s::uuid[])",
                (status, now, list(part)),
            )

    def replace_stop_times(
        self, trips: dict[uuid.UUID, list[dict[str, Any]]], now: datetime
    ) -> None:
        """Delete and insert, because the number of stops may change; the trip row stays."""
        ids = list(trips)
        for part in chunks(ids):
            self.connection.execute(
                "DELETE FROM trip_stop_times WHERE trip_id = ANY(%s::uuid[])", (list(part),)
            )
            self.connection.execute(
                "UPDATE trips SET updated_at = %s WHERE id = ANY(%s::uuid[])", (now, list(part))
            )
        self._insert_stop_times(list(trips.items()))

    # Disruptions (TD-005, TD-006 of add-disruption-management) ---------------------------------

    def covering_disruptions(self, line_id: uuid.UUID, since: datetime) -> list[Disruption]:
        return DisruptionRepository(self.connection).covering(line_id, since)

    def link_trips(self, disruption_id: uuid.UUID, trip_ids: Sequence[uuid.UUID]) -> None:
        DisruptionRepository(self.connection).link_trips(disruption_id, trip_ids)
