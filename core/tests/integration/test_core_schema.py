"""Core's database enforces its consistency rules.

Requirements: NFR-ARC-04, NFR-DEP-08, FR-NET-05; decisions TD-003 to TD-010 and TD-015 of
add-core-schema-and-contracts, TD-005, TD-006 and TD-008 of add-network-management.
"""

import threading
from datetime import date, datetime, timezone

import psycopg
import pytest
from psycopg import errors
from psycopg.types.json import Jsonb

from testsupport.core_seed import (
    insert_line,
    insert_schedule,
    insert_schedule_trip,
    insert_stop,
    insert_trip,
    seed_trip,
)
from testsupport.database import applied_ids, schema_snapshot, user_tables

pytestmark = pytest.mark.integration

# Without the tables that 009 retires (schedule stops, template stop times): unused by core.
CORE_TABLES_003_TO_007 = (
    "accounts",
    "stops",
    "lines",
    "line_stops",
    "schedules",
    "schedule_trips",
    "trips",
    "trip_stop_times",
    "disruptions",
    "disruption_lines",
    "disruption_stops",
    "disruption_trips",
)


@pytest.fixture
def core_db(database_factory):
    return database_factory("core")


@pytest.fixture
def connection(core_db):
    with core_db.connect_owner(autocommit=True) as connection:
        yield connection


@pytest.fixture
def line_id(connection):
    stops = [insert_stop(connection, f"Stop {index}") for index in range(3)]
    return insert_line(connection, stops)


def insert_account(connection, email: str, role: str = "passenger") -> None:
    connection.execute(
        "INSERT INTO accounts (email, password_hash, role, display_name)"
        " VALUES (%s, 'hash', %s, 'A')",
        (email, role),
    )


def test_nfr_arc_04_duplicate_account_email_rejected(connection):
    insert_account(connection, "ana@example.org")
    with pytest.raises(errors.UniqueViolation):
        insert_account(connection, "Ana@Example.org")


def test_nfr_arc_04_unknown_account_role_rejected(connection):
    insert_account(connection, "staff@example.org", role="staff")
    with pytest.raises(errors.CheckViolation):
        insert_account(connection, "admin@example.org", role="admin")


def test_nfr_arc_04_overlapping_schedules_with_equal_priority_rejected(connection, line_id):
    insert_schedule(
        connection, line_id, status="published", days_of_week=(1, 2, 3, 4, 5),
        valid_from=date(2026, 12, 1), valid_to=date(2026, 12, 31), priority=0,
    )
    holiday = {"valid_from": date(2026, 12, 20), "valid_to": date(2026, 12, 27)}

    with pytest.raises(errors.ExclusionViolation):
        insert_schedule(connection, line_id, status="published", days_of_week=(5, 6), priority=0,
                        **holiday)

    insert_schedule(connection, line_id, status="published", days_of_week=(5, 6), priority=1,
                    **holiday)
    insert_schedule(connection, line_id, status="published", days_of_week=(6, 7), priority=0,
                    **holiday)
    published = connection.execute(
        "SELECT count(*) FROM schedules WHERE line_id = %s AND status = 'published'", (line_id,)
    ).fetchone()[0]
    assert published == 3


def test_nfr_arc_04_concurrent_overlapping_publication_one_commits(core_db, connection, line_id):
    drafts = [insert_schedule(connection, line_id, status="draft") for _ in range(2)]
    outcomes: dict[str, str] = {}

    def publish(schedule_id: str, transaction: psycopg.Connection) -> None:
        try:
            transaction.execute(
                "UPDATE schedules SET status = 'published' WHERE id = %s", (schedule_id,)
            )
            transaction.commit()
            outcomes[schedule_id] = "committed"
        except errors.ExclusionViolation:
            transaction.rollback()
            outcomes[schedule_id] = "rejected"

    with core_db.connect_owner() as first, core_db.connect_owner() as second:
        first.execute("UPDATE schedules SET status = 'published' WHERE id = %s", (drafts[0],))
        # The second publication starts while the first transaction is still open.
        racer = threading.Thread(target=publish, args=(drafts[1], second))
        racer.start()
        first.commit()
        outcomes[drafts[0]] = "committed"
        racer.join(timeout=30)
        assert not racer.is_alive()

    assert sorted(outcomes.values()) == ["committed", "rejected"]
    rejected = next(key for key, value in outcomes.items() if value == "rejected")
    status = connection.execute(
        "SELECT status FROM schedules WHERE id = %s", (rejected,)
    ).fetchone()
    assert status[0] == "draft"


