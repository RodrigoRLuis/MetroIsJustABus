"""Persistence of trips: SQL only, no business rules."""

import uuid
from collections import defaultdict
from datetime import datetime
from typing import Any

import psycopg
from psycopg.rows import dict_row

from core.trips.model import Position, TripFilter

TRIP_COLUMNS = "id, line_id, schedule_id, service_day, status, capacity, updated_at"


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
        if after is not None:
            clauses.append("(updated_at, id) > (%s::timestamptz, %s::uuid)")
            params.extend([after.updated_at, after.trip_id])
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        cursor = self.connection.cursor(row_factory=dict_row)
        return cursor.execute(
            f"SELECT {TRIP_COLUMNS} FROM trips{where} ORDER BY updated_at, id LIMIT %s",
            (*params, limit),
        ).fetchall()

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
