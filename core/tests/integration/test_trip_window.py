"""The trip-window task of core-worker against a real, migrated core database (FR-NET-03, FR-NET-04,
FR-DIS-04, FR-DIS-05, NFR-COM-06; TD-002, TD-003 of add-rolling-trip-generation). The clock is
moved by hand, so simulated days pass without sleeping."""

import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from functools import partial
from types import SimpleNamespace

import psycopg
import pytest

from core.app import create_app
from core.audit.log import AuditLog
from core.database import DependencyUnavailable
from core.outbox import Outbox
from core.schedules.planner import TripPlanner, window_end
from core.schedules.repository import ScheduleRepository
from core.schedules.service import ScheduleService
from core.trip_window import (
    TripWindow,
    database_transaction,
    reconcile_line,
    through_schedule_end,
    window,
)
from testsupport import contracts, core_api
from testsupport.clock import FixedClock
from testsupport.core_api import CORRELATION_ID, event_schema, events, new_line, new_stops

pytestmark = pytest.mark.integration

# Thursday 2026-12-10, 09:00Z: the window runs to Wednesday 2026-12-16.
NOW = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)
SCHEDULES = "/api/v1/admin/schedules"
DISRUPTIONS = "/api/v1/admin/disruptions"
EVERY_DAY = [1, 2, 3, 4, 5, 6, 7]


@pytest.fixture
def core_db(database_factory):
    return database_factory("core")


@pytest.fixture
def clock():
    return FixedClock(NOW)


@pytest.fixture
def client(core_db, clock):
    # The app connects with the application role, as in the deployed topology.
    return create_app(database_url=core_db.app_url, clock=clock).test_client()


@pytest.fixture
def owner(core_db):
    with core_db.connect_owner(autocommit=True) as connection:
        yield connection


@pytest.fixture
def staff(client, clock):
    """Staff headers issued at the clock's current instant (tokens last 30 minutes)."""
    app = client.application

    def issue() -> dict:
        value = app.extensions["core.token_issuer"].issue(uuid.uuid4(), "staff", clock())
        return {"Authorization": f"Bearer {value}", "X-Correlation-Id": CORRELATION_ID}

    return issue


@pytest.fixture
def line(client, staff) -> str:
    """Line 3 with stops at travel_minutes 0, 40, 75."""
    headers = staff()
    return new_line(client, headers, new_stops(client, headers, 3), minutes=[0, 40, 75])


@pytest.fixture
def task(core_db, clock) -> TripWindow:
    return TripWindow(partial(database_transaction, core_db.app_url), clock)


def run_pass(task: TripWindow, clock, at: datetime | None = None) -> None:
    if at is not None:
        clock.now = at
    while task.run_once(clock()):
        pass


def draft(client, headers, line_id, **changes) -> str:
    body = {
        "line_id": line_id, "name": "Line 3 every day", "days_of_week": EVERY_DAY,
        "valid_from": "2026-12-10", "valid_to": "2027-01-31", "priority": 0,
        "trips": [{"departure": "07:15", "capacity": 80}, {"departure": "23:30", "capacity": 40}],
        **changes,
    }
    response = client.post(SCHEDULES, json=body, headers=headers)
    assert response.status_code == 201, response.json
    return response.json["schedule_id"]


def publish(client, headers, schedule_id) -> None:
    response = client.post(f"{SCHEDULES}/{schedule_id}/publication", headers=headers)
    assert response.status_code == 200, response.json


def withdraw(client, headers, schedule_id) -> None:
    response = client.post(f"{SCHEDULES}/{schedule_id}/withdrawal", headers=headers)
    assert response.status_code == 200, response.json


def published(client, headers, line_id, **changes) -> str:
    schedule_id = draft(client, headers, line_id, **changes)
    publish(client, headers, schedule_id)
    return schedule_id


def trips_on(owner, day: str, status: str | None = None) -> list[tuple]:
    """(schedule_id, departure_minutes, status, trip_id) of the day's trips."""
    rows = owner.execute(
        "SELECT trips.schedule_id::text, schedule_trips.departure_minutes, trips.status,"
        " trips.id::text FROM trips"
        " JOIN schedule_trips ON schedule_trips.id = trips.schedule_trip_id"
        " WHERE trips.service_day = %s AND (%s::text IS NULL OR trips.status = %s) ORDER BY 2, 4",
        (day, status, status),
    ).fetchall()
    return [tuple(row) for row in rows]


