"""Persistence of disruptions: SQL only, no business rules.

The statements are module constants, so the query-plan test explains exactly the SQL the endpoints
run (TD-009 of add-passenger-consultation).
"""

import uuid
from collections.abc import Sequence
from datetime import date, datetime
from typing import Any

import psycopg
from psycopg.rows import dict_row

from core.disruptions.model import Disruption, DisruptionInput, Position, Scope, StaffFilter
from core.network.repository import LOCK_TIMEOUT_MS, NetworkRepository, lock_wait_is_conflict

# The declared scope is aggregated per disruption, sorted, through the join tables' primary keys.
DISRUPTION = """
    SELECT d.id, d.type, d.description, d.starts_at, d.ends_at, d.resolved_at, d.withdrawn_at,
           d.delay_minutes, d.delay_from_sequence, d.updated_at,
           ARRAY(SELECT line_id FROM disruption_lines WHERE disruption_id = d.id
                 ORDER BY line_id) AS line_ids,
           ARRAY(SELECT stop_id FROM disruption_stops WHERE disruption_id = d.id
                 ORDER BY stop_id) AS stop_ids,
           ARRAY(SELECT trip_id FROM disruption_trips WHERE disruption_id = d.id
                 ORDER BY trip_id) AS trip_ids
    FROM disruptions d
"""

# Active or planned: neither resolved nor withdrawn, and the window has not ended. The one
# definition of "open" (TD-005): core/network's stop_in_use builds its disruption check from it,
# so queries using it alias disruptions as `d` and pass `now`.
OPEN = (
    "d.withdrawn_at IS NULL AND d.resolved_at IS NULL"
    " AND (d.ends_at IS NULL OR d.ends_at > %(now)s)"
)

# TD-006: the line filter matches the declared lines. The stop filter matches the declared stops,
# or, for a disruption that names no stops, an active line serving the stop. Shared by the public
# and the staff list (TD-012 of add-disruption-management).
LINE_AND_STOP = """
      (%(line_id)s::uuid IS NULL OR EXISTS (
            SELECT 1 FROM disruption_lines dl
            WHERE dl.disruption_id = d.id AND dl.line_id = %(line_id)s::uuid))
      AND (%(stop_id)s::uuid IS NULL OR EXISTS (
            SELECT 1 FROM disruption_stops ds
            WHERE ds.disruption_id = d.id AND ds.stop_id = %(stop_id)s::uuid)
          OR (NOT EXISTS (SELECT 1 FROM disruption_stops ds WHERE ds.disruption_id = d.id)
              AND EXISTS (
                SELECT 1 FROM disruption_lines dl
                JOIN lines l ON l.id = dl.line_id AND l.status = 'active'
                JOIN line_stops ls ON ls.line_id = dl.line_id
                WHERE dl.disruption_id = d.id AND ls.stop_id = %(stop_id)s::uuid)))
"""

LIST_DISRUPTIONS = DISRUPTION + f"""
    WHERE {OPEN}
      AND {LINE_AND_STOP}
    ORDER BY d.starts_at, d.id
"""

# TD-014 of add-disruption-management: derived_status of core/disruptions/service.py, in the same
# order and with the same now, so the status filter and each item's status cannot disagree.
DERIVED_STATUS = """
    CASE WHEN d.withdrawn_at IS NOT NULL THEN 'withdrawn'
         WHEN d.resolved_at IS NOT NULL THEN 'resolved'
         WHEN d.ends_at IS NOT NULL AND d.ends_at <= %(now)s THEN 'resolved'
         WHEN d.starts_at > %(now)s THEN 'planned'
         ELSE 'active' END
"""

