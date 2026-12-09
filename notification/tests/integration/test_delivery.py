"""Delivery of consumed core events against a real migrated PostgreSQL, through the application
role as in the deployed topology (FR-NOT-01 to FR-NOT-04, FR-SUB-03, NFR-DAT-03, NFR-TST-02;
ADR-011, TD-001, TD-003, TD-004 of add-notification-matching-and-delivery; FR-SUB-04, TD-003,
TD-004, TD-006, TD-008 of add-notification-time-windows)."""

import copy
import uuid
from datetime import datetime, time, timezone

import pytest

from notification.events.contract import parse
from notification.events.repository import EventRepository
from notification.events.service import EventService, Outcome, Result
from notification.subscriptions.windows import LISBON, TimeWindow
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

    # A schedule names its line; a line names its stops; a stop names only itself (ADR-011).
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


# Held deliveries. The service's clock is injected with moments in 2036, after the database's own
# clock, so GREATEST(time, now()) keeps the computed time (TD-006). 2036-12-02 is a Tuesday and
# 2036-12-05 a Friday, when Lisbon is on UTC+0; Lisbon's clocks change on 2036-03-30 and
# 2036-10-26 at 01:00 UTC.
WEEKDAY_MORNINGS = TimeWindow(("mon", "tue", "wed", "thu", "fri"), time(7, 0), time(9, 30))
FRIDAY_NIGHT = TimeWindow(("fri",), time(22, 0), time(2, 0))


def lisbon(*fields: int) -> datetime:
    return datetime(*fields, tzinfo=LISBON)


def utc(*fields: int) -> datetime:
    return datetime(*fields, tzinfo=timezone.utc)


def handle_at(database, consumed, moment: datetime) -> Result:
    """Delivers the change as if the service's clock read moment."""
    with db.connect(database.app_url, "notification", statement_timeout_ms=2000) as connection:
        return EventService(EventRepository(connection), clock=lambda: moment).handle(consumed)


def set_windows(database, account: uuid.UUID, *windows: TimeWindow):
    with database.connect_owner() as connection:
        connection.execute(
            "DELETE FROM notification_time_windows WHERE account_id = %s", (account,)
        )
        for position, window in enumerate(windows):
            connection.execute(
                "INSERT INTO notification_time_windows"
                " (account_id, position, days, start_time, end_time) VALUES (%s, %s, %s, %s, %s)",
                (account, position, list(window.days), window.start, window.end),
            )


def delivered_at(database, account: uuid.UUID, consumed) -> list[datetime]:
    """The delivery times of one passenger's notifications of one change, in UTC."""
    with database.connect_owner() as connection:
        rows = connection.execute(
            "SELECT delivered_at FROM notifications WHERE account_id = %s AND event_id = %s",
            (account, consumed.event_id),
        ).fetchall()
    return [row[0].astimezone(timezone.utc) for row in rows]


def followed_change(database, *followers: uuid.UUID):
    """A new trip change that every follower is subscribed to."""
    data = trip("core.trip.delayed")
    for account in followers:
        subscribe(database, account, "trip", data["trip_id"])
    return event("core.trip.delayed", data)


def test_fr_sub_04_change_inside_window_delivered_at_once(notification_db):
    (ana,) = accounts(1)
    set_windows(notification_db, ana, WEEKDAY_MORNINGS)
    consumed = followed_change(notification_db, ana)

    before = database_now(notification_db)
    result = handle_at(notification_db, consumed, lisbon(2036, 12, 2, 8, 0))
    after = database_now(notification_db)

    assert result == Result(Outcome.ACCEPTED, delivered=1)
    (stored,) = delivered_at(notification_db, ana, consumed)
    assert before <= stored <= after


def test_fr_sub_04_change_before_window_held_until_it_opens(notification_db):
    (ana,) = accounts(1)
    set_windows(notification_db, ana, WEEKDAY_MORNINGS)
    consumed = followed_change(notification_db, ana)

    result = handle_at(notification_db, consumed, lisbon(2036, 12, 2, 6, 30))

    assert result == Result(Outcome.ACCEPTED, delivered=1, held=1)
    assert result.describe() == "accepted, 1 notification, 1 held"
    assert delivered_at(notification_db, ana, consumed) == [utc(2036, 12, 2, 7, 0)]


def test_fr_sub_04_change_after_last_window_of_week_held_until_monday(notification_db):
    (ana,) = accounts(1)
    set_windows(notification_db, ana, WEEKDAY_MORNINGS)
    consumed = followed_change(notification_db, ana)

    handle_at(notification_db, consumed, lisbon(2036, 12, 5, 10, 0))

    assert delivered_at(notification_db, ana, consumed) == [utc(2036, 12, 8, 7, 0)]


