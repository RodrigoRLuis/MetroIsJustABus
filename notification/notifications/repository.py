"""Persistence of delivered notifications: SQL only, no business rules. Reads only: delivery (#44)
inserts and account deletion (#42) deletes. A notification held for the passenger's time window is
not delivered until its delivered_at, on the database's clock (add-notification-time-windows
TD-007)."""

import uuid
from typing import Any

import psycopg
from psycopg.rows import dict_row

from notification.notifications.service import Position

COLUMNS = (
    "id, event_type, change_type, event_version, occurred_at, delivered_at, read_at, snapshot"
)
# Matches the index notifications_account_delivered_idx (TD-007).
NEWEST_FIRST = "ORDER BY delivered_at DESC, id DESC"
DELIVERED = "delivered_at <= now()"


class NotificationRepository:
    def __init__(self, connection: psycopg.Connection):
        self.connection = connection

    def rows(self, query: str, params: tuple[Any, ...]) -> psycopg.Cursor[dict[str, Any]]:
        return self.connection.cursor(row_factory=dict_row).execute(query, params)

    def list_notifications(
        self, account_id: uuid.UUID, after: Position | None, limit: int
    ) -> list[dict[str, Any]]:
        if after is None:
            return self.rows(
                f"SELECT {COLUMNS} FROM notifications WHERE account_id = %s AND {DELIVERED}"
                f" {NEWEST_FIRST} LIMIT %s",
                (account_id, limit),
            ).fetchall()
        # Keyset condition: strictly after the last row of the previous page in the list order, so a
        # notification delivered meanwhile never shifts the remaining pages.
        return self.rows(
            f"SELECT {COLUMNS} FROM notifications"
            f" WHERE account_id = %s AND {DELIVERED} AND (delivered_at, id) < (%s, %s)"
            f" {NEWEST_FIRST} LIMIT %s",
            (account_id, after.delivered_at, after.notification_id, limit),
        ).fetchall()

    def find_notification(
        self, account_id: uuid.UUID, notification_id: uuid.UUID
    ) -> dict[str, Any] | None:
        # Scoped by account, so another account's id reads exactly like an unknown one (TD-008), and
        # a held notification like one that does not exist yet.
        return self.rows(
            f"SELECT {COLUMNS} FROM notifications WHERE id = %s AND account_id = %s"
            f" AND {DELIVERED}",
            (notification_id, account_id),
        ).fetchone()
