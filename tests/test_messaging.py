from core.outbox import Outbox
from notification.consumer import EventConsumer as NotificationConsumer
from ticketing.consumer import EventConsumer as TicketingConsumer


class FakeConnection:
    def __init__(self):
        self.calls = []
        self.rows = []

    def execute(self, query, params=()):
        self.calls.append((query, params))

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


def test_outbox_appends_event_to_same_connection():
    connection = FakeConnection()
    Outbox(connection).append(
        {
            "event_id": "event",
            "event_type": "core.trip.changed",
            "event_version": 1,
            "occurred_at": "2026-01-01T00:00:00+00:00",
            "producer": "core",
            "correlation_id": "correlation",
            "data": {"trip_id": "trip"},
        }
    )
    assert "INSERT INTO outbox_events" in connection.calls[0][0]


def test_consumers_ignore_duplicate_event():
    event = {"event_id": "event-1"}
    for consumer_type in (TicketingConsumer, NotificationConsumer):
        processed: list[str] = []

        def seen(event_id: str) -> bool:
            return event_id in processed

        def process(received: dict[str, str]) -> None:
            processed.append(received["event_id"])

        consumer = consumer_type(process)
        assert consumer.handle(event, seen)
        assert consumer.handle(event, seen)
        assert processed == ["event-1"]
