import os
from typing import Any

from platform_common.events import serialize_event

TICKETING_QUEUE = "ticketing.core-events.v1"
NOTIFICATION_QUEUE = "notification.core-events.v1"

TRIP_CHANGE_EVENTS = (
    "core.trip.updated",
    "core.trip.delayed",
    "core.trip.cancelled",
    "core.trip.diverted",
    "core.trip.withdrawn",
    "core.trip.reinstated",
)

# Each queue is bound to exactly the event types whose contract lists its consumer (x-consumers in
# contracts/events/, TD-013). Notification does not get core.trip.scheduled: a schedule publish
# emits one per generated trip, and that burst must not queue ahead of disruptions.
QUEUE_BINDINGS: dict[str, tuple[str, ...]] = {
    TICKETING_QUEUE: ("core.trip.scheduled", *TRIP_CHANGE_EVENTS),
    NOTIFICATION_QUEUE: (
        "core.stop.created",
        "core.stop.updated",
        "core.stop.deactivated",
        "core.line.created",
        "core.line.updated",
        "core.line.deactivated",
        "core.schedule.published",
        "core.schedule.withdrawn",
        *TRIP_CHANGE_EVENTS,
        "core.disruption.registered",
        "core.disruption.updated",
        "core.disruption.resolved",
        "core.disruption.withdrawn",
        "core.account.deleted",
    ),
}

# Earlier releases bound both queues with this key, so every consumer received every event.
CATCH_ALL = "#"


class EventPublisher:
    exchange = "core.events.v1"
    bindings = QUEUE_BINDINGS

    def __init__(self, connection: Any):
        self.connection = connection
        self._channel: Any = None
        self._declared = False

    def declare_topology(self) -> None:
        """Declare exchange, durable queues and their bindings; safe to repeat."""
        channel = self.channel()
        channel.exchange_declare(exchange=self.exchange, exchange_type="topic", durable=True)
        for queue, event_types in self.bindings.items():
            channel.queue_declare(queue=queue, durable=True)
            self._remove_catch_all(queue)
            for event_type in event_types:
                channel.queue_bind(queue=queue, exchange=self.exchange, routing_key=event_type)
        self._declared = True

    def _remove_catch_all(self, queue: str) -> None:
        # A separate channel, because a broker may close a channel with 404 NOT_FOUND when the
        # binding to remove does not exist; that only means there is nothing left to clean up.
        channel = self.connection.channel()
        try:
            channel.queue_unbind(queue=queue, exchange=self.exchange, routing_key=CATCH_ALL)
        except Exception as error:
            if getattr(error, "reply_code", None) != 404:
                raise
        finally:
            if channel.is_open:
                channel.close()

    def channel(self) -> Any:
        if self._channel is None:
            self._channel = self.connection.channel()
            # Publisher confirms: basic_publish returns only once the broker has the message.
            self._channel.confirm_delivery()
        return self._channel

    def publish(self, event: dict[str, Any]) -> None:
        if not self._declared:
            self.declare_topology()
        self.channel().basic_publish(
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
