import shutil
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import psycopg
import pytest

from testsupport.database import apply_counts, migrations_dir

pytestmark = pytest.mark.integration
INSTANT = "2026-12-05T13:00:00Z"


def test_nfr_dep_08_ticketing_migration(database_factory, tmp_path):
    db = database_factory("ticketing", migrate=False)
    directory = migrations_dir("ticketing")
    for path in directory.glob("00[12]*.sql"):
        shutil.copy(path, tmp_path)
    assert db.migrate(tmp_path).returncode == 0
    event, trip = uuid4(), uuid4()
    with db.connect_app() as conn:
        conn.execute("INSERT INTO processed_events (event_id) VALUES (%s)", (event,))
        conn.execute("INSERT INTO trip_read_model VALUES (%s, '{}', %s)", (trip, INSTANT))
    for _ in range(2):
        result = db.migrate()
        assert result.returncode == 0, result.stderr
    with db.connect_owner() as conn:
        assert conn.execute("SELECT event_id FROM processed_events").fetchone() == (event,)
        assert conn.execute("SELECT trip_id FROM trip_read_model").fetchone() == (trip,)
        assert apply_counts(conn)["003_ticketing_domain"] == 1
    result = db.rollback()
    assert result.returncode == 0, result.stderr
    assert db.migrate().returncode == 0


def purchase(conn, revision):
    return conn.execute(
        "INSERT INTO purchases (revision_id, account_id, amount, currency, idempotency_key,"
        " purchased_at, status) VALUES (%s, gen_random_uuid(), 160, 'EUR', 'purchase', %s,"
        " 'completed') RETURNING purchase_id, account_id",
        (revision, INSTANT),
    ).fetchone()


def issued_purchase(conn):
    (type_id,) = conn.execute(
        "INSERT INTO ticket_types DEFAULT VALUES RETURNING ticket_type_id"
    ).fetchone()
    (revision,) = conn.execute(
        "INSERT INTO ticket_type_revisions (ticket_type_id, revision, name, amount, currency,"
        " validity_minutes, permitted_journeys, conditions)"
        " VALUES (%s, 1, 'Single', 160, 'EUR', 60, 1, 'All lines') RETURNING revision_id",
        (type_id,),
    ).fetchone()
    return purchase(conn, revision)


def issue(conn, purchase_row):
    return conn.execute(
        "INSERT INTO tickets (purchase_id, account_id, state, remaining_journeys, valid_from,"
        " valid_until) VALUES (%s, %s, 'issued', 1, %s, %s) RETURNING ticket_id",
        (*purchase_row, INSTANT, "2026-12-05T14:00:00Z"),
    ).fetchone()[0]


def test_nfr_arc_04_duplicate_purchase_issuance(database_factory):
    db = database_factory("ticketing")
    with db.connect_app() as conn:
        purchase_row = issued_purchase(conn)
    ready = Barrier(2, timeout=10)

    def try_issue(_):
        with db.connect_app() as conn:
            ready.wait()
            try:
                issue(conn, purchase_row)
            except psycopg.errors.UniqueViolation:
                return False
            return True

    with ThreadPoolExecutor(max_workers=2) as workers:
        assert sorted(workers.map(try_issue, range(2))) == [False, True]


def test_nfr_arc_04_missing_revision(database_factory):
    db = database_factory("ticketing")
    with db.connect_app() as conn, pytest.raises(psycopg.errors.ForeignKeyViolation):
        purchase(conn, uuid4())


def test_nfr_arc_04_occupancy_records_only_accepted_boardings_once(database_factory):
    db = database_factory("ticketing")
    with db.connect_app(autocommit=True) as conn:
        purchase_row = issued_purchase(conn)
        ticket = issue(conn, purchase_row)
        trip = uuid4()
        conn.execute("INSERT INTO trip_read_model VALUES (%s, '{}', %s)", (trip, INSTANT))
        insert = (
            "INSERT INTO trip_occupancy_observations"
            " (trip_id, version, observed_at, occupancy, capacity, validation_id)"
            " VALUES (%s, %s, %s, 1, 40, %s)"
        )
        for decision, reason in (("accepted", None), ("rejected", "TICKET_EXPIRED")):
            (validation,) = conn.execute(
                "INSERT INTO validations (ticket_id, account_id, idempotency_key, trip_id,"
                " stop_id, line_id, validated_at, decision, reason_code)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING validation_id",
                (
                    ticket,
                    purchase_row[1],
                    decision,
                    trip,
                    uuid4(),
                    uuid4(),
                    INSTANT,
                    decision,
                    reason,
                ),
            ).fetchone()
            if decision == "accepted":
                conn.execute(insert, (trip, 1, INSTANT, validation))
                with pytest.raises(psycopg.errors.UniqueViolation):
                    conn.execute(insert, (trip, 2, INSTANT, validation))
            else:
                with pytest.raises(psycopg.errors.ForeignKeyViolation):
                    conn.execute(insert, (trip, 2, INSTANT, validation))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("DELETE FROM validations")


def test_fr_val_03_rejected_validation_requires_contract_reason_code(database_factory):
    db = database_factory("ticketing")
    with db.connect_app(autocommit=True) as conn:
        purchase_row = issued_purchase(conn)
        ticket = issue(conn, purchase_row)
        trip = uuid4()
        conn.execute("INSERT INTO trip_read_model VALUES (%s, '{}', %s)", (trip, INSTANT))
        insert = (
            "INSERT INTO validations (ticket_id, account_id, idempotency_key, trip_id,"
            " stop_id, line_id, validated_at, decision, reason_code)"
            " VALUES (%s, %s, 'boarding', %s, %s, %s, %s, 'rejected', %s)"
        )
        fields = (ticket, purchase_row[1], trip, uuid4(), uuid4(), INSTANT)
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(insert, (*fields, "ticket expired"))
        conn.execute(insert, (*fields, "TICKET_EXPIRED"))
