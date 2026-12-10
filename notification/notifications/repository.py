"""Persistence of delivered notifications: SQL only, no business rules. Delivery (#44) inserts and
account deletion (#42) deletes; here notifications are read, and only their read_at is ever set
(add-notification-read-state TD-001, TD-004). A notification held for the passenger's time window is
not delivered until its delivered_at, on the database's clock (add-notification-time-windows
TD-007)."""

import uuid
from datetime import datetime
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
# Matches the partial index notifications_account_unread_idx (add-notification-read-state TD-006).
UNREAD = "read_at IS NULL"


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

    def mark_read(
        self, account_id: uuid.UUID, notification_id: uuid.UUID
    ) -> dict[str, Any] | None:
        # Only an unread, delivered notification of this account is set, so a repeated or concurrent
        # mark keeps the first read_at: a second update waits for the first one's row lock and then
        # finds read_at set (READ COMMITTED). The find then reads it as the history does (TD-004).
        self.connection.execute(
            f"UPDATE notifications SET read_at = now()"
            f" WHERE id = %s AND account_id = %s AND {DELIVERED} AND {UNREAD}",
            (notification_id, account_id),
        )
        return self.find_notification(account_id, notification_id)

    def mark_read_up_to(self, account_id: uuid.UUID, up_to: datetime) -> None:
        # A future up_to counts as now(), so a held notification stays unread (TD-004).
        self.connection.execute(
            f"UPDATE notifications SET read_at = now()"
            f" WHERE account_id = %s AND {UNREAD} AND delivered_at <= LEAST(%s, now())",
            (account_id, up_to),
        )

    def count_unread(self, account_id: uuid.UUID) -> int:
        return self.connection.execute(
            f"SELECT count(*) FROM notifications"
            f" WHERE account_id = %s AND {UNREAD} AND {DELIVERED}",
            (account_id,),
        ).fetchone()[0]
