"""Persistence of subscriptions and preferences: SQL only, no business rules."""

import uuid
from typing import Any

import psycopg
from psycopg.rows import dict_row

from notification.subscriptions.service import SubscriptionAlreadyExists
from notification.subscriptions.windows import TimeWindow

COLUMNS = "id, target_type, target_id, active, created_at, updated_at"
INSERT_WINDOW = (
    "INSERT INTO notification_time_windows (account_id, position, days, start_time, end_time)"
    " VALUES (%s, %s, %s::text[], %s, %s)"
)


class SubscriptionRepository:
    def __init__(self, connection: psycopg.Connection):
        self.connection = connection

    def rows(self, query: str, params: tuple[Any, ...]) -> psycopg.Cursor[dict[str, Any]]:
        return self.connection.cursor(row_factory=dict_row).execute(query, params)

    def lock_account(self, account_id: uuid.UUID) -> None:
        # Released at commit or rollback.
        self.connection.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s::text, 0))", (str(account_id),)
        )

    def count_subscriptions(self, account_id: uuid.UUID) -> int:
        row = self.connection.execute(
            "SELECT count(*) FROM subscriptions WHERE account_id = %s", (account_id,)
        ).fetchone()
        return row[0]

    def has_subscription(
        self, account_id: uuid.UUID, target_type: str, target_id: uuid.UUID
    ) -> bool:
        row = self.connection.execute(
            "SELECT 1 FROM subscriptions"
            " WHERE account_id = %s AND target_type = %s AND target_id = %s",
            (account_id, target_type, target_id),
        ).fetchone()
        return row is not None

    def insert_subscription(
        self, account_id: uuid.UUID, target_type: str, target_id: uuid.UUID
    ) -> dict[str, Any]:
        try:
            return self.rows(
                "INSERT INTO subscriptions (account_id, target_type, target_id)"
                f" VALUES (%s, %s, %s) RETURNING {COLUMNS}",
                (account_id, target_type, target_id),
            ).fetchone()
        except psycopg.errors.UniqueViolation as error:
            raise SubscriptionAlreadyExists(str(target_id)) from error

    def list_subscriptions(self, account_id: uuid.UUID) -> list[dict[str, Any]]:
        return self.rows(
            f"SELECT {COLUMNS} FROM subscriptions WHERE account_id = %s"
            " ORDER BY created_at DESC, id",
            (account_id,),
        ).fetchall()

    def set_active(
        self, account_id: uuid.UUID, subscription_id: uuid.UUID, active: bool
    ) -> dict[str, Any] | None:
        return self.rows(
            "UPDATE subscriptions SET active = %s, updated_at = now()"
            f" WHERE id = %s AND account_id = %s RETURNING {COLUMNS}",
            (active, subscription_id, account_id),
        ).fetchone()

    def delete_subscription(self, account_id: uuid.UUID, subscription_id: uuid.UUID) -> bool:
        cursor = self.connection.execute(
            "DELETE FROM subscriptions WHERE id = %s AND account_id = %s",
            (subscription_id, account_id),
        )
        return cursor.rowcount == 1

    def find_preferences(self, account_id: uuid.UUID) -> list[str] | None:
        row = self.connection.execute(
            "SELECT event_types FROM notification_preferences WHERE account_id = %s",
            (account_id,),
        ).fetchone()
        return None if row is None else row[0]

    def save_preferences(self, account_id: uuid.UUID, event_types: list[str]) -> list[str]:
        # One statement, so a retried or concurrent replacement leaves exactly one row (TD-006).
        row = self.connection.execute(
            "INSERT INTO notification_preferences (account_id, event_types)"
            " VALUES (%s, %s::text[])"
            " ON CONFLICT (account_id) DO UPDATE"
            " SET event_types = EXCLUDED.event_types, updated_at = now()"
            " RETURNING event_types",
            (account_id, event_types),
        ).fetchone()
        return row[0]

    def find_time_windows(self, account_id: uuid.UUID) -> list[TimeWindow]:
        rows = self.connection.execute(
            "SELECT days, start_time, end_time FROM notification_time_windows"
            " WHERE account_id = %s ORDER BY position",
            (account_id,),
        ).fetchall()
        return [TimeWindow(tuple(days), start, end) for days, start, end in rows]

    def save_time_windows(
        self, account_id: uuid.UUID, windows: list[TimeWindow]
    ) -> list[TimeWindow]:
        # Replaced whole, in the caller's transaction, after the account's lock (TD-005).
        self.connection.execute(
            "DELETE FROM notification_time_windows WHERE account_id = %s", (account_id,)
        )
        with self.connection.cursor() as cursor:
            cursor.executemany(
                INSERT_WINDOW,
                [
                    (account_id, position, list(window.days), window.start, window.end)
                    for position, window in enumerate(windows)
                ],
            )
        return self.find_time_windows(account_id)
