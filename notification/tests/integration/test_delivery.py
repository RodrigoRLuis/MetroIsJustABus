"""Delivery of consumed core events against a real migrated PostgreSQL, through the application
role as in the deployed topology (FR-NOT-01 to FR-NOT-04, FR-SUB-03, NFR-DAT-03, NFR-TST-02;
ADR-010, TD-001, TD-003, TD-004 of add-notification-matching-and-delivery)."""

import copy
import uuid
from datetime import datetime, timezone

import pytest

from notification.events.contract import parse
from notification.events.repository import EventRepository
from notification.events.service import EventService, Outcome, Result
from platform_common import db
from testsupport.core_events import body, core_event
from testsupport.notifications import trip_past_midnight

pytestmark = pytest.mark.integration


@pytest.fixture
def notification_db(database_factory):
    return database_factory("notification")


def handle(database, consumed) -> Result:
    with db.connect(database.app_url, "notification", statement_timeout_ms=2000) as connection:
        return EventService(EventRepository(connection)).handle(consumed)


def event(event_type: str, data: dict | None = None, version: int = 1, **kwargs):
    return parse(body(core_event(event_type, version=version, data=data, **kwargs)))


def example_data(event_type: str, version: int = 1) -> dict:
    data = copy.deepcopy(core_event(event_type, version=version)["data"])
    data.pop("cause_disruption_id", None)
    return data


def trip(event_type: str, **changes) -> dict:
    """A trip event's data with no cause and a new trip id, so each trip is its own change."""
    data = example_data(event_type)
    data["trip_id"] = str(uuid.uuid4())
    data.update(changes)
    return data


def subscribe(database, account: uuid.UUID, target_type: str, target_id, active: bool = True):
    with database.connect_owner() as connection:
        connection.execute(
            "INSERT INTO subscriptions (account_id, target_type, target_id, active)"
            " VALUES (%s, %s, %s, %s)",
            (account, target_type, uuid.UUID(str(target_id)), active),
        )


def prefer(database, account: uuid.UUID, *event_types: str):
    with database.connect_owner() as connection:
        connection.execute(
            "INSERT INTO notification_preferences (account_id, event_types) VALUES (%s, %s)",
            (account, list(event_types)),
        )


def received(database, consumed=None) -> list[tuple[uuid.UUID, str, str]]:
    """Who got which notification: (account, event type, change type), for one event or all."""
    query = "SELECT account_id, event_type, change_type FROM notifications"
    params: tuple = ()
    if consumed is not None:
        query += " WHERE event_id = %s"
        params = (consumed.event_id,)
    with database.connect_owner() as connection:
        return sorted(connection.execute(query, params).fetchall())


def database_now(database) -> datetime:
    with database.connect_owner() as connection:
        return connection.execute("SELECT now()").fetchone()[0]


def accounts(count: int) -> list[uuid.UUID]:
    return sorted(uuid.uuid4() for _ in range(count))


def test_fr_not_01_direct_match_on_trip(notification_db):
    (ana,) = accounts(1)
    data = trip("core.trip.cancelled")
    subscribe(notification_db, ana, "trip", data["trip_id"])
    consumed = event("core.trip.cancelled", data)

    result = handle(notification_db, consumed)

    assert result == Result(Outcome.ACCEPTED, delivered=1)
    with notification_db.connect_owner() as connection:
        row = connection.execute(
            "SELECT account_id, event_id, event_type, change_type, event_version, snapshot"
            " FROM notifications"
        ).fetchone()
    assert row == (ana, consumed.event_id, "cancellation", "core.trip.cancelled", 1, data)


def test_fr_not_01_indirect_match_through_line_and_stops(notification_db):
    ana, rui, ze = accounts(3)
    data = trip("core.trip.delayed")
    subscribe(notification_db, ana, "line", data["line_id"])
    subscribe(notification_db, rui, "stop", data["stops"][-1]["stop_id"])
    subscribe(notification_db, ze, "trip", uuid.uuid4())
    consumed = event("core.trip.delayed", data)

    assert handle(notification_db, consumed).delivered == 2
    assert received(notification_db) == sorted(
        [(ana, "delay", "core.trip.delayed"), (rui, "delay", "core.trip.delayed")]
    )


