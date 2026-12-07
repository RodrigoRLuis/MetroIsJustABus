"""Notification's event worker: consumes core events from notification's queue and applies each one
once (add-core-event-consumer TD-001, TD-003, TD-005, TD-007).

Run with `python -m notification.worker`; `python -m notification.worker --healthcheck` is the
container's healthcheck.
"""

import logging
import os
import signal
import sys
import threading
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

import pika
from pika.exceptions import AMQPChannelError, AMQPConnectionError

from notification.events.contract import Event, MalformedEvent, load_contracts, parse
from notification.events.repository import EventRepository
from notification.events.service import EventService, Result
from platform_common import db
from platform_common.runtime import ConfigurationError, configure_logging, required_env, retry

COMPONENT = "notification"
# The notification delivery row of the project's timeout table: 2 s per attempt, then retries after
# 1, 2, 4 and 8 s, about 25 s at worst (TD-005).
ATTEMPTS = 5
BACKOFF_SECONDS = (1, 2, 4, 8)
STATEMENT_TIMEOUT_MS = 2000
SOCKET_TIMEOUT_SECONDS = 2
BLOCKED_CONNECTION_TIMEOUT_SECONDS = 30
# Touched on every wait for a message and after every event, never on connecting; stale after 15 s
# means no progress.
HEARTBEAT_FILE = Path("/tmp/notification-worker-alive")
HEARTBEAT_MAX_AGE_SECONDS = 15
IDLE_TICK_SECONDS = 1.0

logger = logging.getLogger("notification.worker")


class DatabaseUnavailable(RuntimeError):
    """Every database attempt for an event failed; the event is back in the queue."""


def handle_event(database_url: str, event: Event) -> Result:
    """One transaction per event: the processed record and the effect commit together (TD-003)."""
    with db.connect(
        database_url, COMPONENT, statement_timeout_ms=STATEMENT_TIMEOUT_MS
    ) as connection:
        return EventService(EventRepository(connection)).handle(event)


def broker_parameters(url: str) -> pika.URLParameters:
    parameters = pika.URLParameters(url)
    parameters.socket_timeout = SOCKET_TIMEOUT_SECONDS
    parameters.blocked_connection_timeout = BLOCKED_CONNECTION_TIMEOUT_SECONDS
    # Retries are the worker's own, with its backoff.
    parameters.connection_attempts = 1
    return parameters


def log(level: int, message: str, correlation_id: str = "") -> None:
    logger.log(level, message, extra={"component": COMPONENT, "correlation_id": correlation_id})


