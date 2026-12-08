import os
from typing import Any

from platform_common.events import serialize_event


class EventPublisher:
    """Publish validated Core events to the pre-declared RabbitMQ exchange."""

    exchange = "core.events.v1"

    def __init__(self, connection: Any):
        self.connection = connection
        self._channel: Any = None

    def channel(self) -> Any:
        if self._channel is None:
            self._channel = self.connection.channel()
            # Publisher confirms: basic_publish returns only once the broker has the message.
            self._channel.confirm_delivery()
        return self._channel

    def publish(self, event: dict[str, Any]) -> None:
        body = serialize_event(event)
        self.channel().basic_publish(
            exchange=self.exchange,
            routing_key=event["event_type"],
            body=body,
            properties=self._properties(),
            mandatory=True,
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
