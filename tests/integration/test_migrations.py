"""Migration runner behaviour for every backend (NFR-DEP-08, NFR-REL-04, NFR-ARC-04; TD-015)."""

import shutil

import psycopg
import pytest

from testsupport.database import (
    COMPONENTS,
    applied_ids,
    apply_counts,
    migration_ids,
    migrations_dir,
    schema_snapshot,
    user_tables,
    yoyo_popen,
)

pytestmark = pytest.mark.integration

EXPECTED_TABLES = {
    "core": {
        "outbox_events",
        "accounts",
        "stops",
        "lines",
        "line_stops",
        "schedules",
        "schedule_stops",
        "schedule_trips",
        "schedule_trip_stop_times",
        "trips",
        "trip_stop_times",
        "disruptions",
        "disruption_lines",
        "disruption_stops",
        "disruption_trips",
    },
    "ticketing": {
        "processed_events", "trip_read_model", "ticket_types", "ticket_type_revisions",
        "purchases", "tickets", "validations", "trip_occupancy_observations",
        "ticket_type_creation_requests",
    },
    "notification": {
        "processed_events",
        "subscriptions",
        "notification_preferences",
        "notifications",
        "latest_changes",
        "notification_time_windows",
    },
}

# One table per backend that the application writes to, with a row it can insert.
SAMPLE_ROWS = {
    "core": (
        "outbox_events",
        "INSERT INTO outbox_events (event_id, event_type, event_version, occurred_at, producer,"
        " correlation_id, data) VALUES (gen_random_uuid(), 'core.trip.scheduled', 1, now(), 'core',"
        " 'test', '{}')",
        "UPDATE outbox_events SET published_at = now()",
    ),
    "ticketing": (
        "processed_events",
        "INSERT INTO processed_events (event_id) VALUES (gen_random_uuid())",
        "UPDATE processed_events SET processed_at = now()",
    ),
    "notification": (
        "processed_events",
        "INSERT INTO processed_events (event_id) VALUES (gen_random_uuid())",
        "UPDATE processed_events SET processed_at = now()",
    ),
}


def test_nfr_dep_08_harness_provides_fresh_migrated_database(database_factory):
    database = database_factory("ticketing")
    with database.connect_owner() as connection:
        assert "trip_read_model" in user_tables(connection)


@pytest.mark.parametrize("component", COMPONENTS)
def test_nfr_dep_08_migrations_apply_to_empty_database(database_factory, component):
    database = database_factory(component, migrate=False)

    result = database.migrate()

    assert result.returncode == 0, result.stderr
    with database.connect_owner() as connection:
        assert applied_ids(connection) == migration_ids(migrations_dir(component))
        assert EXPECTED_TABLES[component] <= user_tables(connection)


@pytest.mark.parametrize("component", COMPONENTS)
def test_nfr_dep_08_applied_migrations_are_not_reapplied(database_factory, component):
    database = database_factory(component)
    table, insert, _ = SAMPLE_ROWS[component]
    with database.connect_owner() as connection:
        connection.execute(insert)
        connection.commit()
        schema_before = schema_snapshot(connection)
        rows_before = connection.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()

    result = database.migrate()

    assert result.returncode == 0, result.stderr
    with database.connect_owner() as connection:
        assert set(apply_counts(connection).values()) == {1}
        assert schema_snapshot(connection) == schema_before
        assert connection.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall() == rows_before


@pytest.mark.parametrize("component", COMPONENTS)
def test_nfr_dep_08_failed_migration_leaves_no_partial_result(
    database_factory, component, tmp_path
):
    directory = tmp_path / "migrations"
    shutil.copytree(migrations_dir(component), directory)
    (directory / "999_broken_probe.sql").write_text(
        "CREATE TABLE broken_probe (id INTEGER);\nSELECT 1 / 0;\n", encoding="utf-8"
    )
    database = database_factory(component, migrate=False)

    result = database.migrate(directory)

    assert result.returncode != 0
    with database.connect_owner() as connection:
        assert connection.execute("SELECT to_regclass('broken_probe')").fetchone()[0] is None
        assert "999_broken_probe" not in applied_ids(connection)
        assert applied_ids(connection) == migration_ids(migrations_dir(component))


@pytest.mark.parametrize("component", COMPONENTS)
def test_nfr_dep_08_concurrent_migration_runs_apply_once(database_factory, component):
    database = database_factory(component, migrate=False)
    directory = migrations_dir(component)

    runs = [yoyo_popen("apply", database.migration_url, directory) for _ in range(2)]
    outcomes = [(run.wait(timeout=120), run.stderr.read()) for run in runs]

    assert [code for code, _ in outcomes] == [0, 0], outcomes
    with database.connect_owner() as connection:
        assert applied_ids(connection) == migration_ids(directory)
        counts = apply_counts(connection)
        assert set(counts) == set(migration_ids(directory))
        assert set(counts.values()) == {1}


@pytest.mark.parametrize("component", COMPONENTS)
def test_nfr_arc_04_application_user_cannot_change_schema(database_factory, component):
    database = database_factory(component)
    table, insert, update = SAMPLE_ROWS[component]
    with database.connect_app(autocommit=True) as connection:
        for statement in (
            "CREATE TABLE app_probe (id INTEGER)",
            f"ALTER TABLE {table} ADD COLUMN app_probe INTEGER",
            f"DROP TABLE {table}",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                connection.execute(statement)

        connection.execute(insert)
        connection.execute(update)
        assert connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 1
        connection.execute(f"DELETE FROM {table}")
        assert connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0


@pytest.mark.parametrize("component", COMPONENTS)
def test_nfr_dep_08_rollback_then_apply_leaves_same_tables(database_factory, component):
    database = database_factory(component)
    with database.connect_owner() as connection:
        schema_before = schema_snapshot(connection)

    rolled_back = database.rollback()
    assert rolled_back.returncode == 0, rolled_back.stderr
    with database.connect_owner() as connection:
        assert user_tables(connection) == set()
        assert applied_ids(connection) == []

    reapplied = database.migrate()
    assert reapplied.returncode == 0, reapplied.stderr
    with database.connect_owner() as connection:
        assert schema_snapshot(connection) == schema_before
