"""Persistence of disruptions: SQL only, no business rules. Read only until FEAT-CORE-06.

The statements are module constants, so the query-plan test explains exactly the SQL the endpoints
run (TD-009 of add-passenger-consultation).
"""

import uuid
from datetime import date, datetime
from typing import Any

import psycopg
from psycopg.rows import dict_row

from core.disruptions.model import Disruption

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
# or, for a disruption that names no stops, an active line serving the stop.
LIST_DISRUPTIONS = DISRUPTION + f"""
    WHERE {OPEN}
      AND (%(line_id)s::uuid IS NULL OR EXISTS (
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
    ORDER BY d.starts_at, d.id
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
    )


class DisruptionRepository:
    def __init__(self, connection: psycopg.Connection):
        self.connection = connection

    def _all(self, query: str, params: dict[str, Any]) -> list[Disruption]:
        cursor = self.connection.cursor(row_factory=dict_row)
        return [disruption(row) for row in cursor.execute(query, params).fetchall()]

    def open_disruptions(
        self, now: datetime, line_id: uuid.UUID | None, stop_id: uuid.UUID | None
    ) -> list[Disruption]:
        return self._all(LIST_DISRUPTIONS, {"now": now, "line_id": line_id, "stop_id": stop_id})

    def timetable_notices(
        self, line_id: uuid.UUID, day: date, day_start: datetime, day_end: datetime
    ) -> list[Disruption]:
        return self._all(
            TIMETABLE_NOTICES,
            {"line_id": line_id, "day": day, "day_start": day_start, "day_end": day_end},
        )
