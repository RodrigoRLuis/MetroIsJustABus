"""Core's outbox relay: the worker task that publishes committed events from `outbox_events` to
the broker (add-event-publishing TD-002; the publish rules of add-event-delivery-retries TD-002 to
TD-004).

Each event is published in its own transaction and marked published only after the broker
confirmed it. A failure ends the run and leaves the event pending; the worker retries the task on
its backoff (core/worker.py).
"""

import logging
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime, timedelta
from typing import Any

import pika
from pika.exceptions import AMQPConnectionError, AMQPError

from core.database import DependencyUnavailable
from core.messaging import EventPublisher
from core.outbox import Outbox

COMPONENT = "core"
SOCKET_TIMEOUT_SECONDS = 2
BLOCKED_CONNECTION_TIMEOUT_SECONDS = 30
# Bounds how long the other tasks wait during a backlog: one open-ended cancellation writes 4,520
# events, and the purge must still get its turn among them (TD-002).
RUN_LIMIT = 100
# NFR-PRF-03's whole budget: an event still pending after it has already missed the notification
# target. A 4,520-event burst drains well inside it, so the warning means a fault (TD-005).
LAG_WARNING = timedelta(seconds=60)
# Checking once a minute both rate-limits the warning and keeps the query cheap.
LAG_CHECK_INTERVAL = timedelta(seconds=60)

logger = logging.getLogger("core.relay")


class PublishFailed(RuntimeError):
    """The broker did not take an event: unreachable, returned it as unroutable, or did not confirm.

    Carries the event so that the failure can be logged with its identity.
    """

    def __init__(self, event: dict[str, Any], error: Exception):
        super().__init__(f"{event['event_type']} {event['event_id']}: {type(error).__name__}")
        self.event = event
        self.error = error


def log(level: int, message: str, correlation_id: str = "") -> None:
    logger.log(level, message, extra={"component": COMPONENT, "correlation_id": correlation_id})


def broker_parameters(url: str) -> pika.URLParameters:
    parameters = pika.URLParameters(url)
    parameters.socket_timeout = SOCKET_TIMEOUT_SECONDS
    parameters.blocked_connection_timeout = BLOCKED_CONNECTION_TIMEOUT_SECONDS
    # Retries are the worker's own, with its backoff.
    parameters.connection_attempts = 1
    return parameters


class OutboxRelay:
    name = "outbox-relay"
    # Far inside NFR-PRF-03's 60 s for a notification, and cheap: one indexed query when idle.
    interval = 1.0
    # Outages that heal by themselves; the event stays pending meanwhile.
    expected_errors = (PublishFailed, DependencyUnavailable, AMQPError)

    def __init__(
        self,
        connect_database: Callable[[], AbstractContextManager[Any]],
        connect_broker: Callable[[], Any],
        clock: Callable[[], datetime],
        *,
        error_after: int,
    ):
        self.connect_database = connect_database
        self.connect_broker = connect_broker
        self.clock = clock
        # From this many consecutive failed runs, a failure is logged at error level: the
        # worker's threshold for an unhealthy task, passed in by the worker.
        self.error_after = error_after
        self.failures = 0
        self.lag_checked_at: datetime | None = None
        self.connection: Any = None
        self.publisher: EventPublisher | None = None

    def run_once(self, now: datetime) -> bool:
        """Publish pending events, oldest first, until none is left, RUN_LIMIT are published or a
        publish fails. True when the limit was reached, so more may be waiting."""
        published = 0
        try:
            # Before publishing, so it runs even when the publish then fails: an outage is when
            # lag matters.
            self.check_lag(now)
            while published < RUN_LIMIT and self.publish_next():
                published += 1
        except Exception:
            self.failures += 1
            raise
        self.failures = 0
        return published == RUN_LIMIT

    def check_lag(self, now: datetime) -> None:
        """At most once per LAG_CHECK_INTERVAL, warn when the oldest pending event is older than
        LAG_WARNING, naming it by its ids only: its data never reaches the log (TD-005)."""
        if self.lag_checked_at is not None and now - self.lag_checked_at < LAG_CHECK_INTERVAL:
            return
        with self.connect_database() as connection:
            oldest = Outbox(connection).oldest_pending()
        self.lag_checked_at = now
        if oldest is None:
            return
        age = now - oldest["occurred_at"]
        if age > LAG_WARNING:
            log(
                logging.WARNING,
                f"Publishing lags: event {oldest['event_id']} has been pending for"
                f" {int(age.total_seconds())} s.",
                oldest["correlation_id"],
            )

    def publish_next(self) -> bool:
        """Publish the oldest pending event in its own transaction. False when none is pending.

        The event is marked published only after the broker confirmed it; any failure rolls the
        transaction back, so the row stays pending and keeps its place in the order
        (add-event-delivery-retries TD-002).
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
                log(
                    self.failure_level(),
                    f"Publishing {failure}; the event stays pending.",
                    event["correlation_id"],
                )
                raise failure from error
            outbox.mark_published(event["event_id"], self.clock())
        log(
            logging.INFO,
            f"{event['event_type']} {event['event_id']}: published.",
            event["correlation_id"],
        )
        return True

    def failure_level(self) -> int:
        # This failure is the run's, so it counts as one more consecutive failure.
        return logging.ERROR if self.failures + 1 >= self.error_after else logging.WARNING

    def ensure_publisher(self) -> EventPublisher:
        if self.connection is None or not self.connection.is_open:
            self.disconnect()
            try:
                self.connection = self.connect_broker()
            except (AMQPError, OSError) as error:
                name = type(error).__name__
                log(
                    self.failure_level(),
                    f"The broker is unreachable ({name}); the events stay pending.",
                )
                if isinstance(error, AMQPError):
                    raise
                # pika lets socket errors through, such as the gaierror of a broker container
                # whose name no longer resolves: the same outage, not a bug.
                raise AMQPConnectionError(name) from error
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

    def pause(self, seconds: float, otherwise: Callable[[float], Any]) -> None:
        """Wait on the open broker connection, so its AMQP heartbeats are answered; without one,
        wait with `otherwise`."""
        if self.connection is not None and self.connection.is_open:
            try:
                self.connection.sleep(seconds)
                return
            except AMQPError:
                # The next run reconnects.
                self.disconnect()
        otherwise(seconds)
