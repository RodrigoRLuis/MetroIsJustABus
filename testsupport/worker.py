"""Drive core's background worker and its outbox relay in tests, so no test sleeps
(add-event-publishing TD-009)."""

from collections.abc import Callable
from datetime import datetime, timedelta
from functools import partial

import pika

from core.database import connect
from core.relay import OutboxRelay, broker_parameters
from core.worker import UNHEALTHY_AFTER_FAILURES, Worker


def drive(worker: Worker, start: datetime, until: datetime) -> None:
    """Run every pass the real loop would run from start to until, jumping to each due time."""
    now = start
    while now <= until:
        worker.run_once(now)
        due = worker.next_due(now)
        now = due if due > now else now + timedelta(seconds=1)


def outbox_relay(
    database_url: str, broker_url: str, clock: Callable[[], datetime]
) -> OutboxRelay:
    """The relay as `core.worker.main` builds it, against real PostgreSQL and RabbitMQ."""
    return OutboxRelay(
        partial(connect, database_url),
        lambda: pika.BlockingConnection(broker_parameters(broker_url)),
        clock,
        error_after=UNHEALTHY_AFTER_FAILURES,
    )


def publish_pending(relay: OutboxRelay, now: datetime) -> None:
    """Run the relay until the outbox is empty, as the worker would without waiting between full
    runs. A failed publish raises; the connection is closed either way."""
    try:
        while relay.run_once(now):
            pass
    finally:
        relay.disconnect()