def test_nfr_arc_04_invalid_schedule_window_rejected(connection, line_id):
    with pytest.raises(errors.CheckViolation):
        insert_schedule(
            connection, line_id, valid_from=date(2026, 12, 10), valid_to=date(2026, 12, 9)
        )


def test_fr_net_05_database_rejects_window_over_366_days(connection, line_id):
    # 2027-01-01 to 2028-01-01 spans 366 service days, the longest window (migration 013).
    insert_schedule(connection, line_id, valid_from=date(2027, 1, 1), valid_to=date(2028, 1, 1))
    with pytest.raises(errors.CheckViolation):
        insert_schedule(connection, line_id, valid_from=date(2027, 1, 1), valid_to=date(2028, 1, 2))


@pytest.mark.parametrize(
    "departure_minutes, valid",
    [(None, False), (-1, False), (1440, False), (0, True), (1439, True)],
    ids=["null", "negative", "24:00", "00:00", "23:59"],
)
def test_fr_net_05_template_trip_departure_rules_in_database(
    connection, line_id, departure_minutes, valid
):
    schedule_id = insert_schedule(connection, line_id)
    statement = (
        "INSERT INTO schedule_trips (schedule_id, departure_minutes, capacity) VALUES (%s, %s, 80)"
    )
    if valid:
        connection.execute(statement, (schedule_id, departure_minutes))
        stored = connection.execute("SELECT departure_minutes FROM schedule_trips").fetchall()
        assert stored == [(departure_minutes,)]
        return
    expected = errors.NotNullViolation if departure_minutes is None else errors.CheckViolation
    with pytest.raises(expected):
        connection.execute(statement, (schedule_id, departure_minutes))
    assert connection.execute("SELECT count(*) FROM schedule_trips").fetchone()[0] == 0


@pytest.mark.parametrize("capacity", [0, -5])
def test_nfr_arc_04_template_capacity_not_positive_rejected(connection, line_id, capacity):
    schedule_id = insert_schedule(connection, line_id)
    with pytest.raises(errors.CheckViolation):
        insert_schedule_trip(connection, schedule_id, departure="07:15", capacity=capacity)


def test_nfr_arc_04_duplicate_trip_for_template_and_day_rejected(connection):
    seeded = seed_trip(
        connection,
        service_day=date(2026, 12, 7),
        stop_times=[("07:15", "2026-12-07T07:15:00Z"), ("07:22", "2026-12-07T07:22:00Z")],
    )
    with pytest.raises(errors.UniqueViolation):
        insert_trip(
            connection,
            schedule_trip_id=seeded.schedule_trip_id,
            schedule_id=seeded.schedule_id,
            line_id=seeded.line_id,
            service_day=date(2026, 12, 7),
            stops=[],
        )


@pytest.mark.parametrize("local_minutes", [-1, 2880])
def test_nfr_arc_04_trip_stop_time_out_of_range_rejected(connection, local_minutes):
    seeded = seed_trip(
        connection, service_day=date(2026, 12, 7), stop_times=[("07:15", "2026-12-07T07:15:00Z")]
    )
    instant = datetime(2026, 12, 7, 8, 0, tzinfo=timezone.utc)
    with pytest.raises(errors.CheckViolation):
        connection.execute(
            "INSERT INTO trip_stop_times (trip_id, sequence, stop_id, local_minutes, scheduled_at,"
            " expected_at) VALUES (%s, 2, %s, %s, %s, %s)",
            (seeded.trip_id, seeded.stop_ids[0], local_minutes, instant, instant),
        )


@pytest.mark.parametrize("capacity", [0, -1])
def test_nfr_arc_04_trip_capacity_not_positive_rejected(connection, capacity):
    seeded = seed_trip(
        connection, service_day=date(2026, 12, 7), stop_times=[("07:15", "2026-12-07T07:15:00Z")]
    )
    with pytest.raises(errors.CheckViolation):
        insert_trip(
            connection,
            schedule_trip_id=seeded.schedule_trip_id,
            schedule_id=seeded.schedule_id,
            line_id=seeded.line_id,
            service_day=date(2026, 12, 8),
            stops=[],
            capacity=capacity,
        )


