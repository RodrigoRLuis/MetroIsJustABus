"""The staff read of the audit trail (FR-HIS-02; TD-007, TD-008 of add-history-and-audit): no HTTP,
no SQL."""

from typing import Any, Protocol

from core.audit.model import AuditFilter, Position
from platform_common.runtime import utc_instant


class AuditStore(Protocol):
    def find_entries(
        self, filters: AuditFilter, after: Position | None, limit: int
    ) -> list[dict[str, Any]]: ...


def entry(row: dict[str, Any]) -> dict[str, Any]:
    """contracts/schemas/audit-entry-v1.schema.json. The actor is an account id only, null once
    anonymised: no name or email is looked up (TD-008)."""
    actor = row["actor_account_id"]
    return {
        "audit_entry_id": str(row["audit_entry_id"]),
        "occurred_at": utc_instant(row["occurred_at"]),
        "actor_account_id": str(actor) if actor is not None else None,
        "entity_type": row["entity_type"],
        "entity_id": str(row["entity_id"]),
        "action": row["action"],
        "correlation_id": row["correlation_id"],
        "snapshot": row["snapshot"],
    }


class AuditReader:
    def __init__(self, store: AuditStore):
        self.store = store

    def list_entries(
        self, filters: AuditFilter, after: Position | None, limit: int
    ) -> tuple[list[dict[str, Any]], Position | None]:
        """One page, newest first, and the position after it, or None on the last page. One row
        more than the page tells whether another page exists."""
        rows = self.store.find_entries(filters, after, limit + 1)
        page = rows[:limit]
        last = page[-1] if len(rows) > limit else None
        position = Position(last["occurred_at"], last["audit_entry_id"]) if last else None
        return [entry(row) for row in page], position