# TD-013: the window from starts_at to the earliest of ends_at, resolved_at and withdrawn_at
# (open-ended when none is set) overlaps [from, until). A window ending at or before starts_at
# counts as the instant starts_at: then only `starts_at >= from` can hold.
# TD-012: newest first; starts_at never changes, so pages stay stable while staff edit.
STAFF_DISRUPTIONS = DISRUPTION + f"""
    WHERE (%(status)s::text IS NULL OR {DERIVED_STATUS} = %(status)s::text)
      AND {LINE_AND_STOP}
      AND (%(until)s::timestamptz IS NULL OR d.starts_at < %(until)s::timestamptz)
      AND (%(from)s::timestamptz IS NULL OR d.starts_at >= %(from)s::timestamptz
           OR COALESCE(LEAST(d.ends_at, d.resolved_at, d.withdrawn_at), 'infinity'::timestamptz)
              > %(from)s::timestamptz)
      AND (%(after_starts_at)s::timestamptz IS NULL
           OR (d.starts_at, d.id) < (%(after_starts_at)s::timestamptz, %(after_id)s::uuid))
    ORDER BY d.starts_at DESC, d.id DESC
    LIMIT %(limit)s
"""


# TD-004: notices of line L on date D. Not withdrawn, a non-empty effective window from starts_at
# to the earlier of ends_at and resolved_at (LEAST ignores nulls; both null is open-ended), and
# either that window overlaps D's Lisbon calendar day, or the disruption names a trip of L on
# service day D, which catches D's trips past midnight.
EFFECTIVE_END = "COALESCE(LEAST(d.ends_at, d.resolved_at), 'infinity'::timestamptz)"
TIMETABLE_NOTICES = DISRUPTION + f"""
    WHERE d.withdrawn_at IS NULL
      AND EXISTS (
            SELECT 1 FROM disruption_lines dl
            WHERE dl.disruption_id = d.id AND dl.line_id = %(line_id)s)
      AND d.starts_at < {EFFECTIVE_END}
      AND ((d.starts_at < %(day_end)s AND {EFFECTIVE_END} > %(day_start)s)
           OR EXISTS (
            SELECT 1 FROM disruption_trips dt JOIN trips t ON t.id = dt.trip_id
            WHERE dt.disruption_id = d.id AND t.line_id = %(line_id)s
              AND t.service_day = %(day)s))
    ORDER BY d.starts_at, d.id
"""


LINK_CHUNK = 500

# TD-005 of add-disruption-management: the disruptions that may cover trips of a line from an
# instant on, for the effects function, which filters exactly. Every disruption has its lines in
# disruption_lines, so one indexed lookup serves every form. Not withdrawn, and the window has not
# ended before `since`. trip_ids are read only for the forms that name their trips (TD-011): a
# line cancellation's linked trips can run into thousands and play no part in matching.
COVERING = """
    SELECT d.id, d.type, d.description, d.starts_at, d.ends_at, d.resolved_at, d.withdrawn_at,
           d.delay_minutes, d.delay_from_sequence, d.updated_at, d.created_at, d.trips_named,
           ARRAY(SELECT line_id FROM disruption_lines WHERE disruption_id = d.id
                 ORDER BY line_id) AS line_ids,
           ARRAY(SELECT stop_id FROM disruption_stops WHERE disruption_id = d.id
                 ORDER BY stop_id) AS stop_ids,
           CASE WHEN d.trips_named
                THEN ARRAY(SELECT trip_id FROM disruption_trips WHERE disruption_id = d.id
                           ORDER BY trip_id)
                ELSE '{}'::uuid[] END AS trip_ids,
           ARRAY(SELECT ARRAY[stop_id, alternative_stop_id] FROM disruption_stops
                 WHERE disruption_id = d.id ORDER BY stop_id) AS alternatives
    FROM disruptions d
    WHERE d.withdrawn_at IS NULL
      AND EXISTS (SELECT 1 FROM disruption_lines dl
                  WHERE dl.disruption_id = d.id AND dl.line_id = %(line_id)s)
      AND COALESCE(LEAST(d.ends_at, d.resolved_at), 'infinity'::timestamptz) > %(since)s
    ORDER BY d.created_at, d.id
"""