def last_stored_day(owner) -> date | None:
    return owner.execute("SELECT max(service_day) FROM trips").fetchone()[0]


def duplicates(owner) -> int:
    return owner.execute(
        "SELECT count(*) FROM (SELECT 1 FROM trips GROUP BY schedule_trip_id, service_day"
        " HAVING count(*) > 1) duplicated"
    ).fetchone()[0]


def new_events(owner, before) -> list[dict]:
    known = {event["event_id"] for event in before}
    return [event for event in events(owner) if event["event_id"] not in known]


def test_fr_dis_04_day_enters_window_inside_cancellation(client, owner, staff, line, task, clock):
    published(client, staff(), line)
    # Registered on 2026-12-10, while 2026-12-24 is still beyond the window.
    response = client.post(DISRUPTIONS, headers=staff(), json={
        "type": "cancellation", "description": "Line 3 does not run on Christmas Eve.",
        "starts_at": "2026-12-24T00:00:00Z", "ends_at": "2026-12-25T00:00:00Z",
        "line_ids": [line],
    })
    assert response.status_code == 201, response.json
    cancellation = response.json["disruption_id"]
    assert trips_on(owner, "2026-12-24") == []
    before = events(owner)

    run_pass(task, clock, datetime(2026, 12, 18, 0, 30, tzinfo=timezone.utc))

    christmas_eve = trips_on(owner, "2026-12-24")
    assert [status for _, _, status, _ in christmas_eve] == ["cancelled", "cancelled"]
    linked = {row[0] for row in owner.execute(
        "SELECT trip_id::text FROM disruption_trips WHERE disruption_id = %s", (cancellation,)
    ).fetchall()}
    assert {trip_id for *_, trip_id in christmas_eve} <= linked
    written = [e for e in new_events(owner, before) if e["data"]["service_day"] == "2026-12-24"]
    assert [e["event_type"] for e in written] == ["core.trip.scheduled"] * 2
    assert {e["data"]["status"] for e in written} == {"cancelled"}
    for event in written:
        assert contracts.errors(event_schema("core.trip.scheduled"), event) == []


def test_fr_net_04_holiday_override_wins_day_entering_window(
    client, owner, staff, line, task, clock
):
    base = published(client, staff(), line)
    holiday = published(
        client, staff(), line, name="Christmas Day", priority=1, valid_from="2026-12-25",
        valid_to="2026-12-25", trips=[{"departure": "10:00", "capacity": 60}],
    )
    assert trips_on(owner, "2026-12-25") == []

    run_pass(task, clock, datetime(2026, 12, 19, 0, 30, tzinfo=timezone.utc))

    assert [(schedule, status) for schedule, _, status, _ in trips_on(owner, "2026-12-25")] == [
        (holiday, "scheduled")
    ]
    assert {schedule for schedule, *_ in trips_on(owner, "2026-12-24")} == {base}


def test_fr_net_03_no_trip_stored_after_the_window(client, owner, staff, line, task, clock):
    def check() -> None:
        last = last_stored_day(owner)
        assert last is None or last <= window_end(clock()), (clock(), last)

    base = published(client, staff(), line)
    check()
    holiday = draft(client, staff(), line, priority=1, valid_from="2026-12-14",
                    valid_to="2026-12-27", trips=[{"departure": "10:00", "capacity": 60}])
    for day in range(1, 12):
        clock.now = NOW + timedelta(days=day, hours=day % 5)
        run_pass(task, clock)
        check()
        if day == 2:
            publish(client, staff(), holiday)
        elif day == 6:
            withdraw(client, staff(), holiday)
        elif day == 9:
            withdraw(client, staff(), base)
        check()
    assert duplicates(owner) == 0
    # Withdrawn on day 9: no trip of the base schedule is scheduled after that day's runs.
    assert owner.execute(
        "SELECT count(*) FROM trips WHERE status = 'scheduled' AND service_day > %s",
        (date(2026, 12, 19),),
    ).fetchone()[0] == 0


def services(connection, clock) -> SimpleNamespace:
    repository, outbox = ScheduleRepository(connection), Outbox(connection)
    audit = AuditLog(connection, core_api.TEST_ACTOR)
    return SimpleNamespace(
        schedules=ScheduleService(
            repository, TripPlanner(repository, outbox), clock, outbox, audit=audit
        ),
        store=repository,
        outbox=outbox,
    )