class Worker:
    def __init__(
        self,
        connect_broker: Callable[[], Any],
        handle: Callable[[Event], Result],
        *,
        queue: str | None = None,
        sleep: Callable[[float], None] | None = None,
        heartbeat: Path | None = HEARTBEAT_FILE,
        idle_tick: float = IDLE_TICK_SECONDS,
        stop_when_idle: bool = False,
    ):
        self.contracts = load_contracts()
        self.connect_broker = connect_broker
        self.handle = handle
        self.queue = queue or self.contracts.queue
        # None: the broker connection's sleep while connected, so heartbeats keep flowing.
        self.sleep = sleep
        self.heartbeat = heartbeat
        self.idle_tick = idle_tick
        self.stop_when_idle = stop_when_idle
        self.stop = threading.Event()
        self.sessions_without_progress = 0

    def run(self) -> int:
        """Consume until stopped. Returns the process exit status: 1 when retries are exhausted."""
        while not self.stop.is_set():
            try:
                connection = retry(
                    self.connect_broker,
                    attempts=ATTEMPTS,
                    delays=BACKOFF_SECONDS,
                    retry_on=(AMQPConnectionError,),
                    sleep=self.sleep or time.sleep,
                )
            except AMQPConnectionError:
                log(logging.ERROR, "The broker is unreachable after every attempt; exiting.")
                return 1
            try:
                self.consume(connection)
            except (AMQPConnectionError, AMQPChannelError) as error:
                # The unacknowledged event, if any, comes back from the broker (TD-003).
                self.sessions_without_progress += 1
                if self.sessions_without_progress >= ATTEMPTS:
                    log(logging.ERROR, "The broker keeps closing the connection; exiting.")
                    return 1
                log(logging.WARNING, f"Lost the broker connection ({type(error).__name__}).")
            except DatabaseUnavailable:
                return 1
            finally:
                close(connection)
        return 0

    def consume(self, connection: Any) -> None:
        channel = connection.channel()
        # The same durable queue core declares, without bindings: routing is core's (TD-009).
        channel.queue_declare(queue=self.queue, durable=True)
        channel.basic_qos(prefetch_count=1)
        # No heartbeat on connecting: a worker that restarts into the same failure keeps the old one
        # and stays unhealthy (TD-007). The first wait for a message, within a second, touches it.
        for method, _properties, body in channel.consume(
            self.queue, inactivity_timeout=self.idle_tick
        ):
            self.sessions_without_progress = 0
            if method is not None:
                self.process(connection, channel, method.delivery_tag, body)
            elif self.stop_when_idle:
                self.stop.set()
            self.touch()
            if self.stop.is_set():
                break
        channel.cancel()

    def process(self, connection: Any, channel: Any, delivery_tag: int, body: bytes) -> None:
        try:
            event = parse(body, self.contracts)
        except MalformedEvent as error:
            # Requeueing would bring it straight back and block the queue (TD-002).
            channel.basic_reject(delivery_tag=delivery_tag, requeue=False)
            event_id = error.event_id or "unknown"
            log(
                logging.ERROR,
                f"Rejected a malformed message (event {event_id}): {error.reason}",
                error.correlation_id,
            )
            return
        name = f"{event.event_type} {event.event_id}"
        try:
            result = retry(
                partial(self.handle, event),
                attempts=ATTEMPTS,
                delays=BACKOFF_SECONDS,
                retry_on=(db.DependencyUnavailable,),
                sleep=self.sleep or connection.sleep,
            )
        except db.DependencyUnavailable:
            channel.basic_nack(delivery_tag=delivery_tag, requeue=True)
            log(
                logging.ERROR,
                f"{name}: the database is unavailable after {ATTEMPTS} attempts;"
                " the event is back in the queue and the worker exits.",
                event.correlation_id,
            )
            raise DatabaseUnavailable(name) from None
        except Exception as error:
            # A bug, since the event passed its contract: keep the event, do not lose it (TD-005).
            channel.basic_nack(delivery_tag=delivery_tag, requeue=True)
            log(
                logging.ERROR,
                f"{name}: processing failed ({type(error).__name__});"
                " the event is back in the queue and the worker exits.",
                event.correlation_id,
            )
            raise
        # Only after the commit inside handle (TD-003).
        channel.basic_ack(delivery_tag=delivery_tag)
        log(logging.INFO, f"{name}: {result.describe()}", event.correlation_id)

    def touch(self) -> None:
        if self.heartbeat is not None:
            self.heartbeat.touch()


def close(connection: Any) -> None:
    try:
        if connection.is_open:
            connection.close()
    except (AMQPConnectionError, AMQPChannelError):
        pass


def healthy(
    heartbeat: Path = HEARTBEAT_FILE,
    now: Callable[[], float] = time.time,
    max_age: float = HEARTBEAT_MAX_AGE_SECONDS,
) -> bool:
    try:
        return now() - heartbeat.stat().st_mtime < max_age
    except FileNotFoundError:
        return False


def install_signal_handlers(worker: Worker) -> None:
    # Compose stops a container with SIGTERM: finish the current event, then close the connection.
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: worker.stop.set())


def main(argv: list[str]) -> int:
    if argv == ["--healthcheck"]:
        return 0 if healthy(HEARTBEAT_FILE) else 1
    configure_logging(COMPONENT)
    # pika's own INFO lines would repeat every connection attempt.
    logging.getLogger("pika").setLevel(logging.WARNING)
    try:
        # The URLs are never logged: both carry passwords.
        broker_url = required_env("RABBITMQ_URL")
        database_url = required_env("NOTIFICATION_DATABASE_URL")
    except ConfigurationError as error:
        log(logging.ERROR, str(error))
        return 1
    worker = Worker(
        lambda: pika.BlockingConnection(broker_parameters(broker_url)),
        partial(handle_event, database_url),
    )
    install_signal_handlers(worker)
    log(
        logging.INFO,
        f"Notification worker {os.getenv('APP_VERSION', '0.1.0')}"
        f" (commit {os.getenv('GIT_COMMIT', 'local')}) consuming {worker.queue}.",
    )
    try:
        return worker.run()
    except Exception as error:
        log(logging.ERROR, f"The worker stopped on an unexpected error ({type(error).__name__}).")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
