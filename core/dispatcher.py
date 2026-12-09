"""Core's outbox dispatcher: publishes committed events from `outbox_events` to the broker
(add-event-delivery-retries TD-001 to TD-003).

Run with `python -m core.dispatcher`; `python -m core.dispatcher --healthcheck` is the container's
healthcheck. Core's API never waits on this process or on the broker: it only writes the outbox.
"""

import logging
import signal
import sys
import threading
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from typing import Any

import pika
from pika.exceptions import AMQPError

from core.database import DependencyUnavailable, connect
from core.messaging import EventPublisher
from core.outbox import Outbox
from platform_common import heartbeat
from platform_common.heartbeat import healthy
from platform_common.runtime import ConfigurationError, configure_logging, required_env, retry

COMPONENT = "core"
# The notification delivery row of the project's timeout table, whose first hop this is: retries
# after 1, 2, 4 and 8 s, about 25 s at worst before the process exits and is restarted (TD-003).
ATTEMPTS = 5
BACKOFF_SECONDS = (1, 2, 4, 8)
SOCKET_TIMEOUT_SECONDS = 2
BLOCKED_CONNECTION_TIMEOUT_SECONDS = 30
IDLE_POLL_SECONDS = 1.0
HEARTBEAT_FILE = Path("/tmp/core-dispatcher-alive")

logger = logging.getLogger("core.dispatcher")


class PublishFailed(RuntimeError):
    """The broker did not take an event: unreachable, returned it as unroutable, or did not confirm.

    Carries the event so that the failure can be logged with its identity.
    """

    def __init__(self, event: dict[str, Any], error: Exception):
        super().__init__(f"{event['event_type']} {event['event_id']}: {type(error).__name__}")
        self.event = event
        self.error = error


# Failures worth another attempt: the event stays pending in the outbox meanwhile.
RETRYABLE = (PublishFailed, DependencyUnavailable, AMQPError)


def log(level: int, message: str, correlation_id: str = "") -> None:
    logger.log(level, message, extra={"component": COMPONENT, "correlation_id": correlation_id})


def broker_parameters(url: str) -> pika.URLParameters:
    parameters = pika.URLParameters(url)
    parameters.socket_timeout = SOCKET_TIMEOUT_SECONDS
    parameters.blocked_connection_timeout = BLOCKED_CONNECTION_TIMEOUT_SECONDS
    # Retries are the dispatcher's own, with its backoff.
    parameters.connection_attempts = 1
    return parameters


class Dispatcher:
    def __init__(
        self,
        connect_database: Callable[[], AbstractContextManager[Any]],
        connect_broker: Callable[[], Any],
        clock: Callable[[], datetime],
        *,
        sleep: Callable[[float], None] | None = None,
        heartbeat_file: Path | None = HEARTBEAT_FILE,
        idle_poll: float = IDLE_POLL_SECONDS,
        stop_when_idle: bool = False,
    ):
        self.connect_database = connect_database
        self.connect_broker = connect_broker
        self.clock = clock
        # None: wait with the broker connection's sleep while connected, so AMQP heartbeats flow.
        self.sleep = sleep
        self.heartbeat_file = heartbeat_file
        self.idle_poll = idle_poll
        self.stop_when_idle = stop_when_idle
        self.stop = threading.Event()
        self.connection: Any = None
        self.publisher: EventPublisher | None = None

    def run(self) -> int:
        """Publish until stopped. Returns the exit status: 1 when the retries ran out."""
        try:
            while not self.stop.is_set():
                try:
                    published = retry(
                        self.publish_next,
                        attempts=ATTEMPTS,
                        delays=BACKOFF_SECONDS,
                        retry_on=RETRYABLE,
                        sleep=self.pause,
                    )
                except RETRYABLE as error:
                    log(
                        logging.ERROR,
                        f"{describe(error)} after {ATTEMPTS} attempts; the event stays pending"
                        " and the dispatcher exits.",
                        correlation_of(error),
                    )
                    return 1
                heartbeat.touch(self.heartbeat_file)
                if not published:
                    if self.stop_when_idle:
                        break
                    self.pause(self.idle_poll)
            return 0
        finally:
            self.disconnect()

    def publish_next(self) -> bool:
        """Publish the oldest pending event in its own transaction. False when none is pending.

        The event is marked published only after the broker confirmed it; any failure rolls the
        transaction back, so the row stays pending and keeps its place in the order (TD-002).
        """
        publisher = self.ensure_publisher()
        with self.connect_database() as connection:
            outbox = Outbox(connection)
            event = outbox.claim_next()
            if event is None:
                return False
            try:
                publisher.publish(event)
            except AMQPError as error:
                # The channel or connection may be unusable now: start again from a new one.
                self.disconnect()
                failure = PublishFailed(event, error)
                log(logging.WARNING, f"{describe(failure)}; retrying.", event["correlation_id"])
                raise failure from error
            outbox.mark_published(event["event_id"], self.clock())
        log(
            logging.INFO,
            f"{event['event_type']} {event['event_id']}: published.",
            event["correlation_id"],
        )
        return True

    def ensure_publisher(self) -> EventPublisher:
        if self.connection is None or not self.connection.is_open:
            self.disconnect()
            try:
                self.connection = self.connect_broker()
            except AMQPError:
                log(logging.WARNING, "The broker is unreachable; retrying.")
                raise
            self.publisher = EventPublisher(self.connection)
        assert self.publisher is not None
        return self.publisher

    def disconnect(self) -> None:
        connection, self.connection, self.publisher = self.connection, None, None
        if connection is None:
            return
        try:
            if connection.is_open:
                connection.close()
        except AMQPError:
            pass

    def pause(self, seconds: float) -> None:
        if self.sleep is not None:
            self.sleep(seconds)
        elif self.connection is not None and self.connection.is_open:
            self.connection.sleep(seconds)
        else:
            time.sleep(seconds)


def describe(error: BaseException) -> str:
    if isinstance(error, PublishFailed):
        return f"Publishing {error}"
    if isinstance(error, DependencyUnavailable):
        return "The core database is unavailable"
    return f"The broker is unreachable ({type(error).__name__})"


def correlation_of(error: BaseException) -> str:
    return error.event["correlation_id"] if isinstance(error, PublishFailed) else ""


def utc_clock() -> datetime:
    return datetime.now(timezone.utc)


def install_signal_handlers(dispatcher: Dispatcher) -> None:
    # Compose stops a container with SIGTERM: finish the current event, then close the connection.
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: dispatcher.stop.set())


def main(argv: list[str]) -> int:
    if argv == ["--healthcheck"]:
        return 0 if healthy(HEARTBEAT_FILE) else 1
    configure_logging(COMPONENT)
    # pika's own INFO lines would repeat every connection attempt.
    logging.getLogger("pika").setLevel(logging.WARNING)
    try:
        # The URLs are never logged: both carry passwords.
        database_url = required_env("CORE_DATABASE_URL")
        broker_url = required_env("RABBITMQ_URL")
    except ConfigurationError as error:
        log(logging.ERROR, str(error))
        return 1
    dispatcher = Dispatcher(
        partial(connect, database_url),
        lambda: pika.BlockingConnection(broker_parameters(broker_url)),
        utc_clock,
    )
    install_signal_handlers(dispatcher)
    log(logging.INFO, f"Core outbox dispatcher publishing to {EventPublisher.exchange}.")
    try:
        return dispatcher.run()
    except Exception as error:
        name = type(error).__name__
        log(logging.ERROR, f"The dispatcher stopped on an unexpected error ({name}).")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
