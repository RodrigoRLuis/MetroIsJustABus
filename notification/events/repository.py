"""Persistence of consumed core events: SQL only, no business rules (add-core-event-consumer TD-003,
TD-004, TD-006; add-notification-matching-and-delivery TD-004)."""

import uuid
from datetime import datetime

import psycopg
from psycopg.types.json import Jsonb

from notification.events.contract import Event
from notification.events.matching import Target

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
# One statement delivers a change to every passenger with an active subscription to one of its
# targets whose preferences include its event type; no preferences row means every type (TD-004).
# DISTINCT gives one notification to a passenger matched through several subscriptions, and the
# unique key makes a second delivery of the same event a no-op (FR-NOT-03).
DELIVER = """
INSERT INTO notifications
    (account_id, event_id, event_type, change_type, event_version, occurred_at, snapshot)
SELECT DISTINCT s.account_id, %(event_id)s, %(event_type)s::text, %(change_type)s::text,
    %(event_version)s, %(occurred_at)s, %(snapshot)s
FROM subscriptions s
LEFT JOIN notification_preferences p ON p.account_id = s.account_id
WHERE s.active
  AND (s.target_type, s.target_id) IN (SELECT * FROM unnest(%(types)s::text[], %(ids)s::uuid[]))
  AND (p.account_id IS NULL OR %(event_type)s::text = ANY (p.event_types))
ON CONFLICT (account_id, event_id) DO NOTHING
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

    def deliver(self, event: Event, event_type: str, targets: tuple[Target, ...]) -> int:
        """Stores the notifications of one change and returns how many it stored."""
        return self.connection.execute(
            DELIVER,
            {
                "event_id": event.event_id,
                "event_type": event_type,
                "change_type": event.event_type,
                "event_version": event.event_version,
                "occurred_at": event.occurred_at,
                # The event's data as received: its schema follows change_type and event_version.
                "snapshot": Jsonb(event.data),
                "types": [target_type for target_type, _ in targets],
                "ids": [target_id for _, target_id in targets],
            },
        ).rowcount
