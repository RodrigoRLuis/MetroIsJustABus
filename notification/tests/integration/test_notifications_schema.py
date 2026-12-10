"""Migrations 004_notifications and 007_read_state against a real PostgreSQL: one notification per
account and core event, append-only history and value rules live in the database (FR-NOT-03,
FR-HIS-01, NFR-DEP-08; invariants 4 and 9; TD-001, TD-003, TD-004, TD-005 of
add-notification-history), and only the read state can change (TD-001, TD-002, TD-006 of
add-notification-read-state)."""

import shutil
import uuid
from datetime import datetime, timedelta, timezone

import psycopg
import pytest
from psycopg.types.json import Jsonb

from testsupport.database import migrations_dir, schema_snapshot
from testsupport.notifications import INSERT_NOTIFICATION, insert_notification

pytestmark = pytest.mark.integration

DELIVERED = datetime(2026, 12, 7, 7, 21, tzinfo=timezone.utc)
OCCURRED = datetime(2026, 12, 7, 7, 20, tzinfo=timezone.utc)


@pytest.fixture
def notification_db(database_factory):
    return database_factory("notification")


def test_fr_not_03_database_rejects_second_notification_for_same_event(notification_db):
    account, other_account, event = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    # The application role, which delivery (#44) will use.
    with notification_db.connect_app(autocommit=True) as connection:
        insert_notification(connection, account, DELIVERED, event_id=event)
        with pytest.raises(psycopg.errors.UniqueViolation):
            insert_notification(connection, account, DELIVERED, event_id=event)

        # The same event for another passenger, or another event for the same passenger: new rows.
        insert_notification(connection, other_account, DELIVERED, event_id=event)
        insert_notification(connection, account, DELIVERED)
        counts = connection.execute(
            "SELECT count(*) FILTER (WHERE account_id = %s AND event_id = %s), count(*)"
            " FROM notifications",
            (account, event),
        ).fetchone()
    assert counts == (1, 3)


