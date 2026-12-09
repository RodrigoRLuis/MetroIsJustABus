from typing import Any

import pika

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
            properties=pika.BasicProperties(
                content_type="application/json",
                # Persistent: the message survives a broker restart once confirmed.
                delivery_mode=2,
                # The broker-side identity, for inspection and tracing; consumers still deduplicate
                # on the event_id of the body, which the contract defines (TD-004).
                message_id=str(event["event_id"]),
                correlation_id=event["correlation_id"],
                # For the management UI and tracing only; consumers route and validate by the
                # envelope, so this is not part of the contract (add-event-publishing TD-003).
                type=event["event_type"],
            ),
            mandatory=True,
        )