def test_fr_not_01_diversion_reaches_alternative_stop(notification_db):
    rui, ze = accounts(2)
    data = trip("core.trip.diverted")
    skipped = next(stop for stop in data["stops"] if stop["not_served"])
    alternative = uuid.uuid4()
    skipped["alternative_stop_id"] = str(alternative)
    subscribe(notification_db, rui, "stop", alternative)
    subscribe(notification_db, ze, "stop", skipped["stop_id"])

    handle(notification_db, event("core.trip.diverted", data))

    # The passenger at the stop it serves instead and the one at the stop it skips both hear of it.
    assert received(notification_db) == sorted(
        [(rui, "diversion", "core.trip.diverted"), (ze, "diversion", "core.trip.diverted")]
    )


def test_fr_not_01_disruption_reaches_expanded_scope(notification_db):
    ana, rui, ze, eva = accounts(4)
    line, stop, trip_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    data = example_data("core.disruption.registered")
    data.update(line_ids=[str(line)], stop_ids=[str(stop)], trip_ids=[str(trip_id)])
    subscribe(notification_db, ana, "line", line)
    subscribe(notification_db, rui, "stop", stop)
    subscribe(notification_db, ze, "trip", trip_id)
    subscribe(notification_db, eva, "line", uuid.uuid4())

    result = handle(notification_db, event("core.disruption.registered", data))

    assert result.delivered == 3
    assert received(notification_db) == sorted(
        (account, "diversion", "core.disruption.registered") for account in (ana, rui, ze)
    )


def test_fr_not_01_schedule_line_and_stop_changes(notification_db):
    ana, rui = accounts(2)
    line = example_data("core.line.updated", version=2)
    stop = example_data("core.stop.deactivated", version=2)
    stop["stop_id"] = line["stops"][1]["stop_id"]
    schedule = example_data("core.schedule.published")
    schedule["line_id"] = line["line_id"]
    subscribe(notification_db, ana, "line", line["line_id"])
    subscribe(notification_db, rui, "stop", stop["stop_id"])

    published = event("core.schedule.published", schedule)
    updated = event("core.line.updated", line, version=2)
    deactivated = event("core.stop.deactivated", stop, version=2)
    for consumed in (published, updated, deactivated):
        assert handle(notification_db, consumed).outcome == Outcome.ACCEPTED

    # A schedule names its line; a line names its stops; a stop names only itself (ADR-010).
    assert received(notification_db, published) == [
        (ana, "schedule_change", "core.schedule.published")
    ]
    assert received(notification_db, updated) == sorted(
        (account, "schedule_change", "core.line.updated") for account in (ana, rui)
    )
    assert received(notification_db, deactivated) == [
        (rui, "schedule_change", "core.stop.deactivated")
    ]


def test_fr_not_01_paused_or_unrelated_subscription_not_notified(notification_db):
    ana, rui = accounts(2)
    data = trip("core.trip.cancelled")
    subscribe(notification_db, ana, "trip", data["trip_id"], active=False)
    subscribe(notification_db, rui, "line", uuid.uuid4())

    result = handle(notification_db, event("core.trip.cancelled", data))

    assert result == Result(Outcome.ACCEPTED, delivered=0)
    assert received(notification_db) == []


def test_fr_sub_03_preferences_filter_the_change(notification_db):
    ana, rui, ze = accounts(3)
    data = trip("core.trip.cancelled")
    for account in (ana, rui, ze):
        subscribe(notification_db, account, "line", data["line_id"])
    prefer(notification_db, ana, "delay")
    prefer(notification_db, rui, "cancellation", "diversion")
    # ze has no preferences row, so every event type applies.

    handle(notification_db, event("core.trip.cancelled", data))

    assert received(notification_db) == sorted(
        [(rui, "cancellation", "core.trip.cancelled"), (ze, "cancellation", "core.trip.cancelled")]
    )


def test_fr_sub_03_disruption_type_decides_event_type(notification_db):
    ana, rui = accounts(2)
    line = uuid.uuid4()
    subscribe(notification_db, ana, "line", line)
    subscribe(notification_db, rui, "line", line)
    prefer(notification_db, ana, "delay")
    prefer(notification_db, rui, "diversion")

    delay = example_data("core.disruption.registered")
    delay.update(
        disruption_id=str(uuid.uuid4()),
        type="delay",
        delay_minutes=10,
        delay_from_sequence=1,
        line_ids=[str(line)],
    )
    diversion = example_data("core.disruption.registered")
    diversion.update(disruption_id=str(uuid.uuid4()), line_ids=[str(line)])
    delayed = event("core.disruption.registered", delay)
    diverted = event("core.disruption.registered", diversion)
    handle(notification_db, delayed)
    handle(notification_db, diverted)

    assert received(notification_db, delayed) == [(ana, "delay", "core.disruption.registered")]
    assert received(notification_db, diverted) == [(rui, "diversion", "core.disruption.registered")]


