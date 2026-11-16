"""Notification worker: consumes core events and delivers pending notifications."""

import logging
import os
import signal
import time
from typing import Any, Callable

import pika
import pika.exceptions

from notification.channels import default_channels
from notification.domain import InvalidEvent, parse_event, utc_now
from notification.repository import open_repository
from notification.services import DeliveryService, EventProcessor
from platform_common.runtime import configure_logging, required_env

EXCHANGE = "core.events.v1"
DEFAULT_QUEUE = "notification.core-events.v1"
ROUTING_KEY = "core.#"
TICK_SECONDS = 1.0
RECONNECT_BACKOFF_SECONDS = (1, 2, 4, 8)

logger = logging.getLogger("notification")


def _log(level: int, message: str, correlation_id: str = "") -> None:
    logger.log(
        level, message, extra={"component": "notification", "correlation_id": correlation_id}
    )


def open_channel(connection: Any, queue: str) -> Any:
    """Use the queue as the broker has it; declare it only when nobody has yet.

    Another change owns the broker topology and may declare this queue with dead-letter
    arguments. Redeclaring it with different arguments would be refused by the broker.
    """
    channel = connection.channel()
    try:
        channel.queue_declare(queue=queue, passive=True)
    except pika.exceptions.ChannelClosedByBroker:
        # The broker closes the channel when the queue does not exist.
        channel = connection.channel()
        channel.exchange_declare(exchange=EXCHANGE, exchange_type="topic", durable=True)
        channel.queue_declare(queue=queue, durable=True)
        channel.queue_bind(exchange=EXCHANGE, queue=queue, routing_key=ROUTING_KEY)
    channel.basic_qos(prefetch_count=10)
    return channel


class Worker:
    def __init__(
        self,
        connect: Callable[[], Any],
        process_event: Callable[[dict[str, Any]], Any],
        deliver_due: Callable[[], Any],
        queue: str = DEFAULT_QUEUE,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.connect = connect
        self.process_event = process_event
        self.deliver_due = deliver_due
        self.queue = queue
        self.sleep = sleep
        self.failures = 0

    def run(self, should_stop: Callable[[], bool] = lambda: False) -> None:
        while not should_stop():
            try:
                connection = self.connect()
                try:
                    self._consume(open_channel(connection, self.queue), should_stop)
                finally:
                    self._close(connection)
            except Exception as error:
                # Unacknowledged events go back to the queue when the connection drops, so
                # nothing is lost. Pending notifications do not need the broker: keep delivering.
                _log(logging.WARNING, f"event consumption interrupted: {type(error).__name__}")
                self._deliver()
                delay = RECONNECT_BACKOFF_SECONDS[
                    min(self.failures, len(RECONNECT_BACKOFF_SECONDS) - 1)
                ]
                self.failures += 1
                self.sleep(delay)

    def _consume(self, channel: Any, should_stop: Callable[[], bool]) -> None:
        _log(logging.INFO, f"consuming {self.queue}")
        for method, _properties, body in channel.consume(
            self.queue, inactivity_timeout=TICK_SECONDS
        ):
            if method is not None:
                self.handle(channel, method.delivery_tag, body)
            self.failures = 0
            self._deliver()
            if should_stop():
                break
        channel.cancel()

    def handle(self, channel: Any, delivery_tag: Any, body: bytes) -> None:
        try:
            event = parse_event(body)
        except InvalidEvent as error:
            # Redelivery cannot fix a malformed message. The body is not logged.
            _log(logging.ERROR, f"rejected malformed event: {error}")
            channel.basic_reject(delivery_tag=delivery_tag, requeue=False)
            return
        # Acknowledge only after the outcome is committed. If this raises, the event stays
        # unacknowledged and the broker redelivers it.
        created = self.process_event(event)
        channel.basic_ack(delivery_tag=delivery_tag)
        _log(
            logging.INFO,
            f"processed {event['event_type']} {event['event_id']}: {created} notifications",
            event["correlation_id"],
        )

    def _deliver(self) -> None:
        try:
            self.deliver_due()
        except Exception as error:
            _log(logging.WARNING, f"delivery pass failed: {type(error).__name__}")

    @staticmethod
    def _close(connection: Any) -> None:
        try:
            connection.close()
        except Exception:
            pass


def main() -> None:
    configure_logging("notification")
    # pika logs every connection step at INFO, without our component or correlation id.
    logging.getLogger("pika").setLevel(logging.WARNING)
    broker_url = required_env("RABBITMQ_URL")
    required_env("NOTIFICATION_DATABASE_URL")
    channels = default_channels()

    def connect() -> Any:
        parameters = pika.URLParameters(broker_url)
        parameters.socket_timeout = 2
        return pika.BlockingConnection(parameters)

    def process_event(event: dict[str, Any]) -> int:
        with open_repository() as repository:
            return EventProcessor(repository, utc_now).process(event)

    def deliver_due() -> int:
        with open_repository() as repository:
            return DeliveryService(repository, channels, utc_now).deliver_due()

    stopping = False

    def stop(_signum: int, _frame: Any) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    Worker(
        connect,
        process_event,
        deliver_due,
        queue=os.getenv("NOTIFICATION_EVENTS_QUEUE", DEFAULT_QUEUE),
    ).run(lambda: stopping)


if __name__ == "__main__":
    main()
