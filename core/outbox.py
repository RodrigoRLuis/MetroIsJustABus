from datetime import datetime, timezone
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from core.database import DependencyUnavailable
from platform_common.events import validate_event


class Outbox:
    def __init__(self, connection: Any):
        self.connection = connection

    def append(self, event: dict[str, Any]) -> None:
        """Write the event on the caller's connection, in the caller's transaction (invariant 6).

        Any database error becomes DependencyUnavailable (503): the caller's transaction is then
        rolled back, so the state change and its event are stored together or not at all.
        """
        validate_event(event)
        try:
            self.connection.execute(
                """
                INSERT INTO outbox_events
                  (event_id, event_type, event_version, occurred_at, producer, correlation_id, data)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    event["event_id"],
                    event["event_type"],
                    event["event_version"],
                    event["occurred_at"],
                    event["producer"],
                    event["correlation_id"],
                    Jsonb(event["data"]),
                ),
            )
        except psycopg.Error as error:
            raise DependencyUnavailable("The core outbox could not be written.") from error

    def claim_next(self) -> dict[str, Any] | None:
        """Lock and return the oldest unpublished event or None (add-event-delivery-retries TD-002).

        Ordered by instant, so a change of clocks cannot reorder events. SKIP LOCKED lets a second
        dispatcher, during a deploy overlap, take the next row instead of waiting or publishing the
        same one. The lock lasts until the caller's transaction ends.
        """
        row = self.connection.execute(
            """
            SELECT event_id, event_type, event_version, occurred_at,
                   producer, correlation_id, data
            FROM outbox_events
            WHERE published_at IS NULL
            ORDER BY occurred_at, event_id
            LIMIT 1
            FOR UPDATE SKIP LOCKED
            """
        ).fetchone()
        if row is None:
            return None
        event_id, event_type, event_version, occurred_at, producer, correlation_id, data = row
        return {
            "event_id": str(event_id),
            "event_type": event_type,
            "event_version": event_version,
            "occurred_at": occurred_at.astimezone(timezone.utc).isoformat(),
            "producer": producer,
            "correlation_id": correlation_id,
            "data": data,
        }

    def oldest_pending(self) -> dict[str, Any] | None:
        """The identity and age of the oldest unpublished event, without locking it, for the
        relay's lag check (add-event-publishing TD-005). Served by the 009 partial index."""
        row = self.connection.execute(
            """
            SELECT event_id, correlation_id, occurred_at
            FROM outbox_events
            WHERE published_at IS NULL
            ORDER BY occurred_at, event_id
            LIMIT 1
            """
        ).fetchone()
        if row is None:
            return None
        event_id, correlation_id, occurred_at = row
        return {
            "event_id": str(event_id),
            "correlation_id": correlation_id,
            "occurred_at": occurred_at,
        }

    def purge_published(self, cutoff: datetime, limit: int) -> int:
        """Delete at most `limit` events published before `cutoff`, oldest first; the number
        deleted (add-event-publishing TD-004).

        A pending event is never deleted: its published_at is NULL, and NULL < cutoff is never
        true. Nor does the purge wait on the relay, which locks only pending rows. The 011 index
        serves the range.
        """
        return self.connection.execute(
            """
            DELETE FROM outbox_events WHERE event_id IN (
              SELECT event_id FROM outbox_events
              WHERE published_at < %s
              ORDER BY published_at
              LIMIT %s)
            """,
            (cutoff, limit),
        ).rowcount

    def mark_published(self, event_id: str, at: datetime) -> None:
        self.connection.execute(
            "UPDATE outbox_events SET published_at = %s WHERE event_id = %s", (at, event_id)
        )
