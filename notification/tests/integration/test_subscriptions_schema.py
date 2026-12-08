"""Migration 003_subscriptions against a real PostgreSQL: uniqueness and value rules live in the
database (FR-SUB-01, FR-SUB-03, NFR-DEP-08; invariant 4; TD-001, TD-003, TD-006 of
add-subscriptions-and-preferences)."""

import shutil
import uuid

import psycopg
import pytest

from platform_common.inbox import Inbox
from testsupport.database import migrations_dir, schema_snapshot

pytestmark = pytest.mark.integration

INSERT_SUBSCRIPTION = (
    "INSERT INTO subscriptions (account_id, target_type, target_id) VALUES (%s, %s, %s)"
)
INSERT_PREFERENCES = (
    "INSERT INTO notification_preferences (account_id, event_types) VALUES (%s, %s::text[])"
)


@pytest.fixture
def notification_db(database_factory):
    return database_factory("notification")


def test_fr_sub_01_database_rejects_duplicate_subscription(notification_db):
    account, other_account, line = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    # The application role, as in the deployed topology.
    with notification_db.connect_app(autocommit=True) as connection:
        connection.execute(INSERT_SUBSCRIPTION, (account, "line", line))
        with pytest.raises(psycopg.errors.UniqueViolation):
            connection.execute(INSERT_SUBSCRIPTION, (account, "line", line))

        # Another passenger with the same target, or another target type with the same id: new rows.
        connection.execute(INSERT_SUBSCRIPTION, (other_account, "line", line))
        connection.execute(INSERT_SUBSCRIPTION, (account, "stop", line))
        count = connection.execute("SELECT count(*) FROM subscriptions").fetchone()[0]
    assert count == 3


@pytest.mark.parametrize("target_type", ["route", "LINE", "", "disruption"])
def test_fr_sub_01_database_rejects_unknown_target_type(notification_db, target_type):
    with notification_db.connect_app(autocommit=True) as connection:
        with pytest.raises(psycopg.errors.CheckViolation):
            connection.execute(INSERT_SUBSCRIPTION, (uuid.uuid4(), target_type, uuid.uuid4()))


def test_fr_sub_01_new_subscription_is_active_with_utc_timestamps(notification_db):
    with notification_db.connect_app(autocommit=True) as connection:
        connection.execute(INSERT_SUBSCRIPTION, (uuid.uuid4(), "trip", uuid.uuid4()))
        row = connection.execute(
            "SELECT id, active, created_at, updated_at FROM subscriptions"
        ).fetchone()
    assert row[0].version == 4  # random UUID, never sequential
    assert row[1] is True
    assert row[2].utcoffset() is not None and row[3].utcoffset() is not None


@pytest.mark.parametrize(
    "event_types",
    [["delay", "delay"], ["alert"], ["delay", None], ["Delay"], ["delay", "cancellation", "delay"]],
)
def test_fr_sub_03_database_rejects_unknown_or_repeated_event_types(notification_db, event_types):
    with notification_db.connect_app(autocommit=True) as connection:
        with pytest.raises(psycopg.errors.CheckViolation):
            connection.execute(INSERT_PREFERENCES, (uuid.uuid4(), event_types))


ALL_TYPES = ["delay", "cancellation", "diversion", "schedule_change"]


@pytest.mark.parametrize("event_types", [[], ["schedule_change"], ALL_TYPES])
def test_fr_sub_03_database_accepts_known_event_types(notification_db, event_types):
    account = uuid.uuid4()
    with notification_db.connect_app(autocommit=True) as connection:
        connection.execute(INSERT_PREFERENCES, (account, event_types))
        with pytest.raises(psycopg.errors.UniqueViolation):
            connection.execute(INSERT_PREFERENCES, (account, event_types))
        stored = connection.execute(
            "SELECT event_types FROM notification_preferences WHERE account_id = %s", (account,)
        ).fetchone()[0]
    assert stored == event_types


def test_nfr_dep_08_previous_release_tables_unchanged_by_003(database_factory, tmp_path):
    # The previous release knows migrations 001 and 002 only, and uses processed_events via Inbox.
    previous = tmp_path / "previous"
    previous.mkdir()
    for path in migrations_dir("notification").glob("00[12]_*.sql"):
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
        inbox = Inbox(connection.cursor())
        event_id = str(uuid.uuid4())
        inbox.record(event_id)
        inbox.record(event_id)
        assert inbox.already_processed(event_id)