def insert_disruption(connection, kind: str, delay_minutes=None, delay_from_sequence=None) -> str:
    row = connection.execute(
        "INSERT INTO disruptions"
        " (type, description, starts_at, delay_minutes, delay_from_sequence, trips_named)"
        " VALUES (%s, 'Road works', '2026-12-07T06:00:00Z', %s, %s, %s) RETURNING id",
        (kind, delay_minutes, delay_from_sequence, kind == "delay"),
    ).fetchone()
    return str(row[0])


@pytest.mark.parametrize(
    "kind, delay_minutes, delay_from_sequence",
    [("delay", None, 2), ("delay", 10, None), ("delay", None, None), ("diversion", 10, None)],
    ids=["delay-without-minutes", "delay-without-sequence", "delay-without-both",
         "diversion-with-delay-minutes"],
)
def test_nfr_arc_04_incomplete_delay_disruption_rejected(
    connection, kind, delay_minutes, delay_from_sequence
):
    insert_disruption(connection, "delay", delay_minutes=10, delay_from_sequence=2)
    with pytest.raises(errors.CheckViolation):
        insert_disruption(connection, kind, delay_minutes, delay_from_sequence)


def test_nfr_arc_04_duplicate_disruption_scope_entry_rejected(connection):
    seeded = seed_trip(
        connection, service_day=date(2026, 12, 7), stop_times=[("07:15", "2026-12-07T07:15:00Z")]
    )
    disruption_id = insert_disruption(connection, "cancellation")
    for table, column, value in (
        ("disruption_lines", "line_id", seeded.line_id),
        ("disruption_stops", "stop_id", seeded.stop_ids[0]),
        ("disruption_trips", "trip_id", seeded.trip_id),
    ):
        statement = f"INSERT INTO {table} (disruption_id, {column}) VALUES (%s, %s)"
        connection.execute(statement, (disruption_id, value))
        with pytest.raises(errors.UniqueViolation):
            connection.execute(statement, (disruption_id, value))


def test_nfr_dep_08_core_migrations_roll_back_cleanly(core_db):
    with core_db.connect_owner() as connection:
        schema_before = schema_snapshot(connection)

    rolled_back = core_db.rollback()

    assert rolled_back.returncode == 0, rolled_back.stderr
    with core_db.connect_owner() as connection:
        assert user_tables(connection) == set()
        assert applied_ids(connection) == []
        assert schema_snapshot(connection)[3] == []  # btree_gist and intarray dropped
    reapplied = core_db.migrate()
    assert reapplied.returncode == 0, reapplied.stderr
    with core_db.connect_owner() as connection:
        assert schema_snapshot(connection) == schema_before


def test_nfr_arc_04_application_user_can_use_core_tables(core_db):
    with core_db.connect_owner() as connection:
        for table in CORE_TABLES_003_TO_007:
            for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                held = connection.execute(
                    "SELECT has_table_privilege('core_app', %s, %s)", (table, privilege)
                ).fetchone()[0]
                assert held, f"core_app lacks {privilege} on {table}"
        tracking = connection.execute(
            "SELECT has_table_privilege('core_app', '_yoyo_migration', 'INSERT')"
        ).fetchone()[0]
        assert not tracking

    with core_db.connect_app(autocommit=True) as connection:
        seeded = seed_trip(
            connection,
            service_day=date(2026, 12, 7),
            stop_times=[("07:15", "2026-12-07T07:15:00Z")],
        )
        connection.execute("UPDATE trips SET capacity = 90 WHERE id = %s", (seeded.trip_id,))
        assert connection.execute("SELECT count(*) FROM trips").fetchone()[0] == 1


def test_fr_net_05_line_code_unique_regardless_of_case_in_database(connection):
    stops = [insert_stop(connection, f"Stop {index}") for index in range(2)]
    insert_line(connection, stops, code="15E")
    with pytest.raises(errors.UniqueViolation):
        insert_line(connection, stops, code="15e")
    assert connection.execute("SELECT code FROM lines").fetchall() == [("15E",)]


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO stops (name, latitude, longitude) VALUES (' Rossio', 38.7, -9.1)",
        "INSERT INTO stops (name, latitude, longitude) VALUES ('Rossio ', 38.7, -9.1)",
        "INSERT INTO lines (code, name) VALUES (' 15E', 'Algés')",
        "INSERT INTO lines (code, name) VALUES ('15E', 'Algés ')",
    ],
    ids=["stop-name-leading", "stop-name-trailing", "line-code", "line-name"],
)
def test_fr_net_05_untrimmed_names_and_codes_rejected_in_database(connection, statement):
    with pytest.raises(errors.CheckViolation):
        connection.execute(statement)
    assert connection.execute("SELECT count(*) FROM stops").fetchone()[0] == 0
    assert connection.execute("SELECT count(*) FROM lines").fetchone()[0] == 0


