"""Core's background worker: one process for core's periodic tasks (add-event-publishing TD-001,
ADR-013).

Run with `python -m core.worker`; `python -m core.worker --healthcheck` is the container's
healthcheck. A task's failure stays inside that task: it is logged and retried on the task's own
backoff, and never delays or stops another task. Core's API never waits on this process.
"""

import logging
import signal
import sys
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import partial
from pathlib import Path
from typing import Protocol

import pika

from core.audit.anonymise import AuditAnonymisation
from core.database import connect
from core.messaging import EventPublisher
from core.outbox_purge import OutboxPurge
from core.relay import OutboxRelay, broker_parameters
from core.trip_window import TripWindow, database_transaction
from platform_common import heartbeat
from platform_common.heartbeat import healthy
from platform_common.runtime import ConfigurationError, configure_logging, required_env

COMPONENT = "core"
# The retries of #122's dispatcher (the notification delivery row of the project's timeout table),
# continued every 8 s instead of exiting (TD-002).
BACKOFF_SECONDS = (1, 2, 4, 8)
# #122's attempt count: a stuck task turns unhealthy after the same 1 + 2 + 4 + 8 s as before.
UNHEALTHY_AFTER_FAILURES = 5
# The longest wait between passes, so the heartbeat stays fresh and a stop is seen within 1 s.
MAX_WAIT_SECONDS = 1.0
HEARTBEAT_FILE = Path("/tmp/core-worker-alive")

logger = logging.getLogger("core.worker")


class Task(Protocol):
    """A periodic job of the worker."""

    name: str
    # Seconds between runs while the task succeeds and has no more work waiting.
    interval: float
    # Outages the task expects and that heal by themselves; any other exception is a bug.
    expected_errors: tuple[type[Exception], ...]

    def run_once(self, now: datetime) -> bool:
        """Do one bounded run. True when more work is waiting, so the task is due again at once."""
        ...


@dataclass
class TaskState:
    task: Task
    # None: due at once.
    due: datetime | None = None
    failures: int = 0


def log(level: int, message: str, correlation_id: str = "") -> None:
    logger.log(level, message, extra={"component": COMPONENT, "correlation_id": correlation_id})


class Worker:
    def __init__(
        self,
        tasks: Sequence[Task],
        clock: Callable[[], datetime],
        *,
        stop: threading.Event | None = None,
        wait: Callable[[float], None] | None = None,
        heartbeat_file: Path | None = HEARTBEAT_FILE,
    ):
        self.states = [TaskState(task) for task in tasks]
        self.clock = clock
        self.stop = stop or threading.Event()
        # None: wait on the stop flag, so a stop ends the wait at once.
        self.wait = wait or self.stop.wait
        self.heartbeat_file = heartbeat_file

    def run(self) -> int:
        """Run the tasks until stopped. Returns the exit status."""
        while not self.stop.is_set():
            self.run_once(self.clock())
            if self.stop.is_set():
                break
            self.wait(self.seconds_to_wait(self.clock()))
        return 0

    def run_once(self, now: datetime) -> None:
        """Run every due task in list order, then touch the heartbeat unless a task is stuck."""
        for state in self.states:
            if self.stop.is_set():
                # SIGTERM: the task that was running has finished; start no other.
                break
            if state.due is None or state.due <= now:
                self.run_task(state, now)
        if self.healthy():
            heartbeat.touch(self.heartbeat_file)

    def run_task(self, state: TaskState, now: datetime) -> None:
        task = state.task
        try:
            more = task.run_once(now)
        except Exception as error:
            state.failures += 1
            delay = BACKOFF_SECONDS[min(state.failures, len(BACKOFF_SECONDS)) - 1]
            state.due = now + timedelta(seconds=delay)
            # The class only: an error's message can quote data or a URL.
            name = type(error).__name__
            if isinstance(error, task.expected_errors):
                stuck = state.failures >= UNHEALTHY_AFTER_FAILURES
                level = logging.ERROR if stuck else logging.WARNING
                message = f"Task {task.name} failed ({name})"
            else:
                level = logging.ERROR
                message = f"Task {task.name} failed with an unexpected error ({name})"
            log(level, f"{message}, {state.failures} in a row; next run in {delay} s.")
            return
        if state.failures:
            log(logging.INFO, f"Task {task.name} succeeded after {state.failures} failed runs.")
        state.failures = 0
        state.due = now if more else now + timedelta(seconds=task.interval)

    def healthy(self) -> bool:
        return all(state.failures < UNHEALTHY_AFTER_FAILURES for state in self.states)

    def next_due(self, now: datetime) -> datetime:
        """The earliest time a task is due, never before now."""
        return max(now, min((state.due or now for state in self.states), default=now))

    def seconds_to_wait(self, now: datetime) -> float:
        return min(MAX_WAIT_SECONDS, (self.next_due(now) - now).total_seconds())


def utc_clock() -> datetime:
    return datetime.now(timezone.utc)


def install_signal_handlers(stop: threading.Event) -> None:
    # Compose stops a container with SIGTERM: finish the current task, then end the loop.
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stop.set())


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
    stop = threading.Event()
    relay = OutboxRelay(
        partial(connect, database_url),
        lambda: pika.BlockingConnection(broker_parameters(broker_url)),
        utc_clock,
        error_after=UNHEALTHY_AFTER_FAILURES,
    )
    purge = OutboxPurge(partial(connect, database_url), stopping=stop.is_set)
    # Daily, clearing the actor of audit entries over two years old (add-history-and-audit TD-006).
    anonymise = AuditAnonymisation(partial(connect, database_url), stopping=stop.is_set)
    # Hourly, generating each line's days as they enter the rolling window
    # (add-rolling-trip-generation TD-002). After the relay, which then publishes each line's
    # events between two lines.
    window = TripWindow(partial(database_transaction, database_url), utc_clock)
    # The order of each pass.
    tasks: list[Task] = [relay, window, purge, anonymise]
    worker = Worker(
        tasks, utc_clock, stop=stop, wait=lambda seconds: relay.pause(seconds, stop.wait)
    )
    install_signal_handlers(stop)
    names = ", ".join(task.name for task in tasks)
    log(logging.INFO, f"Core worker running {names}, publishing to {EventPublisher.exchange}.")
    try:
        return worker.run()
    except Exception as error:
        log(logging.ERROR, f"The worker stopped on an unexpected error ({type(error).__name__}).")
        return 1
    finally:
        relay.disconnect()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
