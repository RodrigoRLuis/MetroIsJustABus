"""The trip-window task of core-worker with in-memory stores and an injected clock (FR-NET-03,
FR-NET-04, NFR-COM-06, NFR-DAT-03; TD-002 of add-rolling-trip-generation). SQL, locks and a stopped
database are covered by core/tests/integration/test_trip_window.py."""

import logging
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone

from core import trip_window
from core.network.model import DEACTIVATED
from core.schedules.model import SCHEDULED
from core.trip_window import TripWindow
from core.worker import Worker
from testsupport.clock import FixedClock
from testsupport.schedules import (
    LINE,
    MemoryOutbox,
    MemoryWindowStore,
    memory_transaction,
    minutes,
)
from testsupport.worker import drive

EVERY_DAY = (1, 2, 3, 4, 5, 6, 7)
# Published at 09:00Z on Thursday 2026-12-10, as in the spec: the window then runs to 2026-12-16.
PUBLISHED_AT = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)


def utc(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def setup(now=PUBLISHED_AT, **schedule):
    store, outbox, clock = MemoryWindowStore(), MemoryOutbox(), FixedClock(now)
    store.publish(0, **{
        "valid_from": date(2026, 12, 10), "valid_to": date(2027, 1, 31),
        "days_of_week": EVERY_DAY, **schedule,
    })
    task = TripWindow(memory_transaction(store, outbox), clock)
    return task, store, outbox, clock


def run_pass(task, clock, at: datetime | None = None) -> None:
    """One pass of the task at `at` (or the clock's time): run until no line is waiting."""
    if at is not None:
        clock.now = at
    while task.run_once(clock()):
        pass


def days_with_trips(store) -> list[date]:
    return sorted({trip.service_day for trip in store.trips.values()})


def generated_days(events) -> list[str]:
    return sorted({
        event["data"]["service_day"] for event in events
        if event["event_type"] == "core.trip.scheduled"
    })


def test_fr_net_03_new_day_enters_the_window():
    task, store, outbox, clock = setup()
    run_pass(task, clock)
    assert days_with_trips(store) == [date(2026, 12, day) for day in range(10, 17)]
    before = len(outbox.events)

    run_pass(task, clock, utc("2026-12-11T00:30:00Z"))

    written = outbox.events[before:]
    assert generated_days(written) == ["2026-12-17"]
    assert [event["event_type"] for event in written] == ["core.trip.scheduled"] * 2
    new = [trip for trip in store.trips.values() if trip.service_day == date(2026, 12, 17)]
    assert sorted(trip.departure_minutes for trip in new) == [minutes("07:15"), minutes("23:30")]
    assert {str(trip.trip_id) for trip in new} == {e["data"]["trip_id"] for e in written}
    assert all(trip.trip_id.version == 4 and trip.status == SCHEDULED for trip in new)
    assert max(days_with_trips(store)) == date(2026, 12, 17)
    # One correlation id per line run, carried by each of its events.
    assert len({event["correlation_id"] for event in written}) == 1


def test_fr_net_03_window_day_with_trips_past_midnight():
    task, store, outbox, clock = setup(departures=("23:30",))

    run_pass(task, clock, utc("2026-12-12T00:30:00Z"))

    [trip] = [trip for trip in store.trips.values() if trip.service_day == date(2026, 12, 18)]
    rows = store.times[trip.trip_id]
    assert [row["local_minutes"] for row in rows] == [
        minutes("23:30"), minutes("24:10"), minutes("24:45")
    ]
    assert [row["scheduled_at"] for row in rows] == [
        utc("2026-12-18T23:30:00Z"), utc("2026-12-19T00:10:00Z"), utc("2026-12-19T00:45:00Z")
    ]


def test_nfr_com_06_repeated_window_run_creates_nothing():
    task, store, outbox, clock = setup()
    run_pass(task, clock)
    trips, events = deepcopy(store.trips), len(outbox.events)

    run_pass(task, clock, PUBLISHED_AT + timedelta(minutes=30))

    assert store.trips == trips
    assert len(outbox.events) == events


def test_fr_net_03_missed_runs_are_made_up_within_the_window(caplog):
    task, store, outbox, clock = setup()
    # The last run before the worker stopped, from 2026-12-11T10:00Z to 2026-12-14T10:00Z.
    run_pass(task, clock, utc("2026-12-11T10:00:00Z"))
    before = len(outbox.events)

    with caplog.at_level(logging.INFO, logger="core.trip_window"):
        run_pass(task, clock, utc("2026-12-14T10:05:00Z"))

    assert generated_days(outbox.events[before:]) == ["2026-12-18", "2026-12-19", "2026-12-20"]
    for day in range(14, 21):
        on_day = [t for t in store.trips.values() if t.service_day == date(2026, 12, day)]
        assert len(on_day) == 2, day
    assert caplog.messages[-1] == "Trip window reconciled 1 lines and generated 6 trips."

    # Stopped since 2026-12-07 instead: the run of 2026-12-14 that departed at 07:15 is not
    # generated, nor is any day before 2026-12-14.
    task, store, outbox, clock = setup(valid_from=date(2026, 12, 7))
    run_pass(task, clock, utc("2026-12-07T10:00:00Z"))
    before = len(outbox.events)

    run_pass(task, clock, utc("2026-12-14T10:05:00Z"))

    written = [e["data"] for e in outbox.events[before:]]
    assert min(data["service_day"] for data in written) == "2026-12-14"
    assert [data["stops"][0]["local_time"] for data in written
            if data["service_day"] == "2026-12-14"] == ["23:30"]
    assert generated_days(outbox.events[before:]) == [f"2026-12-{day}" for day in range(14, 21)]


def test_fr_net_03_deactivated_line_gets_no_trips():
    task, store, outbox, clock = setup()
    store.status = DEACTIVATED

    run_pass(task, clock)

    assert store.trips == {} and outbox.events == []
    # Deactivated after the pass read its queue: the line's run generates nothing either.
    task.queue = [LINE]
    assert task.run_once(clock()) is False
    assert store.trips == {} and outbox.events == []


def test_nfr_com_06_lock_wait_on_line_is_retried_with_backoff(caplog):
    task, store, outbox, clock = setup()
    store.lock_failures = 2
    worker = Worker([task], clock, heartbeat_file=None)

    with caplog.at_level(logging.INFO):
        drive(worker, PUBLISHED_AT, until=PUBLISHED_AT + timedelta(seconds=5))

    # Two lock waits ran out, then the run 1 + 2 s later locked the line and generated the window.
    assert store.locked_lines == [LINE]
    assert days_with_trips(store) == [date(2026, 12, day) for day in range(10, 17)]
    failures = [r for r in caplog.records if r.getMessage().startswith("Task trip-window failed")]
    assert [r.levelname for r in failures] == ["WARNING", "WARNING"]
    assert all("ConcurrentChange" in r.getMessage() for r in failures)
    assert worker.healthy()


def test_fr_net_03_through_schedule_end_command_needs_its_flag_and_database(monkeypatch):
    # main() configures logging on the root logger; give it a copy of the handlers to replace.
    root = logging.getLogger()
    monkeypatch.setattr(root, "handlers", list(root.handlers))
    monkeypatch.delenv("CORE_DATABASE_URL", raising=False)

    assert trip_window.main([]) == 2
    assert trip_window.main(["--through-schedule-end", "--now"]) == 2
    assert trip_window.main(["--through-schedule-end"]) == 1