@pytest.mark.parametrize(
    "latitude, longitude", [(None, -9.1), (38.7, None)], ids=["latitude", "longitude"]
)
def test_fr_net_05_stop_without_coordinates_rejected_in_database(connection, latitude, longitude):
    with pytest.raises(errors.NotNullViolation):
        connection.execute(
            "INSERT INTO stops (name, latitude, longitude) VALUES ('Rossio', %s, %s)",
            (latitude, longitude),
        )
    assert connection.execute("SELECT count(*) FROM stops").fetchone()[0] == 0


@pytest.mark.parametrize(
    "travel_minutes", [None, -1, 1441], ids=["null", "negative", "above-24-hours"]
)
def test_fr_net_05_line_stop_without_valid_travel_time_rejected_in_database(
    connection, travel_minutes
):
    stop_id = insert_stop(connection, "Rossio")
    line_id = insert_line(connection, [])
    expected = errors.NotNullViolation if travel_minutes is None else errors.CheckViolation
    with pytest.raises(expected):
        connection.execute(
            "INSERT INTO line_stops (line_id, sequence, stop_id, travel_minutes)"
            " VALUES (%s, 1, %s, %s)",
            (line_id, stop_id, travel_minutes),
        )
    assert connection.execute("SELECT count(*) FROM line_stops").fetchone()[0] == 0


def network_rows(connection) -> list:
    return [
        connection.execute(f"SELECT * FROM {table} ORDER BY 1, 2").fetchall()
        for table in ("stops", "lines", "line_stops")
    ]


def test_fr_net_05_migration_008_rollback_keeps_valid_network(core_db):
    # Stops and a line, but no line stops: the only state in which 008 may be rolled back.
    with core_db.connect_owner(autocommit=True) as connection:
        for index in range(3):
            insert_stop(connection, f"Stop {index}")
        insert_line(connection, [], code="15E")
        schema_before = schema_snapshot(connection)
        rows_before = network_rows(connection)

    rolled_back = core_db.rollback(revision="008_network_rules")
    assert rolled_back.returncode == 0, rolled_back.stderr
    with core_db.connect_owner() as connection:
        assert "008_network_rules" not in applied_ids(connection)
        assert "007_disruptions" in applied_ids(connection)
        assert network_rows(connection) == rows_before

    reapplied = core_db.migrate()
    assert reapplied.returncode == 0, reapplied.stderr
    with core_db.connect_owner() as connection:
        assert schema_snapshot(connection) == schema_before
        assert network_rows(connection) == rows_before


def unpublished_index(connection) -> str | None:
    row = connection.execute(
        "SELECT indexdef FROM pg_indexes WHERE indexname = 'outbox_events_unpublished'"
    ).fetchone()
    return row[0] if row else None


def test_nfr_rel_02_unpublished_outbox_index_exists(core_db):
    # The dispatcher's claim (add-event-delivery-retries TD-002) must not scan published rows.
    with core_db.connect_owner() as connection:
        definition = unpublished_index(connection)
    assert definition is not None
    assert "(occurred_at, event_id)" in definition
    assert "WHERE (published_at IS NULL)" in definition

    rolled_back = core_db.rollback(revision="009_outbox_dispatch")
    assert rolled_back.returncode == 0, rolled_back.stderr
    with core_db.connect_owner() as connection:
        assert unpublished_index(connection) is None
        assert "008_network_rules" in applied_ids(connection)

    reapplied = core_db.migrate()
    assert reapplied.returncode == 0, reapplied.stderr
    with core_db.connect_owner() as connection:
        assert unpublished_index(connection) == definition


def published_index(connection) -> str | None:
    row = connection.execute(
        "SELECT indexdef FROM pg_indexes WHERE indexname = 'outbox_events_published'"
    ).fetchone()
    return row[0] if row else None


