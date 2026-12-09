"""Persistence of consumed core events: SQL only, no business rules (add-core-event-consumer TD-003,
TD-004, TD-006; add-notification-matching-and-delivery TD-004; add-notification-time-windows
TD-006)."""

import uuid
from datetime import datetime

import psycopg
from psycopg.types.json import Jsonb

from notification.events.contract import Event
from notification.events.matching import Target
from notification.subscriptions.windows import TimeWindow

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
# The passengers a change reaches: an active subscription to one of its targets, and preferences
# that include its event type; no preferences row means every type (TD-004). DISTINCT gives one
# notification to a passenger matched through several subscriptions.
MATCHED_ACCOUNTS = """
SELECT DISTINCT s.account_id
FROM subscriptions s
LEFT JOIN notification_preferences p ON p.account_id = s.account_id
WHERE s.active
  AND (s.target_type, s.target_id) IN (SELECT * FROM unnest(%(types)s::text[], %(ids)s::uuid[]))
  AND (p.account_id IS NULL OR %(event_type)s::text = ANY (p.event_types))
"""
WINDOWS_OF = (
    "SELECT account_id, days, start_time, end_time FROM notification_time_windows"
    " WHERE account_id = ANY (%s) ORDER BY account_id, position"
)
# One statement stores the notifications, each with its delivery time: none means now, on the
# database's clock, and a time is the passenger's next window (time windows TD-006). GREATEST
# ignores NULL, and never sets a time before now, so a clock difference with the worker cannot
# place a notification below pages already read. The unique key makes a second delivery of the
# same event a no-op (FR-NOT-03); RETURNING says which rows are held, without the accounts.
DELIVER = """
INSERT INTO notifications (
    account_id, event_id, event_type, change_type, event_version, occurred_at, snapshot,
    delivered_at
)
SELECT d.account_id, %(event_id)s, %(event_type)s::text, %(change_type)s::text,
    %(event_version)s, %(occurred_at)s, %(snapshot)s, GREATEST(d.held_until, now())
FROM unnest(%(accounts)s::uuid[], %(held_until)s::timestamptz[]) AS d (account_id, held_until)
ON CONFLICT (account_id, event_id) DO NOTHING
RETURNING delivered_at <> now()
"""
# ADR-007: an account's subscriptions, preferences, time windows and notifications go with the
# account. Each table has an index or primary key that starts with account_id.
DELETE_ACCOUNT_DATA = {
    "subscriptions": "DELETE FROM subscriptions WHERE account_id = %s",
    "notification_preferences": "DELETE FROM notification_preferences WHERE account_id = %s",
    "notification_time_windows": "DELETE FROM notification_time_windows WHERE account_id = %s",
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

    def matched_accounts(
        self, event_type: str, targets: tuple[Target, ...]
    ) -> dict[uuid.UUID, list[TimeWindow]]:
        """The passengers a change reaches, each with their time windows (none: no restriction)."""
        rows = self.connection.execute(
            MATCHED_ACCOUNTS,
            {
                "event_type": event_type,
                "types": [target_type for target_type, _ in targets],
                "ids": [target_id for _, target_id in targets],
            },
        ).fetchall()
        matched: dict[uuid.UUID, list[TimeWindow]] = {account: [] for (account,) in rows}
        if matched:
            for account, days, start, end in self.connection.execute(
                WINDOWS_OF, (list(matched),)
            ).fetchall():
                matched[account].append(TimeWindow(tuple(days), start, end))
        return matched

    def deliver(
        self, event: Event, event_type: str, deliveries: list[tuple[uuid.UUID, datetime | None]]
    ) -> tuple[int, int]:
        """Stores one change's notifications; returns how many it stored and how many are held."""
        held = self.connection.execute(
            DELIVER,
            {
                "event_id": event.event_id,
                "event_type": event_type,
                "change_type": event.event_type,
                "event_version": event.event_version,
                "occurred_at": event.occurred_at,
                # The event's data as received: its schema follows change_type and event_version.
                "snapshot": Jsonb(event.data),
                "accounts": [account for account, _ in deliveries],
                "held_until": [moment for _, moment in deliveries],
            },
        ).fetchall()
        return len(held), sum(1 for (is_held,) in held if is_held)
