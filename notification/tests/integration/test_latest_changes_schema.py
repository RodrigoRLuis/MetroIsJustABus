"""Migration 005_latest_changes against a real PostgreSQL: the newest change per resource,
written by the application role (NFR-REL-06, NFR-DEP-08; TD-004 of add-core-event-consumer)."""

import shutil
import uuid
from datetime import datetime, timezone

import psycopg
import pytest

from testsupport.database import migrations_dir, schema_snapshot

pytestmark = pytest.mark.integration

OCCURRED = datetime(2026, 12, 7, 10, 5, tzinfo=timezone.utc)
INSERT = (
    "INSERT INTO latest_changes (resource_type, resource_id, occurred_at, event_id)"
    " VALUES (%s, %s, %s, %s)"
)


@pytest.fixture
def notification_db(database_factory):
    return database_factory("notification")


def test_nfr_rel_06_latest_changes_rejects_unknown_resource_type(notification_db):
    with notification_db.connect_app(autocommit=True) as connection:
        for resource_type in ("line", "stop", "trip", "schedule", "disruption"):
            connection.execute(INSERT, (resource_type, uuid.uuid4(), OCCURRED, uuid.uuid4()))
        # Accounts have no row (TD-004), and nothing else is a core resource.
        for resource_type in ("account", "route", "Trip"):
            with pytest.raises(psycopg.errors.CheckViolation):
                connection.execute(INSERT, (resource_type, uuid.uuid4(), OCCURRED, uuid.uuid4()))
        assert connection.execute("SELECT count(*) FROM latest_changes").fetchone()[0] == 5


def test_nfr_rel_06_application_role_can_write_latest_changes(notification_db):
    trip, first, second = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    with notification_db.connect_app(autocommit=True) as connection:
        connection.execute(INSERT, ("trip", trip, OCCURRED, first))
        # One row per resource: the consumer moves it forward instead of adding another.
        with pytest.raises(psycopg.errors.UniqueViolation):
            connection.execute(INSERT, ("trip", trip, OCCURRED, second))
        connection.execute(
            "UPDATE latest_changes SET event_id = %s WHERE resource_id = %s", (second, trip)
        )
        assert connection.execute("SELECT event_id FROM latest_changes").fetchone()[0] == second
        connection.execute("DELETE FROM latest_changes")
        assert connection.execute("SELECT count(*) FROM latest_changes").fetchone()[0] == 0
        with pytest.raises(psycopg.errors.NotNullViolation):
            connection.execute(INSERT, ("trip", uuid.uuid4(), None, uuid.uuid4()))


def test_nfr_dep_08_previous_release_tables_unchanged_by_005(database_factory, tmp_path):
    # The previous release knows migrations 001 to 004 and uses processed_events and notifications.
    previous = tmp_path / "previous"
    previous.mkdir()
    for path in migrations_dir("notification").glob("00[1234]_*.sql"):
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
        connection.execute("INSERT INTO processed_events (event_id) VALUES (gen_random_uuid())")
        connection.execute(
            "INSERT INTO notifications (account_id, event_id, event_type, change_type,"
            " event_version, occurred_at, snapshot) VALUES (gen_random_uuid(), gen_random_uuid(),"
            " 'delay', 'core.trip.delayed', 1, now(), '{}')"
        )
        assert connection.execute(
            "SELECT (SELECT count(*) FROM processed_events), (SELECT count(*) FROM notifications)"
        ).fetchone() == (1, 1)
