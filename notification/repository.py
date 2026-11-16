"""Persistence for the notification database. The only module with SQL."""

from contextlib import contextmanager
from datetime import datetime
from typing import Any, Iterator
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from notification.domain import Conflict
from platform_common.db import transaction
from platform_common.runtime import required_env

CONNECT_TIMEOUT_SECONDS = 2


class DependencyUnavailable(Exception):
    """The notification database cannot be reached."""


def _plain(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {key: str(value) if isinstance(value, UUID) else value for key, value in row.items()}


class PostgresRepository:
    def __init__(self, connection: psycopg.Connection):
        self.connection = connection

    def transaction(self) -> Any:
        return transaction(self.connection)

    def _one(self, query: str, params: tuple[Any, ...]) -> dict[str, Any] | None:
        return _plain(self.connection.execute(query, params).fetchone())

    def _all(self, query: str, params: tuple[Any, ...]) -> list[dict[str, Any]]:
        return [_plain(row) for row in self.connection.execute(query, params).fetchall()]

    # Subscriptions

    def add_subscription(
        self, subscription_id: str, account_id: str, target_type: str, target_id: str, now: datetime
    ) -> dict[str, Any] | None:
        return self._one(
            """
            INSERT INTO subscriptions
              (subscription_id, account_id, target_type, target_id, active, created_at, updated_at)
            VALUES (%s, %s, %s, %s, TRUE, %s, %s)
            ON CONFLICT ON CONSTRAINT subscriptions_account_target_key DO NOTHING
            RETURNING *
            """,
            (subscription_id, account_id, target_type, target_id, now, now),
        )

    def list_subscriptions(self, account_id: str) -> list[dict[str, Any]]:
        return self._all(
            "SELECT * FROM subscriptions WHERE account_id = %s "
            "ORDER BY created_at DESC, subscription_id",
            (account_id,),
        )

    def update_subscription(
        self, account_id: str, subscription_id: str, changes: dict[str, Any], now: datetime
    ) -> dict[str, Any] | None:
        try:
            return self._one(
                """
                UPDATE subscriptions
                SET target_type = COALESCE(%s, target_type),
                    target_id = COALESCE(%s, target_id),
                    active = COALESCE(%s, active),
                    updated_at = %s
                WHERE account_id = %s AND subscription_id = %s
                RETURNING *
                """,
                (
                    changes.get("target_type"),
                    changes.get("target_id"),
                    changes.get("active"),
                    now,
                    account_id,
                    subscription_id,
                ),
            )
        except psycopg.errors.UniqueViolation as error:
            raise Conflict() from error

    def delete_subscription(self, account_id: str, subscription_id: str) -> bool:
        cursor = self.connection.execute(
            "DELETE FROM subscriptions WHERE account_id = %s AND subscription_id = %s",
            (account_id, subscription_id),
        )
        return cursor.rowcount == 1

    # Preferences

    def get_preferences(self, account_id: str) -> dict[str, Any] | None:
        return self._one(
            "SELECT channels, event_categories FROM notification_preferences WHERE account_id = %s",
            (account_id,),
        )

    def put_preferences(
        self, account_id: str, channels: dict[str, bool], event_categories: list[str], now: datetime
    ) -> None:
        self.connection.execute(
            """
            INSERT INTO notification_preferences
              (account_id, channels, event_categories, updated_at)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (account_id) DO UPDATE
            SET channels = EXCLUDED.channels,
                event_categories = EXCLUDED.event_categories,
                updated_at = EXCLUDED.updated_at
            """,
            (account_id, Jsonb(channels), Jsonb(event_categories), now),
        )

    def preferences_for(self, account_ids: list[str]) -> dict[str, dict[str, Any]]:
        rows = self._all(
            "SELECT account_id, channels, event_categories FROM notification_preferences "
            "WHERE account_id = ANY(%s::uuid[])",
            (account_ids,),
        )
        return {row["account_id"]: row for row in rows}

    # Event processing

    def record_event(self, event_id: str, now: datetime) -> bool:
        """False when the event was already processed. Concurrent callers block on the key."""
        row = self._one(
            "INSERT INTO processed_events (event_id, processed_at) VALUES (%s, %s) "
            "ON CONFLICT (event_id) DO NOTHING RETURNING event_id",
            (event_id, now),
        )
        return row is not None

    def advance_subject(self, subject_key: str, occurred_at: datetime) -> bool:
        """False when a newer event about the same subject was already processed."""
        row = self._one(
            """
            INSERT INTO event_subjects (subject_key, last_occurred_at) VALUES (%s, %s)
            ON CONFLICT (subject_key) DO UPDATE SET last_occurred_at = EXCLUDED.last_occurred_at
            WHERE event_subjects.last_occurred_at <= EXCLUDED.last_occurred_at
            RETURNING subject_key
            """,
            (subject_key, occurred_at),
        )
        return row is not None

    def matching_accounts(self, refs: set[tuple[str, str]]) -> list[str]:
        if not refs:
            return []
        by_type = {
            target_type: [target_id for kind, target_id in refs if kind == target_type]
            for target_type in ("line", "stop", "trip")
        }
        rows = self._all(
            """
            SELECT DISTINCT account_id FROM subscriptions
            WHERE active AND (
                (target_type = 'line' AND target_id = ANY(%s::uuid[]))
                OR (target_type = 'stop' AND target_id = ANY(%s::uuid[]))
                OR (target_type = 'trip' AND target_id = ANY(%s::uuid[]))
            )
            ORDER BY account_id
            """,
            (by_type["line"], by_type["stop"], by_type["trip"]),
        )
        return [row["account_id"] for row in rows]

    def add_notification(self, notification: dict[str, Any]) -> bool:
        row = self._one(
            """
            INSERT INTO notifications
              (notification_id, account_id, event_id, event_type, category, data, channel, status,
               attempts, next_attempt_at, occurred_at, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'pending', 0, %s, %s, %s)
            ON CONFLICT ON CONSTRAINT notifications_account_event_channel_key DO NOTHING
            RETURNING notification_id
            """,
            (
                notification["notification_id"],
                notification["account_id"],
                notification["event_id"],
                notification["event_type"],
                notification["category"],
                Jsonb(notification["data"]),
                notification["channel"],
                notification["next_attempt_at"],
                notification["occurred_at"],
                notification["created_at"],
            ),
        )
        return row is not None

    # Delivery

    def claim_due(self, now: datetime, limit: int) -> list[dict[str, Any]]:
        """Lock due notifications until the transaction ends; other workers skip them."""
        return self._all(
            """
            SELECT * FROM notifications
            WHERE status = 'pending' AND next_attempt_at <= %s
            ORDER BY next_attempt_at, notification_id
            LIMIT %s
            FOR UPDATE SKIP LOCKED
            """,
            (now, limit),
        )

    def mark_delivered(self, notification_id: str, attempts: int, now: datetime) -> None:
        self.connection.execute(
            "UPDATE notifications SET status = 'delivered', attempts = %s, delivered_at = %s, "
            "last_error = NULL WHERE notification_id = %s AND status = 'pending'",
            (attempts, now, notification_id),
        )

    def mark_retry(
        self, notification_id: str, attempts: int, next_attempt_at: datetime, error: str
    ) -> None:
        self.connection.execute(
            "UPDATE notifications SET attempts = %s, next_attempt_at = %s, last_error = %s "
            "WHERE notification_id = %s AND status = 'pending'",
            (attempts, next_attempt_at, error, notification_id),
        )

    def mark_failed(self, notification_id: str, attempts: int, error: str) -> None:
        self.connection.execute(
            "UPDATE notifications SET status = 'failed', attempts = %s, last_error = %s "
            "WHERE notification_id = %s AND status = 'pending'",
            (attempts, error, notification_id),
        )

    # History

    def list_notifications(self, account_id: str, limit: int, offset: int) -> list[dict[str, Any]]:
        return self._all(
            "SELECT * FROM notifications WHERE account_id = %s "
            "ORDER BY created_at DESC, notification_id LIMIT %s OFFSET %s",
            (account_id, limit, offset),
        )

    def get_notification(self, account_id: str, notification_id: str) -> dict[str, Any] | None:
        return self._one(
            "SELECT * FROM notifications WHERE account_id = %s AND notification_id = %s",
            (account_id, notification_id),
        )


@contextmanager
def open_repository(url: str | None = None) -> Iterator[PostgresRepository]:
    """One connection per unit of work, closed when the block ends."""
    try:
        connection = psycopg.connect(
            url or required_env("NOTIFICATION_DATABASE_URL"),
            connect_timeout=CONNECT_TIMEOUT_SECONDS,
            row_factory=dict_row,
        )
    except psycopg.OperationalError as error:
        raise DependencyUnavailable() from error
    try:
        yield PostgresRepository(connection)
    except psycopg.OperationalError as error:
        raise DependencyUnavailable() from error
    finally:
        connection.close()
