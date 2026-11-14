import os
import time
from typing import Any

from platform_common.events import serialize_event


class EventPublisher:
    exchange = "core.events.v1"

    def __init__(self, connection: Any, retries: int = 2, backoff_ms: tuple[int, ...] = (50, 100)):
        self.connection = connection
        self.retries = retries
        self.backoff_ms = backoff_ms

    def publish(self, event: dict[str, Any]) -> bool:
        channel = self.connection.channel()
        if hasattr(channel, "confirm_delivery"):
            channel.confirm_delivery()

        channel.exchange_declare(exchange=self.exchange, exchange_type="topic", durable=True)

        serialized = serialize_event(event)
        props = self._properties(event)

        for attempt in range(self.retries + 1):
            try:
                channel.basic_publish(
                    exchange=self.exchange,
                    routing_key=event["event_type"],
                    body=serialized,
                    properties=props,
                )
                return True
            except Exception:
                if attempt < self.retries:
                    delay = self.backoff_ms[min(attempt, len(self.backoff_ms) - 1)] / 1000.0
                    time.sleep(delay)
                else:
                    raise

    @staticmethod
    def _properties(event: dict[str, Any] | None = None) -> Any:
        try:
            import pika
            return pika.BasicProperties(
                content_type="application/json",
                delivery_mode=2,
                message_id=event.get("event_id") if event else os.getenv("PUBLISHER_MESSAGE_ID"),
                correlation_id=event.get("correlation_id") if event else None,
            )
        except ImportError:
            return None