def test_nfr_dat_01_published_outbox_index_exists(core_db):
    # The purge (add-event-publishing TD-004, TD-006) deletes by published_at: a range scan over
    # the published rows only, never the pending ones.
    with core_db.connect_owner() as connection:
        definition = published_index(connection)
        schema_before = schema_snapshot(connection)
    assert definition is not None
    assert "(published_at)" in definition
    assert "WHERE (published_at IS NOT NULL)" in definition

    rolled_back = core_db.rollback(revision="011_outbox_retention")
    assert rolled_back.returncode == 0, rolled_back.stderr
    with core_db.connect_owner() as connection:
        assert published_index(connection) is None
        assert "011_outbox_retention" not in applied_ids(connection)
        assert "010_disruption_registration" in applied_ids(connection)
        # The 009 index of the claim stays.
        assert unpublished_index(connection) is not None

    reapplied = core_db.migrate()
    assert reapplied.returncode == 0, reapplied.stderr
    with core_db.connect_owner() as connection:
        assert published_index(connection) == definition
        assert schema_snapshot(connection) == schema_before


def test_fr_net_05_migration_008_rollback_refused_while_lines_have_stops(core_db):
    with core_db.connect_owner(autocommit=True) as connection:
        stops = [insert_stop(connection, f"Stop {index}") for index in range(3)]
        insert_line(connection, stops, code="15E", travel_minutes=[0, 4, 9])
        schema_before = schema_snapshot(connection)
        rows_before = network_rows(connection)

    rolled_back = core_db.rollback(revision="008_network_rules")

    assert rolled_back.returncode != 0
    assert "line_stops holds travel times" in rolled_back.stderr + rolled_back.stdout
    with core_db.connect_owner() as connection:
        assert "008_network_rules" in applied_ids(connection)
        assert schema_snapshot(connection) == schema_before
        assert network_rows(connection) == rows_before
        times = connection.execute("SELECT travel_minutes FROM line_stops ORDER BY sequence")
        assert [row[0] for row in times] == [0, 4, 9]


def schedule_rows(connection) -> list:
    return [
        connection.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()
        for table in ("schedules", "schedule_trips")
    ]


def test_fr_net_05_migration_009_rollback_reapplies_without_template_trips(core_db):
    # A schedule, but no template trip: the only state in which 009 may be rolled back.
    with core_db.connect_owner(autocommit=True) as connection:
        stops = [insert_stop(connection, f"Stop {index}") for index in range(2)]
        insert_schedule(connection, insert_line(connection, stops, code="15E"))
        schema_before = schema_snapshot(connection)
        rows_before = schedule_rows(connection)

    rolled_back = core_db.rollback(revision="009_schedule_departures")
    assert rolled_back.returncode == 0, rolled_back.stderr
    with core_db.connect_owner() as connection:
        assert "009_schedule_departures" not in applied_ids(connection)
        assert "008_network_rules" in applied_ids(connection)
        columns = connection.execute(
            "SELECT column_name FROM information_schema.columns"
            " WHERE table_name = 'schedule_trips'"
        )
        assert "departure_minutes" not in {row[0] for row in columns}
        assert schedule_rows(connection) == rows_before

    reapplied = core_db.migrate()
    assert reapplied.returncode == 0, reapplied.stderr
    with core_db.connect_owner() as connection:
        assert schema_snapshot(connection) == schema_before
        assert schedule_rows(connection) == rows_before


def test_fr_net_05_migration_009_rollback_refused_with_template_trips(core_db):
    with core_db.connect_owner(autocommit=True) as connection:
        stops = [insert_stop(connection, f"Stop {index}") for index in range(2)]
        schedule_id = insert_schedule(connection, insert_line(connection, stops, code="15E"))
        insert_schedule_trip(connection, schedule_id, departure="23:30")
        schema_before = schema_snapshot(connection)
        rows_before = schedule_rows(connection)

    rolled_back = core_db.rollback(revision="009_schedule_departures")

    assert rolled_back.returncode != 0
    assert "schedule_trips holds departures" in rolled_back.stderr + rolled_back.stdout
    with core_db.connect_owner() as connection:
        assert "009_schedule_departures" in applied_ids(connection)
        assert schema_snapshot(connection) == schema_before
        assert schedule_rows(connection) == rows_before
        departures = connection.execute("SELECT departure_minutes FROM schedule_trips")
        assert departures.fetchall() == [(1410,)]


# add-disruption-management: migration 010 (TD-009) -----------------------------------------------


def insert_keyed_disruption(connection, key, request_hash) -> None:
    connection.execute(
        "INSERT INTO disruptions (type, description, starts_at, idempotency_key, request_hash)"
        " VALUES ('cancellation', 'Road works', '2026-12-07T06:00:00Z', %s, %s)",
        (key, request_hash),
    )