def test_fr_sub_03_reinstated_trip_by_its_status(notification_db):
    ana, rui = accounts(2)
    prefer(notification_db, ana, "cancellation")
    prefer(notification_db, rui, "schedule_change")
    # Back by schedule inside an open cancellation: core sends status cancelled (#43).
    still_cancelled = trip("core.trip.reinstated", status="cancelled")
    running = trip("core.trip.reinstated", status="scheduled")
    for data in (still_cancelled, running):
        subscribe(notification_db, ana, "trip", data["trip_id"])
        subscribe(notification_db, rui, "trip", data["trip_id"])

    cancelled_event = event("core.trip.reinstated", still_cancelled)
    running_event = event("core.trip.reinstated", running)
    handle(notification_db, cancelled_event)
    handle(notification_db, running_event)

    assert received(notification_db, cancelled_event) == [
        (ana, "cancellation", "core.trip.reinstated")
    ]
    assert received(notification_db, running_event) == [
        (rui, "schedule_change", "core.trip.reinstated")
    ]


def test_fr_sub_03_capacity_change_notifies_nobody(notification_db):
    (ana,) = accounts(1)
    data = trip("core.trip.updated", capacity=120)
    subscribe(notification_db, ana, "trip", data["trip_id"])

    result = handle(notification_db, event("core.trip.updated", data))

    assert result == Result(Outcome.ACCEPTED, delivered=0)
    assert received(notification_db) == []


def test_fr_sub_03_empty_preferences_receive_nothing(notification_db):
    ana, ze = accounts(2)
    data = trip("core.trip.delayed")
    subscribe(notification_db, ana, "trip", data["trip_id"])
    subscribe(notification_db, ze, "trip", data["trip_id"])
    prefer(notification_db, ana)

    handle(notification_db, event("core.trip.delayed", data))

    # An empty list turns every event type off; no preferences row turns them all on.
    assert received(notification_db) == [(ze, "delay", "core.trip.delayed")]


def test_fr_not_03_one_notification_through_several_subscriptions(notification_db):
    (ana,) = accounts(1)
    data = trip("core.trip.delayed")
    subscribe(notification_db, ana, "trip", data["trip_id"])
    subscribe(notification_db, ana, "line", data["line_id"])
    for stop in data["stops"]:
        subscribe(notification_db, ana, "stop", stop["stop_id"])
    consumed = event("core.trip.delayed", data)

    assert handle(notification_db, consumed) == Result(Outcome.ACCEPTED, delivered=1)
    assert handle(notification_db, consumed).outcome == Outcome.DUPLICATE
    assert received(notification_db) == [(ana, "delay", "core.trip.delayed")]


def test_fr_not_04_delivery_keeps_occurred_at_and_records_delivered_at_utc(notification_db):
    (ana,) = accounts(1)
    # Service day 2026-10-24 with a stop at local time 24:35, changed in the night Lisbon leaves
    # summer time.
    data = trip_past_midnight()
    data.pop("cause_disruption_id", None)
    subscribe(notification_db, ana, "trip", data["trip_id"])
    consumed = event("core.trip.delayed", data, occurred_at="2026-10-25T01:30:00Z")

    # The database's clock, read in transactions of their own around the delivery.
    before = database_now(notification_db)
    handle(notification_db, consumed)
    after = database_now(notification_db)

    with notification_db.connect_owner() as connection:
        connection.execute("SET TIME ZONE 'Europe/Lisbon'")
        occurred_at, delivered_at, snapshot = connection.execute(
            "SELECT occurred_at, delivered_at, snapshot FROM notifications"
        ).fetchone()
        stored_utc = connection.execute(
            "SELECT to_char(occurred_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS')"
            " FROM notifications"
        ).fetchone()[0]
    # Read in Lisbon, this is the second 01:30 of that night (fold=1). Python never finds such an
    # ambiguous time equal to one in another zone (PEP 495), so the instant is compared in UTC.
    assert occurred_at.fold == 1
    assert occurred_at.astimezone(timezone.utc) == consumed.occurred_at
    assert consumed.occurred_at == datetime(2026, 10, 25, 1, 30, tzinfo=timezone.utc)
    assert stored_utc == "2026-10-25 01:30:00"
    assert before <= delivered_at <= after
    assert snapshot == data
