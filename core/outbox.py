from typing import Any


class Outbox:
    def __init__(self, connection: Any):
        self.connection = connection

    def append(self, event: dict[str, Any]) -> None:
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
                event["data"],
            ),
        )

    def pending(self) -> list[Any]:
        self.connection.execute(
            "SELECT event_id, event_type, event_version, occurred_at, "
            "producer, correlation_id, data "
            "FROM outbox_events WHERE published_at IS NULL ORDER BY occurred_at"
        )
        return list(self.connection.fetchall())
