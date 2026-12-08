"""Persistence of stops and lines: SQL only, no business rules.

Row locks follow TD-007: writes lock the stop or line they change FOR UPDATE, and a line write locks
the stops of its new sequence FOR SHARE, so a stop deactivation and a line write that names the stop
are serialized and the later one re-checks against committed data. A lock wait that runs out is a
ConcurrentChange (TD-012).
"""

import uuid
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from typing import Any

import psycopg
from psycopg.rows import dict_row

from core.network.model import ConcurrentChange, Line, LineCodeTaken, LineStop, Stop

STOP_COLUMNS = "id, name, latitude, longitude, status, updated_at"
LINE_COLUMNS = "id, code, name, status, updated_at"
# Public search (FR-INF-03): the text is matched literally, so LIKE's wildcards and its escape
# character are escaped before the text goes into the pattern.
LIKE_SPECIAL = str.maketrans({"\\": "\\\\", "%": "\\%", "_": "\\_"})
# Below core's statement_timeout (150 ms), so a lock wait runs out first and is told apart from a
# slow or struggling database (TD-012).
LOCK_TIMEOUT_MS = 100


@contextmanager
def lock_wait_is_conflict() -> Iterator[None]:
    # Raised inside the connection block, so core/database.py does not report it as an unavailable
    # database; the transaction still rolls back.
    try:
        yield
    except psycopg.errors.LockNotAvailable as error:
        raise ConcurrentChange() from error


def stop(row: dict[str, Any]) -> Stop:
    return Stop(
        row["id"], row["name"], row["latitude"], row["longitude"], row["status"], row["updated_at"]
    )


class NetworkRepository:
    def __init__(self, connection: psycopg.Connection, lock_timeout_ms: int = LOCK_TIMEOUT_MS):
        self.connection = connection
        self.lock_timeout_ms = lock_timeout_ms

    def _execute(self, query: str, params: tuple | dict = ()) -> psycopg.Cursor:
        with lock_wait_is_conflict():
            return self.connection.cursor(row_factory=dict_row).execute(query, params)

    def _rows(self, query: str, params: tuple | dict = ()) -> list[dict[str, Any]]:
        return self._execute(query, params).fetchall()

    def _one(self, query: str, params: tuple | dict = ()) -> dict[str, Any] | None:
        rows = self._rows(query, params)
        return rows[0] if rows else None

    def limit_lock_wait(self) -> None:
        """Bound every lock wait of the current transaction (TD-012)."""
        # SET takes no bind parameters; the value is an int from code, not from a request.
        self._execute(f"SET LOCAL lock_timeout = {int(self.lock_timeout_ms)}")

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

    def find_stop(self, stop_id: uuid.UUID) -> Stop | None:
        row = self._one(f"SELECT {STOP_COLUMNS} FROM stops WHERE id = %s", (stop_id,))
        return stop(row) if row else None

    def search_stops(self, name: str) -> list[Stop]:
        """Active stops whose name contains the text, ignoring case and taking it literally."""
        rows = self._rows(
            f"SELECT {STOP_COLUMNS} FROM stops"
            " WHERE status = 'active' AND name ILIKE %s ESCAPE '\\' ORDER BY name, id",
            (f"%{name.translate(LIKE_SPECIAL)}%",),
        )
        return [stop(row) for row in rows]

    def active_lines_serving(self, stop_id: uuid.UUID) -> list[uuid.UUID]:
        """Ids of the active lines whose sequence contains the stop, ordered by code."""
        rows = self._rows(
            "SELECT lines.id FROM lines WHERE lines.status = 'active' AND EXISTS ("
            " SELECT 1 FROM line_stops"
            " WHERE line_stops.line_id = lines.id AND line_stops.stop_id = %s)"
            " ORDER BY lines.code, lines.id",
            (stop_id,),
        )
        return [row["id"] for row in rows]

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
        sequences: dict[uuid.UUID, list[LineStop]] = defaultdict(list)
        if rows:
            for item in self._rows(
                "SELECT line_id, stop_id, travel_minutes FROM line_stops"
                " WHERE line_id = ANY(%s::uuid[]) ORDER BY line_id, sequence",
                ([row["id"] for row in rows],),
            ):
                sequences[item["line_id"]].append(
                    LineStop(item["stop_id"], item["travel_minutes"])
                )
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
        line = self.find_line_or_none(line_id)
        assert line is not None
        return line

    def find_line_or_none(self, line_id: uuid.UUID) -> Line | None:
        row = self._one(f"SELECT {LINE_COLUMNS} FROM lines WHERE id = %s", (line_id,))
        return self._line(row) if row else None

    def update_line(self, line_id: uuid.UUID, name: str, now: datetime) -> None:
        self._execute(
            "UPDATE lines SET name = %s, updated_at = %s WHERE id = %s", (name, now, line_id)
        )

    def replace_line_stops(self, line_id: uuid.UUID, stops: tuple[LineStop, ...]) -> None:
        self._execute("DELETE FROM line_stops WHERE line_id = %s", (line_id,))
        with lock_wait_is_conflict(), self.connection.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO line_stops (line_id, sequence, stop_id, travel_minutes)"
                " VALUES (%s, %s, %s, %s)",
                [
                    (line_id, sequence, stop.stop_id, stop.travel_minutes)
                    for sequence, stop in enumerate(stops, 1)
                ],
            )

    def deactivate_line(self, line_id: uuid.UUID, now: datetime) -> None:
        self._execute(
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
