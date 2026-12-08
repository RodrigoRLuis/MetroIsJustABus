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

    def pending(self) -> list[Any]:
        self.connection.execute(
            "SELECT event_id, event_type, event_version, occurred_at, "
            "producer, correlation_id, data "
            "FROM outbox_events WHERE published_at IS NULL ORDER BY occurred_at"
        )
        return list(self.connection.fetchall())
