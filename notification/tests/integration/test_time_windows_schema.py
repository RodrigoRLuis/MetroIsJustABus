"""Migration 006_time_windows against a real PostgreSQL: a passenger's windows, written by the
application role (FR-SUB-04, NFR-DAT-01, NFR-DEP-08; TD-005 of add-notification-time-windows)."""

import shutil
import uuid

import psycopg
import pytest

from testsupport.database import migrations_dir, schema_snapshot, user_tables

pytestmark = pytest.mark.integration

INSERT = (
    "INSERT INTO notification_time_windows (account_id, position, days, start_time, end_time)"
    " VALUES (%s, %s, %s::text[], %s, %s)"
)
EVERY_DAY = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def count_windows(connection: psycopg.Connection) -> int:
    return connection.execute("SELECT count(*) FROM notification_time_windows").fetchone()[0]


@pytest.fixture
def notification_db(database_factory):
    return database_factory("notification")


@pytest.mark.parametrize(
    "position,days,start,end",
    (
        (0, ["monday"], "07:00", "09:30"),
        (0, ["mon", "mon"], "07:00", "09:30"),
        (0, [], "07:00", "09:30"),
        (0, ["mon", None], "07:00", "09:30"),
        (0, ["mon"], "07:00:30", "09:30"),
        (0, ["mon"], "07:00", "09:30:01"),
        (10, ["mon"], "07:00", "09:30"),
        (-1, ["mon"], "07:00", "09:30"),
    ),
    ids=(
        "unknown-day", "repeated-day", "no-days", "null-day", "start-seconds", "end-seconds",
        "position-10", "position-negative",
    ),
)
def test_fr_sub_04_time_windows_reject_malformed_rows(notification_db, position, days, start, end):
    with notification_db.connect_app(autocommit=True) as connection:
        with pytest.raises(psycopg.errors.CheckViolation):
            connection.execute(INSERT, (uuid.uuid4(), position, days, start, end))
        assert count_windows(connection) == 0


def test_fr_sub_04_application_role_can_write_time_windows(notification_db):
    account = uuid.uuid4()
    with notification_db.connect_app(autocommit=True) as connection:
        connection.execute(
            INSERT, (account, 0, list(EVERY_DAY), "07:00", "07:00")
        )
        connection.execute(INSERT, (account, 9, ["fri"], "22:00", "02:00"))
        # One window per account and position.
        with pytest.raises(psycopg.errors.UniqueViolation):
            connection.execute(INSERT, (account, 9, ["sat"], "22:00", "02:00"))
        rows = connection.execute(
            "SELECT position, days, start_time::text, end_time::text FROM notification_time_windows"
            " WHERE account_id = %s ORDER BY position",
            (account,),
        ).fetchall()
        assert rows == [
            (0, list(EVERY_DAY), "07:00:00", "07:00:00"),
            (9, ["fri"], "22:00:00", "02:00:00"),
        ]
        connection.execute(
            "DELETE FROM notification_time_windows WHERE account_id = %s", (account,)
        )
        assert count_windows(connection) == 0


def test_nfr_dep_08_previous_release_tables_unchanged_by_006(database_factory, tmp_path):
    # The previous release knows migrations 001 to 005.
    previous = tmp_path / "previous"
    previous.mkdir()
    for path in migrations_dir("notification").glob("00[12345]_*.sql"):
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
    with database.connect_app(autocommit=True) as connection:
        connection.execute(
            "INSERT INTO notification_preferences (account_id, event_types)"
            " VALUES (gen_random_uuid(), ARRAY['delay'])"
        )
        connection.execute(
            "INSERT INTO notifications (account_id, event_id, event_type, change_type,"
            " event_version, occurred_at, snapshot) VALUES (gen_random_uuid(), gen_random_uuid(),"
            " 'delay', 'core.trip.delayed', 1, now(), '{}')"
        )


def test_nfr_dep_08_006_rollback_drops_time_windows(notification_db):
    rolled_back = notification_db.rollback(revision="006_time_windows")
    assert rolled_back.returncode == 0, rolled_back.stderr
    with notification_db.connect_owner() as connection:
        tables = user_tables(connection)
        assert "notification_time_windows" not in tables
        assert {"notification_preferences", "notifications", "latest_changes"} <= tables
        assert connection.execute(
            "SELECT count(*) FROM pg_proc WHERE proname = 'notification_days_valid'"
        ).fetchone()[0] == 0
