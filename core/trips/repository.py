"""Persistence of trips: SQL only, no business rules."""

import uuid
from collections import defaultdict
from datetime import datetime
from typing import Any

import psycopg
from psycopg.rows import dict_row

from core.trips.model import Position, TripFilter

TRIP_COLUMNS = "id, line_id, schedule_id, service_day, status, capacity, updated_at"

# TD-007 of add-passenger-consultation: from the stop's (stop_id, expected_at) index, scheduled and
# cancelled trips only, never a trip's last stop (the EXISTS probes the (trip_id, sequence) key).
# Comparing stored UTC instants handles midnight and daylight-saving changes without time zones.
STOP_DEPARTURES = """
    SELECT st.trip_id, t.line_id, st.sequence, st.local_minutes, st.scheduled_at, st.expected_at,
           t.status, st.not_served, st.alternative_stop_id
    FROM trip_stop_times st
    JOIN trips t ON t.id = st.trip_id
    WHERE st.stop_id = %(stop_id)s AND st.expected_at >= %(from)s
      AND t.status IN ('scheduled', 'cancelled')
      AND EXISTS (
            SELECT 1 FROM trip_stop_times later
            WHERE later.trip_id = st.trip_id AND later.sequence > st.sequence)
    ORDER BY st.expected_at, st.trip_id
    LIMIT %(limit)s
"""


class TripRepository:
    def __init__(self, connection: psycopg.Connection):
        self.connection = connection

    def find_trip(self, trip_id: uuid.UUID) -> dict[str, Any] | None:
        cursor = self.connection.cursor(row_factory=dict_row)
        return cursor.execute(
            f"SELECT {TRIP_COLUMNS} FROM trips WHERE id = %s::uuid", (trip_id,)
        ).fetchone()

    def lock_trip(self, trip_id: uuid.UUID) -> dict[str, Any] | None:
        """The trip locked FOR UPDATE, with its first stop's expected_at (TD-007 of
        add-schedules-and-trips)."""
        cursor = self.connection.cursor(row_factory=dict_row)
        return cursor.execute(
            "SELECT trips.id, trips.line_id, trips.schedule_id, trips.service_day, trips.status,"
            " trips.capacity, trips.updated_at, first_stop.expected_at AS first_expected_at"
            " FROM trips"
            " LEFT JOIN trip_stop_times first_stop"
            "   ON first_stop.trip_id = trips.id AND first_stop.sequence = 1"
            " WHERE trips.id = %s::uuid FOR UPDATE OF trips",
            (trip_id,),
        ).fetchone()

    def set_capacity(self, trip_id: uuid.UUID, capacity: int, now: datetime) -> None:
        self.connection.execute(
            "UPDATE trips SET capacity = %s, updated_at = %s WHERE id = %s",
            (capacity, now, trip_id),
        )

    def find_trips(
        self, filters: TripFilter, after: Position | None, limit: int
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if filters.line_id is not None:
            clauses.append("line_id = %s::uuid")
            params.append(filters.line_id)
        if filters.service_day_from is not None:
            clauses.append("service_day >= %s::date")
            params.append(filters.service_day_from)
        if filters.service_day_to is not None:
            clauses.append("service_day <= %s::date")
            params.append(filters.service_day_to)
        if filters.updated_since is not None:
            clauses.append("updated_at > %s::timestamptz")
            params.append(filters.updated_since)
        if filters.stop_id is not None:
            # TD-009 of add-history-and-audit: any stop time at the stop, a not_served one
            # included; probed through the (stop_id, expected_at) index.
            clauses.append(
                "EXISTS (SELECT 1 FROM trip_stop_times st"
                " WHERE st.trip_id = trips.id AND st.stop_id = %s::uuid)"
            )
            params.append(filters.stop_id)
        if after is not None:
            clauses.append("(updated_at, id) > (%s::timestamptz, %s::uuid)")
            params.extend([after.updated_at, after.trip_id])
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        cursor = self.connection.cursor(row_factory=dict_row)
        return cursor.execute(
            f"SELECT {TRIP_COLUMNS} FROM trips{where} ORDER BY updated_at, id LIMIT %s",
            (*params, limit),
        ).fetchall()

    def projection_lines(
        self, line_id: uuid.UUID | None, stop_id: uuid.UUID | None
    ) -> list[uuid.UUID]:
        """The active lines whose trips a projected page lists: the line, the lines serving the
        stop, or both filters at once (TD-005 of add-rolling-trip-generation)."""
        cursor = self.connection.cursor(row_factory=dict_row)
        rows = cursor.execute(
            "SELECT id FROM lines WHERE status = 'active'"
            " AND (%(line)s::uuid IS NULL OR id = %(line)s::uuid)"
            " AND (%(stop)s::uuid IS NULL OR EXISTS (SELECT 1 FROM line_stops"
            "      WHERE line_stops.line_id = lines.id AND line_stops.stop_id = %(stop)s::uuid))"
            " ORDER BY id",
            {"line": line_id, "stop": stop_id},
        ).fetchall()
        return [row["id"] for row in rows]

    def stops_of(self, trip_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[dict[str, Any]]]:
        if not trip_ids:
            return {}
        cursor = self.connection.cursor(row_factory=dict_row)
        rows = cursor.execute(
            "SELECT trip_id, sequence, stop_id, local_minutes, scheduled_at, expected_at,"
            " not_served, alternative_stop_id FROM trip_stop_times"
            " WHERE trip_id = ANY(%s::uuid[]) ORDER BY trip_id, sequence",
            (trip_ids,),
        ).fetchall()
        stops: dict[uuid.UUID, list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            stops[row["trip_id"]].append(row)
        return stops

    def departures(
        self, stop_id: uuid.UUID, start: datetime, limit: int
    ) -> list[dict[str, Any]]:
        cursor = self.connection.cursor(row_factory=dict_row)
        return cursor.execute(
            STOP_DEPARTURES, {"stop_id": stop_id, "from": start, "limit": limit}
        ).fetchall()
