"""Consumed core events against a real PostgreSQL: the processed record and the effect commit
together, stale changes by instant, and account deletion (FR-ACC-05, NFR-COM-06, NFR-REL-06,
NFR-DAT-03, NFR-SEC-06; TD-003, TD-004, TD-006 of add-core-event-consumer; TD-005 of
add-notification-time-windows)."""

import uuid
from datetime import datetime, timezone

import psycopg
import pytest

from notification.events.contract import parse
from notification.events.repository import EventRepository
from notification.events.service import EventService, Outcome
from platform_common import db
from testsupport.core_events import body, core_event
from testsupport.notifications import insert_notification, trip_past_midnight

pytestmark = pytest.mark.integration

DELIVERED = datetime(2026, 12, 7, 7, 21, tzinfo=timezone.utc)


@pytest.fixture
def notification_db(database_factory):
    return database_factory("notification")


def event(event_type: str, **kwargs):
    return parse(body(core_event(event_type, **kwargs)))


def trip_event(event_type: str, trip_id: uuid.UUID, occurred_at: str, data: dict | None = None):
    data = dict(data or core_event(event_type)["data"], trip_id=str(trip_id))
    return event(event_type, occurred_at=occurred_at, data=data)


def handle(database, consumed, store_type=EventRepository):
    with db.connect(database.app_url, "notification", statement_timeout_ms=2000) as connection:
        return EventService(store_type(connection)).handle(consumed)


def scalar(database, query: str, params: tuple = ()):
    with database.connect_owner() as connection:
        return connection.execute(query, params).fetchone()[0]


def latest(database, resource_id: uuid.UUID):
    with database.connect_owner() as connection:
        return connection.execute(
            "SELECT occurred_at, event_id FROM latest_changes WHERE resource_id = %s",
            (resource_id,),
        ).fetchone()


class FailingAfterRecord(EventRepository):
    def advance_latest_change(self, *args):
        raise psycopg.OperationalError("connection lost")


def test_nfr_com_06_processed_record_and_effect_commit_together(notification_db):
    consumed = event("core.trip.cancelled")

    # A failure after the record rolls it back too: a redelivery is then not a duplicate.
    with pytest.raises(db.DependencyUnavailable):
        handle(notification_db, consumed, FailingAfterRecord)
    assert scalar(notification_db, "SELECT count(*) FROM processed_events") == 0
    assert scalar(notification_db, "SELECT count(*) FROM latest_changes") == 0

    assert handle(notification_db, consumed).outcome == Outcome.ACCEPTED
    assert handle(notification_db, consumed).outcome == Outcome.DUPLICATE
    assert scalar(
        notification_db, "SELECT count(*) FROM processed_events WHERE event_id = %s",
        (consumed.event_id,),
    ) == 1
    assert scalar(notification_db, "SELECT count(*) FROM latest_changes") == 1


def test_nfr_rel_06_older_change_after_newer_is_stale(notification_db):
    trip = uuid.uuid4()
    cancelled = trip_event("core.trip.cancelled", trip, "2026-12-07T10:05:00Z")
    delayed = trip_event("core.trip.delayed", trip, "2026-12-07T10:00:00Z")

    assert handle(notification_db, cancelled).outcome == Outcome.ACCEPTED
    assert handle(notification_db, delayed).outcome == Outcome.STALE

    assert latest(notification_db, trip) == (
        datetime(2026, 12, 7, 10, 5, tzinfo=timezone.utc),
        cancelled.event_id,
    )
    # The stale event is still recorded, so its redelivery is a duplicate.
    assert handle(notification_db, delayed).outcome == Outcome.DUPLICATE


def test_nfr_rel_06_equal_occurred_at_is_not_stale(notification_db):
    trip = uuid.uuid4()
    first = trip_event("core.trip.delayed", trip, "2026-12-07T10:00:00Z")
    second = trip_event("core.trip.diverted", trip, "2026-12-07T10:00:00Z")

    assert handle(notification_db, first).outcome == Outcome.ACCEPTED
    assert handle(notification_db, second).outcome == Outcome.ACCEPTED
    assert latest(notification_db, trip)[1] == second.event_id


def test_nfr_rel_06_changes_across_dst_ordered_by_instant(notification_db):
    # Sessions in Lisbon time: the comparison must still be by instant.
    with notification_db.connect_owner(autocommit=True) as owner:
        owner.execute(f'ALTER DATABASE "{notification_db.name}" SET timezone = \'Europe/Lisbon\'')
    past_midnight = trip_past_midnight()
    assert past_midnight["service_day"] == "2026-10-24"
    assert past_midnight["stops"][-1]["local_time"] == "24:35"
    # 2026-10-25 01:30 local summer time is 00:30Z; 01:10 local winter time is 01:10Z.
    summer, winter = "2026-10-25T01:30:00+01:00", "2026-10-25T01:10:00+00:00"

    forward = uuid.uuid4()
    assert handle(notification_db, trip_event(
        "core.trip.delayed", forward, summer, past_midnight)).outcome == Outcome.ACCEPTED
    assert handle(notification_db, trip_event(
        "core.trip.cancelled", forward, winter, past_midnight)).outcome == Outcome.ACCEPTED
    # Lisbon sessions read 01:10 with fold=1, which never equals another zone's datetime (PEP 495).
    newest = latest(notification_db, forward)[0].astimezone(timezone.utc)
    assert newest == datetime(2026, 10, 25, 1, 10, tzinfo=timezone.utc)

    backward = uuid.uuid4()
    assert handle(notification_db, trip_event(
        "core.trip.cancelled", backward, winter, past_midnight)).outcome == Outcome.ACCEPTED
    assert handle(notification_db, trip_event(
        "core.trip.delayed", backward, summer, past_midnight)).outcome == Outcome.STALE