@pytest.mark.parametrize(
    "kind, trips_named, accepted",
    [
        ("delay", True, True),
        ("delay", False, False),
        ("cancellation", True, True),
        ("cancellation", False, True),
        ("diversion", False, True),
        ("diversion", True, False),
    ],
)
def test_fr_dis_04_trips_named_fits_type(connection, kind, trips_named, accepted):
    delay = (10, 2) if kind == "delay" else (None, None)
    statement = (
        "INSERT INTO disruptions"
        " (type, description, starts_at, delay_minutes, delay_from_sequence, trips_named)"
        " VALUES (%s, 'Road works', '2026-12-07T06:00:00Z', %s, %s, %s)"
    )
    if accepted:
        connection.execute(statement, (kind, *delay, trips_named))
    else:
        with pytest.raises(errors.CheckViolation):
            connection.execute(statement, (kind, *delay, trips_named))


def test_nfr_com_06_disruption_idempotency_key_unique(connection):
    insert_keyed_disruption(connection, "key-1", "hash-a")
    insert_keyed_disruption(connection, None, None)
    insert_keyed_disruption(connection, None, None)  # without a key, each registration is new
    with pytest.raises(errors.UniqueViolation):
        insert_keyed_disruption(connection, "key-1", "hash-b")


@pytest.mark.parametrize(
    "key, request_hash", [("key-1", None), (None, "hash-a")], ids=["key-only", "hash-only"]
)
def test_nfr_com_06_disruption_key_and_hash_set_together(connection, key, request_hash):
    with pytest.raises(errors.CheckViolation):
        insert_keyed_disruption(connection, key, request_hash)


def disruption_rows(connection) -> list:
    return connection.execute(
        "SELECT id, type, description, starts_at FROM disruptions ORDER BY id"
    ).fetchall()


def test_fr_dis_04_migration_010_applies_over_stored_delay(core_db):
    """A delay stored before 010 (a local stack seeded with disruptions) does not stop the
    migration: it is marked trips_named before the check that requires it."""
    rolled_back = core_db.rollback(revision="010_disruption_registration")
    assert rolled_back.returncode == 0, rolled_back.stderr
    with core_db.connect_owner(autocommit=True) as connection:
        connection.execute(
            "INSERT INTO disruptions (type, description, starts_at, delay_minutes,"
            " delay_from_sequence) VALUES ('delay', 'Traffic', '2026-12-07T06:00:00Z', 10, 2)"
        )

    applied = core_db.migrate()
    assert applied.returncode == 0, applied.stderr
    with core_db.connect_owner() as connection:
        assert connection.execute(
            "SELECT type, trips_named FROM disruptions"
        ).fetchall() == [("delay", True)]


def test_nfr_com_06_migration_010_rollback_keeps_disruptions(core_db):
    with core_db.connect_owner(autocommit=True) as connection:
        insert_keyed_disruption(connection, "key-1", "hash-a")
        schema_before = schema_snapshot(connection)
        rows_before = disruption_rows(connection)

    rolled_back = core_db.rollback(revision="010_disruption_registration")
    assert rolled_back.returncode == 0, rolled_back.stderr
    with core_db.connect_owner() as connection:
        assert "010_disruption_registration" not in applied_ids(connection)
        assert "009_schedule_departures" in applied_ids(connection)
        assert disruption_rows(connection) == rows_before
        columns = connection.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'disruptions'"
        ).fetchall()
        assert {"idempotency_key", "request_hash", "trips_named"}.isdisjoint(
            row[0] for row in columns
        )

    reapplied = core_db.migrate()
    assert reapplied.returncode == 0, reapplied.stderr
    with core_db.connect_owner() as connection:
        assert schema_snapshot(connection) == schema_before
        assert disruption_rows(connection) == rows_before


# add-history-and-audit: the audit trail is append-only for the application (TD-003, TD-004) -----

ACTOR = "0b7f3d52-6c1e-4f0a-9d8b-2e4c6a8f1b3d"


def insert_audit_entry(connection) -> str:
    return str(connection.execute(
        "INSERT INTO audit_entries (occurred_at, actor_account_id, entity_type, entity_id, action,"
        " correlation_id, snapshot)"
        " VALUES ('2026-12-08T09:00:00Z', %s, 'stop', gen_random_uuid(), 'created', 'cid-1',"
        " '{\"name\": \"Rato\"}')"
        " RETURNING audit_entry_id",
        (ACTOR,),
    ).fetchone()[0])


