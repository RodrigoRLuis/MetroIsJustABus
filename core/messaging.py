import os
from typing import Any

from platform_common.events import serialize_event


class EventPublisher:
    exchange = "core.events.v1"

    def __init__(self, connection: Any):
        self.connection = connection

    def publish(self, event: dict[str, Any]) -> None:
        channel = self.connection.channel()
        channel.basic_publish(
            exchange=self.exchange,
            routing_key=event["event_type"],
            body=serialize_event(event),
            properties=self._properties(),
        )

    @staticmethod
    def _properties() -> Any:
        try:
            import pika
            return pika.BasicProperties(
                content_type="application/json",
                delivery_mode=2,
                message_id=os.getenv("PUBLISHER_MESSAGE_ID"),
            )
        except ImportError:
            return None