def test_fr_his_01_application_role_cannot_update_notification_content(notification_db):
    account = uuid.uuid4()
    with notification_db.connect_app(autocommit=True) as connection:
        notification_id = insert_notification(connection, account, DELIVERED)
        before = connection.execute(
            "SELECT * FROM notifications WHERE id = %s", (notification_id,)
        ).fetchone()
        for statement in (
            "UPDATE notifications SET id = gen_random_uuid() WHERE id = %s",
            "UPDATE notifications SET account_id = gen_random_uuid() WHERE id = %s",
            "UPDATE notifications SET event_id = gen_random_uuid() WHERE id = %s",
            "UPDATE notifications SET event_type = 'cancellation' WHERE id = %s",
            "UPDATE notifications SET change_type = 'core.trip.cancelled' WHERE id = %s",
            "UPDATE notifications SET event_version = 2 WHERE id = %s",
            "UPDATE notifications SET occurred_at = now() WHERE id = %s",
            "UPDATE notifications SET snapshot = '{}'::jsonb WHERE id = %s",
            "UPDATE notifications SET delivered_at = now() WHERE id = %s",
            # Setting read_at does not open the other columns in the same statement.
            "UPDATE notifications SET read_at = now(), snapshot = '{}'::jsonb WHERE id = %s",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                connection.execute(statement, (notification_id,))
        after = connection.execute(
            "SELECT * FROM notifications WHERE id = %s", (notification_id,)
        ).fetchone()
    assert after == before


def test_fr_his_01_application_role_can_set_read_at(notification_db):
    account = uuid.uuid4()
    with notification_db.connect_app(autocommit=True) as connection:
        # Inserted as the previous release inserts, without naming read_at: the row is unread.
        notification_id = insert_notification(connection, account, DELIVERED)
        before = connection.execute(
            "SELECT * FROM notifications WHERE id = %s", (notification_id,)
        ).fetchone()
        assert before[-1] is None
        connection.execute(
            "UPDATE notifications SET read_at = delivered_at + interval '1 minute' WHERE id = %s",
            (notification_id,),
        )
        after = connection.execute(
            "SELECT * FROM notifications WHERE id = %s", (notification_id,)
        ).fetchone()
    assert after[:-1] == before[:-1]
    assert after[-1] == datetime(2026, 12, 7, 7, 22, tzinfo=timezone.utc)


def test_fr_his_01_read_at_before_delivery_rejected(notification_db):
    with notification_db.connect_app(autocommit=True) as connection:
        notification_id = insert_notification(connection, uuid.uuid4(), DELIVERED)
        with pytest.raises(psycopg.errors.CheckViolation):
            connection.execute(
                "UPDATE notifications SET read_at = delivered_at - interval '1 microsecond'"
                " WHERE id = %s",
                (notification_id,),
            )
        read_at = connection.execute(
            "SELECT read_at FROM notifications WHERE id = %s", (notification_id,)
        ).fetchone()[0]
    assert read_at is None


def test_fr_not_06_history_before_migration_starts_read(database_factory, tmp_path):
    # The release before the read state knows migrations 001 to 006 (TD-002).
    previous = tmp_path / "previous"
    previous.mkdir()
    for path in migrations_dir("notification").glob("00[1-6]_*.sql"):
        shutil.copy(path, previous / path.name)
    database = database_factory("notification", migrate=False)
    assert database.migrate(previous).returncode == 0
    account, other = uuid.uuid4(), uuid.uuid4()
    with database.connect_app(autocommit=True) as connection:
        now = connection.execute("SELECT now()").fetchone()[0]
        delivered = [
            insert_notification(connection, account, now - timedelta(days=1)),
            insert_notification(connection, account, now - timedelta(minutes=5)),
            insert_notification(connection, other, now - timedelta(hours=2)),
        ]
        held = insert_notification(connection, account, now + timedelta(hours=1))

    result = database.migrate()

    assert result.returncode == 0, result.stderr
    with database.connect_owner() as connection:
        rows = dict(
            connection.execute(
                "SELECT id, read_at >= delivered_at FROM notifications"
            ).fetchall()
        )
    assert rows == {**dict.fromkeys(delivered, True), held: None}


def test_nfr_dep_08_007_creates_unread_index_and_column_grant(notification_db):
    with notification_db.connect_owner() as connection:
        index = connection.execute(
            "SELECT indexdef FROM pg_indexes WHERE indexname = 'notifications_account_unread_idx'"
        ).fetchone()[0]
        grants = connection.execute(
            "SELECT has_column_privilege('notification_app', 'notifications', 'read_at', 'UPDATE'),"
            " has_table_privilege('notification_app', 'notifications', 'UPDATE')"
        ).fetchone()
    assert "(account_id, delivered_at) WHERE (read_at IS NULL)" in index
    assert grants == (True, False)


def test_nfr_dep_08_read_state_rollback(notification_db):
    rolled_back = notification_db.rollback(revision="007_read_state")
    assert rolled_back.returncode == 0, rolled_back.stderr
    with notification_db.connect_owner() as connection:
        columns = {
            row[0]
            for row in connection.execute(
                "SELECT column_name FROM information_schema.columns"
                " WHERE table_name = 'notifications'"
            )
        }
        leftovers = connection.execute(
            "SELECT (SELECT count(*) FROM pg_indexes"
            "        WHERE indexname = 'notifications_account_unread_idx'),"
            " (SELECT count(*) FROM pg_constraint"
            "  WHERE conname = 'notifications_read_after_delivery'),"
            " (SELECT count(*) FROM information_schema.column_privileges"
            "  WHERE table_name = 'notifications' AND grantee = 'notification_app'"
            "  AND privilege_type = 'UPDATE')"
        ).fetchone()
    assert "read_at" not in columns
    assert {"snapshot", "delivered_at"} <= columns
    assert leftovers == (0, 0, 0)
    with notification_db.connect_app(autocommit=True) as connection:
        notification_id = insert_notification(connection, uuid.uuid4(), DELIVERED)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute(
                "UPDATE notifications SET event_type = 'cancellation' WHERE id = %s",
                (notification_id,),
            )

    reapplied = notification_db.migrate()
    assert reapplied.returncode == 0, reapplied.stderr


def test_fr_his_01_application_role_can_insert_read_and_delete_notifications(notification_db):
    # Insert is delivery (#44), delete is account deletion (ADR-007, #42).
    account = uuid.uuid4()
    with notification_db.connect_app(autocommit=True) as connection:
        insert_notification(connection, account, DELIVERED)
        assert connection.execute("SELECT count(*) FROM notifications").fetchone()[0] == 1
        connection.execute("DELETE FROM notifications WHERE account_id = %s", (account,))
        assert connection.execute("SELECT count(*) FROM notifications").fetchone()[0] == 0


def insert_raw(
    connection, event_type: str, change_type: str, snapshot, event_version: int | None = 1
) -> None:
    connection.execute(
        INSERT_NOTIFICATION,
        (
            uuid.uuid4(),
            uuid.uuid4(),
            event_type,
            change_type,
            event_version,
            OCCURRED,
            DELIVERED,
            Jsonb(snapshot),
        ),
    )


@pytest.mark.parametrize(
    ("event_type", "change_type", "snapshot"),
    [
        ("alert", "core.trip.delayed", {"trip_id": "x"}),
        ("Delay", "core.trip.delayed", {"trip_id": "x"}),
        ("delay", "core.trip.scheduled", {"trip_id": "x"}),
        ("delay", "core.line.created", {"line_id": "x"}),
        ("delay", "core.account.deleted", {"account_id": "x"}),
        ("delay", "trip.delayed", {"trip_id": "x"}),
        ("delay", "core.trip.delayed", ["not", "an", "object"]),
        ("delay", "core.trip.delayed", "text"),
    ],
)
def test_fr_not_06_database_rejects_unknown_event_or_change_type(
    notification_db, event_type, change_type, snapshot
):
    with notification_db.connect_app(autocommit=True) as connection:
        with pytest.raises(psycopg.errors.CheckViolation):
            insert_raw(connection, event_type, change_type, snapshot)


@pytest.mark.parametrize(
    ("event_version", "error"),
    [
        (None, psycopg.errors.NotNullViolation),
        (0, psycopg.errors.CheckViolation),
        (-1, psycopg.errors.CheckViolation),
    ],
)
def test_nfr_com_08_database_requires_core_event_version(notification_db, event_version, error):
    with notification_db.connect_app(autocommit=True) as connection:
        with pytest.raises(error):
            insert_raw(connection, "delay", "core.trip.delayed", {"trip_id": "x"}, event_version)


def test_nfr_com_08_notifications_of_two_event_versions_stay_apart(notification_db):
    # After core moves an event to v2, history holds both versions of the same change type (TD-010).
    with notification_db.connect_app(autocommit=True) as connection:
        insert_raw(connection, "delay", "core.trip.delayed", {"trip_id": "x"}, 1)
        insert_raw(connection, "delay", "core.trip.delayed", {"trip": {"id": "x"}}, 2)
        stored = connection.execute(
            "SELECT event_version, snapshot FROM notifications"
            " WHERE change_type = 'core.trip.delayed' ORDER BY event_version"
        ).fetchall()
    assert stored == [(1, {"trip_id": "x"}), (2, {"trip": {"id": "x"}})]


CHANGE_TYPES = [
    "core.trip.delayed",
    "core.trip.cancelled",
    "core.trip.reinstated",
    "core.trip.diverted",
    "core.trip.updated",
    "core.trip.withdrawn",
    "core.disruption.registered",
    "core.disruption.updated",
    "core.disruption.resolved",
    "core.disruption.withdrawn",
    "core.schedule.published",
    "core.schedule.withdrawn",
    "core.line.updated",
    "core.line.deactivated",
    "core.stop.updated",
    "core.stop.deactivated",
]


def test_fr_not_06_database_accepts_every_notifying_change_type(notification_db):
    with notification_db.connect_app(autocommit=True) as connection:
        for change_type in CHANGE_TYPES:
            insert_raw(connection, "schedule_change", change_type, {"id": change_type})
        stored = connection.execute(
            "SELECT count(DISTINCT change_type) FROM notifications"
        ).fetchone()[0]
    assert stored == 16


def test_fr_not_06_new_notification_has_random_id_and_utc_instants(notification_db):
    with notification_db.connect_app(autocommit=True) as connection:
        connection.execute(
            "INSERT INTO notifications (account_id, event_id, event_type, change_type,"
            " event_version, occurred_at, snapshot)"
            " VALUES (%s, %s, 'delay', 'core.trip.delayed', 1, %s, '{}'::jsonb)",
            (uuid.uuid4(), uuid.uuid4(), OCCURRED),
        )
        row = connection.execute(
            "SELECT id, occurred_at, delivered_at FROM notifications"
        ).fetchone()
    assert row[0].version == 4  # random UUID, never sequential
    assert row[1] == OCCURRED
    assert row[2].utcoffset() is not None  # delivered_at defaults to the insert time, with a zone


def test_nfr_dep_08_previous_release_tables_unchanged_by_004(database_factory, tmp_path):
    # The previous release knows migrations 001 to 003 and uses subscriptions and preferences.
    previous = tmp_path / "previous"
    previous.mkdir()
    for path in migrations_dir("notification").glob("00[123]_*.sql"):
        shutil.copy(path, previous / path.name)
    database = database_factory("notification", migrate=False)
    assert database.migrate(previous).returncode == 0
    with database.connect_owner() as connection:
        before = schema_snapshot(connection)

    result = database.migrate()

    assert result.returncode == 0, result.stderr
    with database.connect_owner() as connection:
        after = schema_snapshot(connection)
    for rows_before, rows_after in zip(before, after):
        assert set(rows_before) <= set(rows_after)
    account, line = uuid.uuid4(), uuid.uuid4()
    with database.connect_app(autocommit=True) as connection:
        connection.execute(
            "INSERT INTO subscriptions (account_id, target_type, target_id)"
            " VALUES (%s, 'line', %s)",
            (account, line),
        )
        connection.execute(
            "UPDATE subscriptions SET active = false WHERE account_id = %s", (account,)
        )
        connection.execute(
            "INSERT INTO notification_preferences (account_id, event_types)"
            " VALUES (%s, ARRAY['delay'])",
            (account,),
        )
        assert connection.execute("SELECT active FROM subscriptions").fetchone()[0] is False