def audit_rows(connection) -> list:
    return connection.execute(
        "SELECT audit_entry_id, occurred_at, actor_account_id, entity_type, entity_id, action,"
        " correlation_id, snapshot FROM audit_entries ORDER BY audit_entry_id"
    ).fetchall()


@pytest.fixture
def app_connection(core_db):
    with core_db.connect_app(autocommit=True) as connection:
        yield connection


def test_fr_his_03_app_role_cannot_delete_audit_entry(app_connection):
    entry_id = insert_audit_entry(app_connection)
    before = audit_rows(app_connection)
    with pytest.raises(errors.InsufficientPrivilege):
        app_connection.execute("DELETE FROM audit_entries WHERE audit_entry_id = %s", (entry_id,))
    with pytest.raises(errors.InsufficientPrivilege):
        app_connection.execute("TRUNCATE audit_entries")
    assert audit_rows(app_connection) == before


@pytest.mark.parametrize(
    "assignment",
    [
        "snapshot = '{}'",
        "action = 'updated'",
        "entity_id = gen_random_uuid()",
        "occurred_at = occurred_at - interval '1 day'",
    ],
    ids=["snapshot", "action", "entity_id", "occurred_at"],
)
def test_fr_his_03_app_role_cannot_rewrite_audit_entry(app_connection, assignment):
    entry_id = insert_audit_entry(app_connection)
    before = audit_rows(app_connection)
    with pytest.raises(errors.InsufficientPrivilege):
        app_connection.execute(
            f"UPDATE audit_entries SET {assignment} WHERE audit_entry_id = %s", (entry_id,)
        )
    assert audit_rows(app_connection) == before


def test_nfr_dat_01_app_role_can_anonymise_actor(app_connection):
    entry_id = insert_audit_entry(app_connection)
    (before,) = audit_rows(app_connection)
    updated = app_connection.execute(
        "UPDATE audit_entries SET actor_account_id = NULL"
        " WHERE occurred_at < '2026-12-09T00:00:00Z' AND actor_account_id IS NOT NULL"
    ).rowcount
    assert updated == 1
    (after,) = audit_rows(app_connection)
    assert str(after[0]) == entry_id and after[2] is None
    assert after[:2] + after[3:] == before[:2] + before[3:]


@pytest.mark.parametrize(
    "column, value",
    [("entity_type", "ticket"), ("action", "deleted")],
    ids=["entity_type", "action"],
)
def test_fr_his_03_audit_entry_type_and_action_checked(connection, column, value):
    entry_id = insert_audit_entry(connection)
    with pytest.raises(errors.CheckViolation):
        connection.execute(
            f"UPDATE audit_entries SET {column} = %s WHERE audit_entry_id = %s", (value, entry_id)
        )


def test_fr_his_03_migration_012_rollback_drops_audit_entries(core_db):
    with core_db.connect_owner(autocommit=True) as connection:
        insert_audit_entry(connection)
        schema_before = schema_snapshot(connection)

    rolled_back = core_db.rollback(revision="012_audit_entries")
    assert rolled_back.returncode == 0, rolled_back.stderr
    with core_db.connect_owner() as connection:
        assert "012_audit_entries" not in applied_ids(connection)
        assert "010_disruption_registration" in applied_ids(connection)
        assert "audit_entries" not in user_tables(connection)

    reapplied = core_db.migrate()
    assert reapplied.returncode == 0, reapplied.stderr
    with core_db.connect_owner() as connection:
        assert schema_snapshot(connection) == schema_before
        assert audit_rows(connection) == []


# add-rolling-trip-generation: migration 013 (TD-009) ---------------------------------------------


def window_check(connection) -> str:
    return connection.execute(
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint"
        " WHERE conname = 'schedules_window_check'"
    ).fetchone()[0]


