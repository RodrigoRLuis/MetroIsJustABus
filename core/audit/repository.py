"""Persistence of the audit read: SQL only, no business rules. Writes are in core/audit/log.py."""

from typing import Any

import psycopg
from psycopg.rows import dict_row

from core.audit.model import AuditFilter, Position

ENTRY_COLUMNS = (
    "audit_entry_id, occurred_at, actor_account_id, entity_type, entity_id, action,"
    " correlation_id, snapshot"
)


class AuditRepository:
    def __init__(self, connection: psycopg.Connection):
        self.connection = connection

    def find_entries(
        self, filters: AuditFilter, after: Position | None, limit: int
    ) -> list[dict[str, Any]]:
        """Newest first. The time filters and the order use the occurred_at index, one entity's
        history the (entity_type, entity_id, occurred_at) index (TD-003); the actor filter has no
        index of its own and is checked on the rows the time index yields."""
        clauses: list[str] = []
        params: list[Any] = []
        if filters.occurred_from is not None:
            clauses.append("occurred_at >= %s::timestamptz")
            params.append(filters.occurred_from)
        if filters.occurred_until is not None:
            clauses.append("occurred_at < %s::timestamptz")
            params.append(filters.occurred_until)
        if filters.entity_type is not None:
            clauses.append("entity_type = %s")
            params.append(filters.entity_type)
        if filters.entity_id is not None:
            clauses.append("entity_id = %s::uuid")
            params.append(filters.entity_id)
        if filters.actor_account_id is not None:
            clauses.append("actor_account_id = %s::uuid")
            params.append(filters.actor_account_id)
        if after is not None:
            clauses.append("(occurred_at, audit_entry_id) < (%s::timestamptz, %s::uuid)")
            params.extend([after.occurred_at, after.audit_entry_id])
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        cursor = self.connection.cursor(row_factory=dict_row)
        return cursor.execute(
            f"SELECT {ENTRY_COLUMNS} FROM audit_entries{where}"
            " ORDER BY occurred_at DESC, audit_entry_id DESC LIMIT %s",
            (*params, limit),
        ).fetchall()
