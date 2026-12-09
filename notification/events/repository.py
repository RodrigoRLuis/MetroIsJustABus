"""Persistence of consumed core events: SQL only, no business rules (add-core-event-consumer TD-003,
TD-004, TD-006)."""

import uuid
from datetime import datetime

import psycopg

RECORD_PROCESSED = (
    "INSERT INTO processed_events (event_id) VALUES (%s)"
    " ON CONFLICT (event_id) DO NOTHING RETURNING event_id"
)
# One statement decides staleness and moves the row forward, so concurrent workers cannot interleave
# a read and a write (TD-004). An equal occurred_at is not stale.
ADVANCE_LATEST_CHANGE = """
INSERT INTO latest_changes (resource_type, resource_id, occurred_at, event_id)
VALUES (%s, %s, %s, %s)
ON CONFLICT (resource_type, resource_id) DO UPDATE
    SET occurred_at = EXCLUDED.occurred_at, event_id = EXCLUDED.event_id
    WHERE latest_changes.occurred_at <= EXCLUDED.occurred_at
RETURNING event_id
"""
# ADR-007: an account's subscriptions, preferences and notifications go with the account. Each
# table has an index that starts with account_id.
DELETE_ACCOUNT_DATA = {
    "subscriptions": "DELETE FROM subscriptions WHERE account_id = %s",
    "notification_preferences": "DELETE FROM notification_preferences WHERE account_id = %s",
    "notifications": "DELETE FROM notifications WHERE account_id = %s",
}


class EventRepository:
    def __init__(self, connection: psycopg.Connection):
        self.connection = connection

    def record_processed(self, event_id: uuid.UUID) -> bool:
        return self.connection.execute(RECORD_PROCESSED, (event_id,)).fetchone() is not None

    def advance_latest_change(
        self,
        resource_type: str,
        resource_id: uuid.UUID,
        occurred_at: datetime,
        event_id: uuid.UUID,
    ) -> bool:
        row = self.connection.execute(
            ADVANCE_LATEST_CHANGE, (resource_type, resource_id, occurred_at, event_id)
        ).fetchone()
        return row is not None

    def delete_account_data(self, account_id: uuid.UUID) -> dict[str, int]:
        return {
            table: self.connection.execute(statement, (account_id,)).rowcount
            for table, statement in DELETE_ACCOUNT_DATA.items()
        }