def disruption(row: dict[str, Any]) -> Disruption:
    return Disruption(
        disruption_id=row["id"],
        type=row["type"],
        description=row["description"],
        starts_at=row["starts_at"],
        ends_at=row["ends_at"],
        resolved_at=row["resolved_at"],
        withdrawn_at=row["withdrawn_at"],
        delay_minutes=row["delay_minutes"],
        delay_from_sequence=row["delay_from_sequence"],
        line_ids=tuple(row["line_ids"]),
        stop_ids=tuple(row["stop_ids"]),
        trip_ids=tuple(row["trip_ids"]),
        updated_at=row["updated_at"],
        trips_named=row.get("trips_named", False),
        alternatives=tuple(
            (stop_id, alternative) for stop_id, alternative in row.get("alternatives") or ()
        ),
        created_at=row.get("created_at"),
    )


UPDATABLE = {"description", "ends_at", "delay_minutes", "resolved_at", "withdrawn_at"}


class DisruptionRepository:
    def __init__(self, connection: psycopg.Connection, lock_timeout_ms: int = LOCK_TIMEOUT_MS):
        self.connection = connection
        # Stop locks and the bounded lock wait are the network repository's (TD-008).
        self.network = NetworkRepository(connection, lock_timeout_ms)

    def _rows(self, query: str, params: tuple | dict = ()) -> list[dict[str, Any]]:
        with lock_wait_is_conflict():
            cursor = self.connection.cursor(row_factory=dict_row)
            return cursor.execute(query, params).fetchall()

    def limit_lock_wait(self) -> None:
        self.network.limit_lock_wait()

    # Scope (TD-006, TD-008 of add-disruption-management) ---------------------------------------

    def line_statuses(self, line_ids: Sequence[uuid.UUID], lock: bool) -> dict[uuid.UUID, str]:
        """With `lock`, FOR NO KEY UPDATE in line_id order: a registration and a publication or
        line edit of the same line wait for each other (TD-008)."""
        suffix = " FOR NO KEY UPDATE" if lock else ""
        rows = self._rows(
            f"SELECT id, status FROM lines WHERE id = ANY(%s::uuid[]) ORDER BY id{suffix}",
            (sorted(set(line_ids)),),
        )
        return {row["id"]: row["status"] for row in rows}

    def stop_statuses(self, stop_ids: Sequence[uuid.UUID], lock: bool) -> dict[uuid.UUID, str]:
        """With `lock`, FOR SHARE: the stop cannot be deactivated until the diversion commits."""
        if lock:
            return self.network.share_lock_stops(list(stop_ids))
        rows = self._rows(
            "SELECT id, status FROM stops WHERE id = ANY(%s::uuid[])", (list(set(stop_ids)),)
        )
        return {row["id"]: row["status"] for row in rows}

    def served_stops(self, line_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, set[uuid.UUID]]:
        rows = self._rows(
            "SELECT line_id, stop_id FROM line_stops WHERE line_id = ANY(%s::uuid[])",
            (list(set(line_ids)),),
        )
        served: dict[uuid.UUID, set[uuid.UUID]] = {}
        for row in rows:
            served.setdefault(row["line_id"], set()).add(row["stop_id"])
        return served

    def _all(self, query: str, params: dict[str, Any]) -> list[Disruption]:
        cursor = self.connection.cursor(row_factory=dict_row)
        return [disruption(row) for row in cursor.execute(query, params).fetchall()]

    def open_disruptions(
        self, now: datetime, line_id: uuid.UUID | None, stop_id: uuid.UUID | None
    ) -> list[Disruption]:
        return self._all(LIST_DISRUPTIONS, {"now": now, "line_id": line_id, "stop_id": stop_id})

    def staff_disruptions(
        self, filters: StaffFilter, now: datetime, after: Position | None, limit: int
    ) -> list[Disruption]:
        """One page of the staff list in any status (TD-012 to TD-014)."""
        return self._all(STAFF_DISRUPTIONS, {
            "now": now,
            "status": filters.status,
            "line_id": filters.line_id,
            "stop_id": filters.stop_id,
            "from": filters.period_from,
            "until": filters.period_until,
            "after_starts_at": after.starts_at if after else None,
            "after_id": after.disruption_id if after else None,
            "limit": limit,
        })

    def covering(self, line_id: uuid.UUID, since: datetime) -> list[Disruption]:
        """Disruptions for the effects function (TD-005); trip_ids hold named trips only."""
        return self._all(COVERING, {"line_id": line_id, "since": since})

    def link_trips(self, disruption_id: uuid.UUID, trip_ids: Sequence[uuid.UUID]) -> None:
        """Record trips a disruption covers (TD-006). Rows are never removed, so the list keeps
        every trip the disruption ever affected. Chunked, as the planner's writes are."""
        for start in range(0, len(trip_ids), LINK_CHUNK):
            self.connection.execute(
                "INSERT INTO disruption_trips (disruption_id, trip_id)"
                " SELECT %s, unnest(%s::uuid[]) ON CONFLICT DO NOTHING",
                (disruption_id, list(trip_ids[start:start + LINK_CHUNK])),
            )

    def timetable_notices(
        self, line_id: uuid.UUID, day: date, day_start: datetime, day_end: datetime
    ) -> list[Disruption]:
        return self._all(
            TIMETABLE_NOTICES,
            {"line_id": line_id, "day": day, "day_start": day_start, "day_end": day_end},
        )

    # Writes (add-disruption-management) --------------------------------------------------------

    def insert_disruption(
        self,
        draft: DisruptionInput,
        now: datetime,
        idempotency_key: str | None,
        request_hash: str | None,
    ) -> uuid.UUID | None:
        """Insert the row, or nothing when the key is taken (TD-009): a concurrent request with
        the same key waits here for the first one to commit. created_at comes from the injected
        clock, because it orders two diversions of one stop (TD-004)."""
        rows = self._rows(
            "INSERT INTO disruptions (type, description, starts_at, ends_at, delay_minutes,"
            " delay_from_sequence, trips_named, idempotency_key, request_hash, created_at,"
            " updated_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (idempotency_key) DO NOTHING RETURNING id",
            (draft.type, draft.description, draft.starts_at, draft.ends_at, draft.delay_minutes,
             draft.delay_from_sequence, draft.trips_named, idempotency_key, request_hash, now,
             now),
        )
        return rows[0]["id"] if rows else None

    def find_by_key(self, idempotency_key: str) -> tuple[uuid.UUID, str]:
        rows = self._rows(
            "SELECT id, request_hash FROM disruptions WHERE idempotency_key = %s",
            (idempotency_key,),
        )
        return rows[0]["id"], rows[0]["request_hash"]

    def insert_scope(self, disruption_id: uuid.UUID, scope: Scope) -> None:
        with self.connection.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO disruption_lines (disruption_id, line_id) VALUES (%s, %s)",
                [(disruption_id, line_id) for line_id in scope.line_ids],
            )
            cursor.executemany(
                "INSERT INTO disruption_stops (disruption_id, stop_id, alternative_stop_id)"
                " VALUES (%s, %s, %s)",
                [(disruption_id, stop_id, alternative) for stop_id, alternative in scope.stops],
            )
        self.link_trips(disruption_id, scope.trip_ids)

    def find(self, disruption_id: uuid.UUID) -> Disruption | None:
        """The disruption with every trip it ever affected, as responses and events show it."""
        found = self._all(DISRUPTION + " WHERE d.id = %(id)s", {"id": disruption_id})
        return found[0] if found else None

    def lock(self, disruption_id: uuid.UUID) -> Disruption | None:
        """FOR UPDATE, first in the lock order of update, resolution and withdrawal (TD-008)."""
        rows = self._rows("SELECT id FROM disruptions WHERE id = %s FOR UPDATE", (disruption_id,))
        return self.find(disruption_id) if rows else None

    def update_disruption(
        self, disruption_id: uuid.UUID, changes: dict[str, Any], now: datetime
    ) -> None:
        """Set the changed fields and updated_at. Names come from code (the service), never from
        a request, so they can be spliced into the statement."""
        assert set(changes) <= UPDATABLE, changes
        assignments = ", ".join(f"{name} = %({name})s" for name in sorted(changes))
        self._rows(
            f"UPDATE disruptions SET {assignments}, updated_at = %(now)s WHERE id = %(id)s"
            " RETURNING id",
            {**changes, "now": now, "id": disruption_id},
        )