def test_nfr_rel_06_other_resource_is_not_stale(notification_db):
    trip, other_trip = uuid.uuid4(), uuid.uuid4()
    cancelled = trip_event("core.trip.cancelled", trip, "2026-12-07T10:05:00Z")
    assert handle(notification_db, cancelled).outcome == Outcome.ACCEPTED

    older_other_trip = trip_event("core.trip.delayed", other_trip, "2026-12-07T10:00:00Z")
    line = core_event("core.line.updated", occurred_at="2026-12-07T10:00:00Z")
    line["data"]["line_id"] = cancelled.data["line_id"]

    assert handle(notification_db, older_other_trip).outcome == Outcome.ACCEPTED
    assert handle(notification_db, parse(body(line))).outcome == Outcome.ACCEPTED


def add_account_data(database, account: uuid.UUID, notifications: int) -> None:
    with database.connect_app(autocommit=True) as connection:
        for target in ("line", "stop"):
            connection.execute(
                "INSERT INTO subscriptions (account_id, target_type, target_id)"
                " VALUES (%s, %s, %s)",
                (account, target, uuid.uuid4()),
            )
        connection.execute(
            "INSERT INTO notification_preferences (account_id, event_types)"
            " VALUES (%s, ARRAY['delay'])",
            (account,),
        )
        for position, days in enumerate((["mon", "tue"], ["sat"])):
            connection.execute(
                "INSERT INTO notification_time_windows"
                " (account_id, position, days, start_time, end_time)"
                " VALUES (%s, %s, %s, '07:00', '09:30')",
                (account, position, days),
            )
        for index in range(notifications):
            notification_id = insert_notification(connection, account, DELIVERED)
            if index == 0:
                # One read notification and the rest unread (add-notification-read-state TD-001).
                connection.execute(
                    "UPDATE notifications SET read_at = delivered_at + interval '1 minute'"
                    " WHERE id = %s",
                    (notification_id,),
                )


def account_rows(database, account: uuid.UUID) -> tuple[int, int, int, int]:
    """Rows of the account: subscriptions, preferences, time windows and notifications."""
    with database.connect_owner() as connection:
        return connection.execute(
            "SELECT (SELECT count(*) FROM subscriptions WHERE account_id = %(a)s),"
            " (SELECT count(*) FROM notification_preferences WHERE account_id = %(a)s),"
            " (SELECT count(*) FROM notification_time_windows WHERE account_id = %(a)s),"
            " (SELECT count(*) FROM notifications WHERE account_id = %(a)s)",
            {"a": account},
        ).fetchone()


def read_states(database, account: uuid.UUID) -> tuple[int, int]:
    """The account's read and unread notifications."""
    with database.connect_owner() as connection:
        return connection.execute(
            "SELECT count(*) FILTER (WHERE read_at IS NOT NULL),"
            " count(*) FILTER (WHERE read_at IS NULL)"
            " FROM notifications WHERE account_id = %s",
            (account,),
        ).fetchone()


def test_fr_acc_05_account_deleted_removes_only_that_accounts_data(notification_db):
    ana, rui = uuid.uuid4(), uuid.uuid4()
    add_account_data(notification_db, ana, notifications=3)
    add_account_data(notification_db, rui, notifications=2)
    assert read_states(notification_db, ana) == (1, 2)
    deleted = event("core.account.deleted", data={"account_id": str(ana)})

    result = handle(notification_db, deleted)

    assert result.outcome == Outcome.ACCOUNT_DATA_DELETED
    assert result.deleted == {
        "subscriptions": 2,
        "notification_preferences": 1,
        "notification_time_windows": 2,
        "notifications": 3,
    }
    assert account_rows(notification_db, ana) == (0, 0, 0, 0)
    assert account_rows(notification_db, rui) == (2, 1, 2, 2)
    # Read and unread notifications go with the account; the other passenger's keep their state.
    assert read_states(notification_db, ana) == (0, 0)
    assert read_states(notification_db, rui) == (1, 1)
    # Only the event id is kept: nothing in notification's database names the deleted account.
    assert scalar(notification_db, "SELECT count(*) FROM latest_changes") == 0

    assert handle(notification_db, deleted).outcome == Outcome.DUPLICATE
    assert account_rows(notification_db, rui) == (2, 1, 2, 2)


class FailingMidDeletion(EventRepository):
    def delete_account_data(self, account_id):
        self.connection.execute("DELETE FROM subscriptions WHERE account_id = %s", (account_id,))
        raise psycopg.OperationalError("connection lost")


def test_fr_acc_05_failed_deletion_deletes_nothing(notification_db):
    ana = uuid.uuid4()
    add_account_data(notification_db, ana, notifications=1)
    deleted = event("core.account.deleted", data={"account_id": str(ana)})

    with pytest.raises(db.DependencyUnavailable):
        handle(notification_db, deleted, FailingMidDeletion)

    assert account_rows(notification_db, ana) == (2, 1, 2, 1)
    assert scalar(notification_db, "SELECT count(*) FROM processed_events") == 0
    # The redelivered event then deletes everything.
    assert handle(notification_db, deleted).outcome == Outcome.ACCOUNT_DATA_DELETED
    assert account_rows(notification_db, ana) == (0, 0, 0, 0)
