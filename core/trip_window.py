"""The rolling trip window: the core-worker task that keeps each active line's trips generated from
today in Lisbon to 6 days later (add-rolling-trip-generation TD-001, TD-002; ADR-015).

Every run reconciles the whole window of one line, as a publication does, so a repeated run finds
nothing missing and a missed run is made up by the next one. Run on its own with
`python -m core.trip_window --through-schedule-end` before rolling back to a release without this
task: it generates every line's trips up to the end of its published schedules (Migration Plan).
"""

import logging
import sys
import uuid
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from datetime import date, datetime, timedelta, timezone
from functools import partial
from typing import Any, Protocol

from core.database import DependencyUnavailable, connect
from core.network.model import ConcurrentChange
from core.network.repository import NetworkRepository, lock_wait_is_conflict
from core.outbox import Outbox
from core.schedules.planner import TRIP_WINDOW_DAYS, PlannerStore, TripPlanner
from core.schedules.repository import ScheduleRepository
from core.trips.timing import lisbon_date
from platform_common.runtime import ConfigurationError, configure_logging, required_env

COMPONENT = "core"
GENERATED = "core.trip.scheduled"

logger = logging.getLogger("core.trip_window")


class WindowStore(PlannerStore, Protocol):
    def lock_line(self, line_id: uuid.UUID) -> str | None: ...

    def lines_in_window(self, first: date, last: date) -> list[uuid.UUID]: ...

    def lines_with_published_schedules(self) -> list[tuple[uuid.UUID, date]]: ...


class EventOutbox(Protocol):
    def append(self, event: dict[str, Any]) -> None: ...


# One transaction: the store and outbox on its connection. Leaving it commits; an error rolls back.
Transaction = Callable[[], AbstractContextManager[tuple[WindowStore, EventOutbox]]]
# The days to reconcile, from today in Lisbon.
Span = Callable[[date], tuple[date, date]]


def log(level: int, message: str) -> None:
    logger.log(level, message, extra={"component": COMPONENT, "correlation_id": ""})


def window(today: date) -> tuple[date, date]:
    return today, today + timedelta(days=TRIP_WINDOW_DAYS - 1)


@contextmanager
def database_transaction(database_url: str) -> Iterator[tuple[WindowStore, EventOutbox]]:
    """Every lock wait bounded by the network repository's 100 ms: one that runs out is a
    ConcurrentChange, which a staff write holding the line causes, and the run is retried."""
    with connect(database_url) as connection, lock_wait_is_conflict():
        NetworkRepository(connection).limit_lock_wait()
        yield ScheduleRepository(connection), Outbox(connection)


class CountingOutbox:
    """Counts the trips a reconciliation generates, for the pass's log line."""

    def __init__(self, outbox: EventOutbox):
        self.outbox = outbox
        self.generated = 0

    def append(self, event: dict[str, Any]) -> None:
        if event["event_type"] == GENERATED:
            self.generated += 1
        self.outbox.append(event)


def reconcile_line(
    store: WindowStore,
    outbox: EventOutbox,
    line_id: uuid.UUID,
    span: Span,
    clock: Callable[[], datetime],
    correlation_id: str,
) -> int:
    """What publication does, in the same lock order (TD-007 of add-schedules-and-trips): the line,
    then its trips over the span, then now, then reconcile. The span comes from the reading before
    the locks, which is never later than now's, so every trip reconcile reads is locked. Returns
    the number of trips generated."""
    store.lock_line(line_id)
    first, last = span(lisbon_date(clock()))
    store.lock_trips(line_id, first, last)
    counting = CountingOutbox(outbox)
    TripPlanner(store, counting).reconcile(line_id, first, last, clock(), correlation_id)
    return counting.generated


def new_correlation_id() -> str:
    return str(uuid.uuid4())


class TripWindow:
    name = "trip-window"
    # The spec asks for a run at least every hour: a day entering the window at Lisbon midnight is
    # generated within the hour, and a failed or missed run is made up within the next one.
    interval = 3600.0
    # The database unavailable or over its statement timeout, or a staff write holding the line
    # past the lock wait: the line's transaction rolls back and the worker retries after 1 s.
    expected_errors = (DependencyUnavailable, ConcurrentChange)

    def __init__(
        self,
        transaction: Transaction,
        clock: Callable[[], datetime],
        correlation_ids: Callable[[], str] = new_correlation_id,
    ):
        self.transaction = transaction
        # Read inside each transaction after the locks, as a staff request reads it.
        self.clock = clock
        self.correlation_ids = correlation_ids
        # The lines this pass still has to reconcile; None until a pass starts.
        self.queue: list[uuid.UUID] | None = None
        self.lines = 0
        self.generated = 0

    def run_once(self, now: datetime) -> bool:
        """Reconcile the next line of the pass in one transaction. True while lines remain, so the
        relay runs between two lines and publishes their events at once."""
        if self.queue is None:
            with self.transaction() as (store, _):
                self.queue = store.lines_in_window(*window(lisbon_date(now)))
            self.lines = self.generated = 0
        if self.queue:
            with self.transaction() as (store, outbox):
                generated = reconcile_line(
                    store, outbox, self.queue[0], window, self.clock, self.correlation_ids()
                )
            # Only after the commit: a failed line is the first of the next run.
            self.queue.pop(0)
            self.lines += 1
            self.generated += generated
        if self.queue:
            return True
        self.queue = None
        log(
            logging.INFO,
            f"Trip window reconciled {self.lines} lines and generated {self.generated} trips.",
        )
        return False


def through_schedule_end(transaction: Transaction, clock: Callable[[], datetime]) -> int:
    """The rollback command of the Migration Plan: reconcile every active line from today to the
    last day of its published schedules, a window's length per transaction, so each one stays as
    bounded as a run of the task. Returns the number of trips generated."""
    with transaction() as (store, _):
        lines = store.lines_with_published_schedules()
    generated = 0
    for line_id, last_day in lines:
        start = lisbon_date(clock())
        while start <= last_day:

            def span(today: date, start: date = start) -> tuple[date, date]:
                first = max(start, today)
                return first, min(window(start)[1], last_day)

            with transaction() as (store, outbox):
                generated += reconcile_line(
                    store, outbox, line_id, span, clock, new_correlation_id()
                )
            start += timedelta(days=TRIP_WINDOW_DAYS)
    return generated


def utc_clock() -> datetime:
    return datetime.now(timezone.utc)


def main(argv: list[str]) -> int:
    if argv != ["--through-schedule-end"]:
        print("Usage: python -m core.trip_window --through-schedule-end", file=sys.stderr)
        return 2
    configure_logging(COMPONENT)
    try:
        # The URL is never logged: it carries a password.
        database_url = required_env("CORE_DATABASE_URL")
    except ConfigurationError as error:
        log(logging.ERROR, str(error))
        return 1
    try:
        generated = through_schedule_end(partial(database_transaction, database_url), utc_clock)
    except (DependencyUnavailable, ConcurrentChange) as error:
        # Lines already done stay done; running the command again continues with the rest.
        log(logging.ERROR, f"Generation stopped ({type(error).__name__}); run it again.")
        return 1
    log(logging.INFO, f"Generated {generated} trips up to the end of the published schedules.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
