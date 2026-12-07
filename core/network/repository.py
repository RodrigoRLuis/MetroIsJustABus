"""Persistence of stops and lines: SQL only, no business rules.

Row locks follow TD-007: writes lock the stop or line they change FOR UPDATE, and a line write locks
the stops of its new sequence FOR SHARE, so a stop deactivation and a line write that names the stop
are serialized and the later one re-checks against committed data.
"""

import uuid
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from typing import Any

import psycopg
from psycopg.rows import dict_row

from core.network.model import Line, LineCodeTaken, Stop

STOP_COLUMNS = "id, name, latitude, longitude, status, updated_at"
LINE_COLUMNS = "id, code, name, status, updated_at"


def stop(row: dict[str, Any]) -> Stop:
    return Stop(
        row["id"], row["name"], row["latitude"], row["longitude"], row["status"], row["updated_at"]
    )


class NetworkRepository:
    def __init__(self, connection: psycopg.Connection):
        self.connection = connection

    def _rows(self, query: str, params: tuple | dict = ()) -> list[dict[str, Any]]:
        return self.connection.cursor(row_factory=dict_row).execute(query, params).fetchall()

    def _one(self, query: str, params: tuple | dict = ()) -> dict[str, Any] | None:
        rows = self._rows(query, params)
        return rows[0] if rows else None

    # Stops -------------------------------------------------------------------------------------

    def insert_stop(
        self, name: str, latitude: Decimal, longitude: Decimal, now: datetime
    ) -> Stop:
        row = self._one(
            "INSERT INTO stops (name, latitude, longitude, created_at, updated_at)"
            f" VALUES (%s, %s, %s, %s, %s) RETURNING {STOP_COLUMNS}",
            (name, latitude, longitude, now, now),
        )
        assert row is not None
        return stop(row)

    def lock_stop(self, stop_id: uuid.UUID) -> Stop | None:
        row = self._one(f"SELECT {STOP_COLUMNS} FROM stops WHERE id = %s FOR UPDATE", (stop_id,))
        return stop(row) if row else None

    def update_stop(
        self, stop_id: uuid.UUID, name: str, latitude: Decimal, longitude: Decimal, now: datetime
    ) -> Stop:
        row = self._one(
            "UPDATE stops SET name = %s, latitude = %s, longitude = %s, updated_at = %s"
            f" WHERE id = %s RETURNING {STOP_COLUMNS}",
            (name, latitude, longitude, now, stop_id),
        )
        assert row is not None
        return stop(row)

    def deactivate_stop(self, stop_id: uuid.UUID, now: datetime) -> Stop:
        row = self._one(
            "UPDATE stops SET status = 'deactivated', updated_at = %s"
            f" WHERE id = %s RETURNING {STOP_COLUMNS}",
            (now, stop_id),
        )
        assert row is not None
        return stop(row)

    def stop_in_use(self, stop_id: uuid.UUID, now: datetime) -> bool:
        """TD-003: an active line's sequence, a scheduled trip still to serve the stop or use it as
        alternative, or an open disruption naming it as alternative. Instants are UTC, so trips
        past midnight and daylight-saving changes need no special case."""
        row = self._one(
            """
            SELECT EXISTS (
                SELECT 1 FROM line_stops JOIN lines ON lines.id = line_stops.line_id
                WHERE line_stops.stop_id = %(stop_id)s AND lines.status = 'active'
            ) OR EXISTS (
                SELECT 1 FROM trip_stop_times JOIN trips ON trips.id = trip_stop_times.trip_id
                WHERE trip_stop_times.stop_id = %(stop_id)s AND trips.status = 'scheduled'
                  AND trip_stop_times.expected_at >= %(now)s
            ) OR EXISTS (
                SELECT 1 FROM trip_stop_times JOIN trips ON trips.id = trip_stop_times.trip_id
                WHERE trip_stop_times.alternative_stop_id = %(stop_id)s
                  AND trips.status = 'scheduled' AND trip_stop_times.expected_at >= %(now)s
            ) OR EXISTS (
                SELECT 1 FROM disruption_stops
                JOIN disruptions ON disruptions.id = disruption_stops.disruption_id
                WHERE disruption_stops.alternative_stop_id = %(stop_id)s
                  AND disruptions.resolved_at IS NULL AND disruptions.withdrawn_at IS NULL
                  AND (disruptions.ends_at IS NULL OR disruptions.ends_at > %(now)s)
            ) AS in_use
            """,
            {"stop_id": stop_id, "now": now},
        )
        assert row is not None
        return bool(row["in_use"])

    def list_stops(self, status: str | None) -> list[Stop]:
        where = " WHERE status = %s" if status else ""
        rows = self._rows(
            f"SELECT {STOP_COLUMNS} FROM stops{where} ORDER BY name, id",
            (status,) if status else (),
        )
        return [stop(row) for row in rows]

    def share_lock_stops(self, stop_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
        """Lock the named stops FOR SHARE and return the status of each one that exists."""
        rows = self._rows(
            "SELECT id, status FROM stops WHERE id = ANY(%s::uuid[]) ORDER BY id FOR SHARE",
            (list(set(stop_ids)),),
        )
        return {row["id"]: row["status"] for row in rows}

    # Lines -------------------------------------------------------------------------------------

    def _line(self, row: dict[str, Any]) -> Line:
        return self._lines([row])[0]

    def _lines(self, rows: list[dict[str, Any]]) -> list[Line]:
        sequences: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
        if rows:
            for item in self._rows(
                "SELECT line_id, stop_id FROM line_stops WHERE line_id = ANY(%s::uuid[])"
                " ORDER BY line_id, sequence",
                ([row["id"] for row in rows],),
            ):
                sequences[item["line_id"]].append(item["stop_id"])
        return [
            Line(
                row["id"],
                row["code"],
                row["name"],
                row["status"],
                tuple(sequences[row["id"]]),
                row["updated_at"],
            )
            for row in rows
        ]

    def insert_line(self, code: str, name: str, now: datetime) -> uuid.UUID:
        # The unique indexes on code and lower(code) decide between concurrent creates (TD-005).
        try:
            row = self._one(
                "INSERT INTO lines (code, name, created_at, updated_at) VALUES (%s, %s, %s, %s)"
                " RETURNING id",
                (code, name, now, now),
            )
        except psycopg.errors.UniqueViolation as error:
            raise LineCodeTaken() from error
        assert row is not None
        return row["id"]

    def lock_line(self, line_id: uuid.UUID) -> Line | None:
        row = self._one(f"SELECT {LINE_COLUMNS} FROM lines WHERE id = %s FOR UPDATE", (line_id,))
        return self._line(row) if row else None

    def find_line(self, line_id: uuid.UUID) -> Line:
        row = self._one(f"SELECT {LINE_COLUMNS} FROM lines WHERE id = %s", (line_id,))
        assert row is not None
        return self._line(row)

    def update_line(self, line_id: uuid.UUID, code: str, name: str, now: datetime) -> None:
        try:
            self.connection.execute(
                "UPDATE lines SET code = %s, name = %s, updated_at = %s WHERE id = %s",
                (code, name, now, line_id),
            )
        except psycopg.errors.UniqueViolation as error:
            raise LineCodeTaken() from error

    def replace_line_stops(self, line_id: uuid.UUID, stop_ids: tuple[uuid.UUID, ...]) -> None:
        self.connection.execute("DELETE FROM line_stops WHERE line_id = %s", (line_id,))
        with self.connection.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO line_stops (line_id, sequence, stop_id) VALUES (%s, %s, %s)",
                [(line_id, sequence, stop_id) for sequence, stop_id in enumerate(stop_ids, 1)],
            )

    def mark_outdated_schedules(self, line_id: uuid.UUID) -> None:
        """TD-008: outdated exactly when the copied sequence differs from the line's current one."""
        self.connection.execute(
            """
            UPDATE schedules SET outdated = matched.differs
            FROM (
                SELECT schedules.id,
                       ARRAY(SELECT stop_id FROM schedule_stops
                             WHERE schedule_id = schedules.id ORDER BY sequence)
                       IS DISTINCT FROM
                       ARRAY(SELECT stop_id FROM line_stops
                             WHERE line_id = schedules.line_id ORDER BY sequence) AS differs
                FROM schedules WHERE schedules.line_id = %s
            ) AS matched
            WHERE schedules.id = matched.id AND schedules.outdated IS DISTINCT FROM matched.differs
            """,
            (line_id,),
        )

    def deactivate_line(self, line_id: uuid.UUID, now: datetime) -> None:
        self.connection.execute(
            "UPDATE lines SET status = 'deactivated', updated_at = %s WHERE id = %s",
            (now, line_id),
        )

    def line_in_use(self, line_id: uuid.UUID, now: datetime) -> bool:
        """TD-003: a scheduled trip of the line has a stop time expected at or after now."""
        row = self._one(
            """
            SELECT EXISTS (
                SELECT 1 FROM trips JOIN trip_stop_times ON trip_stop_times.trip_id = trips.id
                WHERE trips.line_id = %s AND trips.status = 'scheduled'
                  AND trip_stop_times.expected_at >= %s
            ) AS in_use
            """,
            (line_id, now),
        )
        assert row is not None
        return bool(row["in_use"])

    def list_lines(self, status: str | None) -> list[Line]:
        where = " WHERE status = %s" if status else ""
        rows = self._rows(
            f"SELECT {LINE_COLUMNS} FROM lines{where} ORDER BY code, id",
            (status,) if status else (),
        )
        return self._lines(rows)