def test_fr_sub_04_window_past_midnight_belongs_to_its_start_day(notification_db):
    (rui,) = accounts(1)
    set_windows(notification_db, rui, FRIDAY_NIGHT)
    at_one = followed_change(notification_db, rui)
    at_three = followed_change(notification_db, rui)

    before = database_now(notification_db)
    first = handle_at(notification_db, at_one, lisbon(2036, 12, 6, 1, 0))
    after = database_now(notification_db)
    second = handle_at(notification_db, at_three, lisbon(2036, 12, 6, 3, 0))

    # Saturday 01:00 is still Friday's window; at 03:00 it has closed until the next Friday.
    assert first == Result(Outcome.ACCEPTED, delivered=1)
    (stored,) = delivered_at(notification_db, rui, at_one)
    assert before <= stored <= after
    assert second == Result(Outcome.ACCEPTED, delivered=1, held=1)
    assert delivered_at(notification_db, rui, at_three) == [utc(2036, 12, 12, 22, 0)]


def test_nfr_dat_03_spring_change_held_until_the_clocks_jump(notification_db):
    (rui,) = accounts(1)
    set_windows(notification_db, rui, TimeWindow(("sun",), time(1, 30), time(3, 0)))
    consumed = followed_change(notification_db, rui)

    # 00:45 in Lisbon; at 01:00 UTC the wall clock jumps from 01:00 to 02:00, inside the window.
    handle_at(notification_db, consumed, lisbon(2036, 3, 30, 0, 45))

    assert delivered_at(notification_db, rui, consumed) == [utc(2036, 3, 30, 1, 0)]


def test_nfr_dat_03_autumn_change_held_until_the_repeated_hour(notification_db):
    (rui,) = accounts(1)
    set_windows(notification_db, rui, TimeWindow(("sun",), time(1, 15), time(1, 45)))
    consumed = followed_change(notification_db, rui)

    # 00:50 UTC is 01:50 in Lisbon the first time; the window opens again at 01:15 the second time.
    handle_at(notification_db, consumed, utc(2036, 10, 26, 0, 50))

    assert delivered_at(notification_db, rui, consumed) == [utc(2036, 10, 26, 1, 15)]


def test_fr_sub_04_passenger_without_windows_delivered_at_once(notification_db):
    ana, rui = accounts(2)
    set_windows(notification_db, ana, WEEKDAY_MORNINGS)
    consumed = followed_change(notification_db, ana, rui)

    before = database_now(notification_db)
    result = handle_at(notification_db, consumed, lisbon(2036, 12, 2, 6, 30))
    after = database_now(notification_db)

    # One statement stores both: Rui's at once, Ana's at her window.
    assert result == Result(Outcome.ACCEPTED, delivered=2, held=1)
    (stored,) = delivered_at(notification_db, rui, consumed)
    assert before <= stored <= after
    assert delivered_at(notification_db, ana, consumed) == [utc(2036, 12, 2, 7, 0)]


def test_fr_sub_04_held_time_never_before_database_now(notification_db):
    (ana,) = accounts(1)
    set_windows(notification_db, ana, WEEKDAY_MORNINGS)
    consumed = followed_change(notification_db, ana)

    # A service clock far behind the database's: the computed time, 2020-12-01 07:00, has passed.
    before = database_now(notification_db)
    result = handle_at(notification_db, consumed, lisbon(2020, 12, 1, 6, 30))
    after = database_now(notification_db)

    assert result == Result(Outcome.ACCEPTED, delivered=1)
    (stored,) = delivered_at(notification_db, ana, consumed)
    assert before <= stored <= after


def test_fr_not_03_redelivery_while_held_keeps_one_notification(notification_db):
    (ana,) = accounts(1)
    set_windows(notification_db, ana, WEEKDAY_MORNINGS)
    consumed = followed_change(notification_db, ana)

    assert handle_at(notification_db, consumed, lisbon(2036, 12, 2, 6, 30)).held == 1
    again = handle_at(notification_db, consumed, lisbon(2036, 12, 2, 6, 40))

    assert again.outcome == Outcome.DUPLICATE
    assert delivered_at(notification_db, ana, consumed) == [utc(2036, 12, 2, 7, 0)]


def test_fr_sub_04_windows_changed_while_held_apply_to_later_changes(notification_db):
    (ana,) = accounts(1)
    set_windows(notification_db, ana, WEEKDAY_MORNINGS)
    held = followed_change(notification_db, ana)
    handle_at(notification_db, held, lisbon(2036, 12, 2, 6, 30))

    set_windows(notification_db, ana)
    later = followed_change(notification_db, ana)
    before = database_now(notification_db)
    result = handle_at(notification_db, later, lisbon(2036, 12, 2, 6, 40))
    after = database_now(notification_db)

    assert delivered_at(notification_db, ana, held) == [utc(2036, 12, 2, 7, 0)]
    assert result == Result(Outcome.ACCEPTED, delivered=1)
    (stored,) = delivered_at(notification_db, ana, later)
    assert before <= stored <= after