def test_fr_net_05_window_migration_rollback_and_reapply(core_db):
    # Schedules of at most 90 service days: the only state in which 013 may be rolled back.
    with core_db.connect_owner(autocommit=True) as connection:
        stops = [insert_stop(connection, f"Stop {index}") for index in range(2)]
        line_id = insert_line(connection, stops, code="15E")
        insert_schedule(
            connection, line_id, valid_from=date(2027, 1, 1), valid_to=date(2027, 3, 31)
        )
        schema_before = schema_snapshot(connection)
        rows_before = schedule_rows(connection)
        assert "< 366" in window_check(connection)

    rolled_back = core_db.rollback(revision="013_schedule_window_year")
    assert rolled_back.returncode == 0, rolled_back.stderr
    with core_db.connect_owner(autocommit=True) as connection:
        assert "013_schedule_window_year" not in applied_ids(connection)
        assert "012_audit_entries" in applied_ids(connection)
        assert "< 90" in window_check(connection)
        assert schedule_rows(connection) == rows_before
        with pytest.raises(errors.CheckViolation):
            insert_schedule(
                connection, line_id, valid_from=date(2027, 4, 1), valid_to=date(2027, 6, 30)
            )

    reapplied = core_db.migrate()
    assert reapplied.returncode == 0, reapplied.stderr
    with core_db.connect_owner() as connection:
        assert schema_snapshot(connection) == schema_before
        assert schedule_rows(connection) == rows_before
        assert "< 366" in window_check(connection)


def test_fr_net_05_window_migration_rollback_refused_while_longer_schedule_exists(core_db):
    with core_db.connect_owner(autocommit=True) as connection:
        stops = [insert_stop(connection, f"Stop {index}") for index in range(2)]
        line_id = insert_line(connection, stops, code="15E")
        # 2027-01-01 to 2027-04-01 spans 91 service days.
        insert_schedule(connection, line_id, valid_from=date(2027, 1, 1), valid_to=date(2027, 4, 1))
        schema_before = schema_snapshot(connection)
        rows_before = schedule_rows(connection)

    rolled_back = core_db.rollback(revision="013_schedule_window_year")

    assert rolled_back.returncode != 0
    assert "spans more than 90 days" in rolled_back.stderr + rolled_back.stdout
    with core_db.connect_owner() as connection:
        assert "013_schedule_window_year" in applied_ids(connection)
        assert schema_snapshot(connection) == schema_before
        assert schedule_rows(connection) == rows_before
        assert "< 366" in window_check(connection)


# add-staff-account-creation: migration 014 (TD-006) ----------------------------------------------

def insert_account_entry(connection) -> str:
    account_id = "3c6e9f2a-4b7d-4e1a-9c8f-5d2b7a0e3f61"
    return str(connection.execute(
        "INSERT INTO audit_entries (occurred_at, actor_account_id, entity_type, entity_id, action,"
        " correlation_id, snapshot)"
        " VALUES ('2026-12-10T09:00:00Z', %s, 'account', %s, 'created', 'cid-2', %s)"
        " RETURNING audit_entry_id",
        (ACTOR, account_id, Jsonb(
            {"account_id": account_id, "role": "staff", "created_at": "2026-12-10T09:00:00Z"}
        )),
    ).fetchone()[0])


def test_fr_his_03_audit_accepts_account_entity(app_connection):
    entry_id = insert_account_entry(app_connection)
    (row,) = audit_rows(app_connection)
    assert str(row[0]) == entry_id
    assert (row[3], row[5]) == ("account", "created")


def test_fr_his_03_account_entity_migration_rollback_and_reapply(core_db):
    with core_db.connect_owner(autocommit=True) as connection:
        insert_audit_entry(connection)
        schema_before = schema_snapshot(connection)
        rows_before = audit_rows(connection)

    rolled_back = core_db.rollback(revision="014_audit_account_entity")
    assert rolled_back.returncode == 0, rolled_back.stderr
    with core_db.connect_owner(autocommit=True) as connection:
        assert "014_audit_account_entity" not in applied_ids(connection)
        assert "012_audit_entries" in applied_ids(connection)
        assert audit_rows(connection) == rows_before
        with pytest.raises(errors.CheckViolation):
            insert_account_entry(connection)

    reapplied = core_db.migrate()
    assert reapplied.returncode == 0, reapplied.stderr
    with core_db.connect_owner() as connection:
        assert schema_snapshot(connection) == schema_before
        assert audit_rows(connection) == rows_before


def test_fr_his_03_account_entity_rollback_refused_while_account_entry_exists(core_db):
    with core_db.connect_owner(autocommit=True) as connection:
        insert_account_entry(connection)
        schema_before = schema_snapshot(connection)
        rows_before = audit_rows(connection)

    rolled_back = core_db.rollback(revision="014_audit_account_entity")

    assert rolled_back.returncode != 0
    assert "audit_entries holds account entries" in rolled_back.stderr + rolled_back.stdout
    with core_db.connect_owner() as connection:
        assert "014_audit_account_entity" in applied_ids(connection)
        assert schema_snapshot(connection) == schema_before
        assert audit_rows(connection) == rows_before