@pytest.mark.parametrize("first", ["publication-first", "window-first"])
def test_nfr_com_06_publication_concurrent_with_window_run_no_duplicate(
    client, core_db, owner, staff, line, clock, first
):
    base = published(client, staff(), line)
    # A day later, Thursday 2026-12-17 enters the window: the run generates it while staff
    # publish an override of that day.
    clock.now = NOW + timedelta(days=1)
    holiday = uuid.UUID(draft(
        client, staff(), line, priority=1, valid_from="2026-12-17", valid_to="2026-12-17",
        trips=[{"departure": "10:00", "capacity": 60}],
    ))
    line_id = uuid.UUID(line)

    def run_window(service):
        reconcile_line(service.store, service.outbox, line_id, window, clock, CORRELATION_ID)

    def publish_holiday(service):
        service.schedules.publish(holiday, CORRELATION_ID)

    calls = (publish_holiday, run_window) if first == "publication-first" else (
        run_window, publish_holiday
    )
    outcomes = core_api.race(core_db, owner, lambda c: services(c, clock), *calls)

    assert outcomes == ("ok", "ok")
    assert duplicates(owner) == 0
    assert [(schedule, status) for schedule, _, status, _ in trips_on(
        owner, "2026-12-17", "scheduled"
    )] == [(str(holiday), "scheduled")]
    # The base schedule's runs of that day are withdrawn if the window generated them first.
    assert {schedule for schedule, *_ in trips_on(owner, "2026-12-17")} <= {base, str(holiday)}


def test_nfr_com_06_window_run_rolls_back_when_database_stops(
    client, core_db, owner, staff, line, clock
):
    published(client, staff(), line)
    before = (owner.execute("SELECT count(*) FROM trips").fetchone()[0], events(owner))
    stopped: list[int] = []

    class StoppingOutbox:
        """The database stops once the run has written trips, before its first event."""

        def __init__(self, outbox: Outbox, connection: psycopg.Connection):
            self.outbox, self.connection = outbox, connection

        def append(self, event):
            if not stopped:
                pid = self.connection.info.backend_pid
                stopped.append(pid)
                owner.execute("SELECT pg_terminate_backend(%s)", (pid,))
            self.outbox.append(event)

    @contextmanager
    def stopping_transaction():
        with database_transaction(core_db.app_url) as (store, outbox):
            yield store, StoppingOutbox(outbox, store.connection) if not stopped else outbox

    task = TripWindow(stopping_transaction, clock)
    clock.now = NOW + timedelta(days=1)

    with pytest.raises(DependencyUnavailable):
        run_pass(task, clock)

    # Nothing of the run was committed, and the API still answers from the database.
    assert stopped
    assert (owner.execute("SELECT count(*) FROM trips").fetchone()[0], events(owner)) == before
    assert client.get("/api/v1/trips", query_string={"line_id": line}).status_code == 200

    # The next run, after the worker's backoff, reconciles the line.
    run_pass(task, clock)

    assert len(trips_on(owner, "2026-12-17")) == 2
    assert duplicates(owner) == 0


def test_fr_net_03_through_schedule_end_generates_whole_schedule(
    client, core_db, owner, staff, line, clock
):
    """The rollback command of the Migration Plan: before going back to a release that generates
    only at publication, every active line gets its trips up to the end of its schedules."""
    published(client, staff(), line)
    stops = new_stops(client, staff(), 2)
    deactivated = new_line(client, staff(), stops, code="7", minutes=[0, 10])
    other = published(client, staff(), deactivated, valid_to="2026-12-31")
    owner.execute("UPDATE lines SET status = 'deactivated' WHERE id = %s", (deactivated,))
    transaction = partial(database_transaction, core_db.app_url)

    generated = through_schedule_end(transaction, clock)

    # 2026-12-10 to 2027-01-31 is 53 days of two runs; today's 07:15 run had departed at 09:00Z.
    assert owner.execute(
        "SELECT count(*), min(service_day), max(service_day) FROM trips WHERE line_id = %s",
        (line,),
    ).fetchone() == (53 * 2 - 1, date(2026, 12, 10), date(2027, 1, 31))
    assert generated == 53 * 2 - 1 - 13  # publication had generated the first 7 days
    assert owner.execute(
        "SELECT max(service_day) FROM trips WHERE schedule_id = %s", (other,)
    ).fetchone()[0] == date(2026, 12, 16)
    assert duplicates(owner) == 0
    # Running it again generates nothing.
    assert through_schedule_end(transaction, clock) == 0
