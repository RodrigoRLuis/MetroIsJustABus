import shutil
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier
from uuid import uuid4

import psycopg
import pytest
from psycopg.types.json import Jsonb

from testsupport.database import migrations_dir
from ticketing.occupancy_repository import OccupancyRepository
from ticketing.occupancy_service import OccupancyProjector
from ticketing.tests.test_occupancy import boarding, path, snapshot
from ticketing.tests.test_ticketing_schema import INSTANT, issue, issued_purchase
from ticketing.trip_read_model import read_model_row
from ticketing.validation_repository import ValidationTransaction

pytestmark = pytest.mark.integration
ENDPOINT = "/api/v1/validations"


def provision(database, token):
    trip = snapshot(updated_at=datetime.fromisoformat(INSTANT))
    trip["service_day"] = "2026-12-05"
    for stop, expected in zip(trip["stops"], ("12:55", "14:30"), strict=True):
        stop.update(
            local_time=expected,
            scheduled_at=f"2026-12-05T{expected}:00Z",
            expected_at=f"2026-12-05T{expected}:00Z",
        )
    OccupancyRepository(database.app_url).retain_trip(read_model_row(trip))
    with database.connect_app() as conn:
        purchase = issued_purchase(conn)
        ticket = issue(conn, purchase)
    headers = {
        "Authorization": "Bearer " + token(role="passenger", sub=str(purchase[1])),
        "Idempotency-Key": "boarding",
    }
    intent = {
        "ticket_id": str(ticket),
        "trip_id": trip["trip_id"],
        "stop_id": trip["stops"][0]["stop_id"],
        "validated_at": "2026-12-05T13:10:00Z",
    }
    return intent, headers, trip


@pytest.fixture
def ready(app, database, token):
    app.config["VALIDATION_CLOCK"] = lambda: datetime.fromisoformat(INSTANT)
    app.config["OCCUPANCY_CLOCK"] = app.config["VALIDATION_CLOCK"]
    app.config["VALIDATION_BACKFILL"] = None
    return provision(database, token)


def test_fr_val_01_validation_http_decisions(app, ready):
    intent, headers, _ = ready
    with app.test_client() as client:
        for invalid in (
            {**intent, "validated_at": "2026-12-05T13:10:00"},
            {**intent, "validated_at": "2026-12-05T13:10:00+00:99"},
            {**intent, "ticket_id": 1},
            {**intent, "extra": False},
        ):
            assert client.post(ENDPOINT, json=invalid, headers=headers).status_code == 400
        assert client.post(
            ENDPOINT, json=intent, headers={**headers, "Idempotency-Key": " "}
        ).status_code == 400
        outside = client.post(ENDPOINT, json={**intent, "stop_id": str(uuid4())}, headers=headers)
        assert (outside.status_code, outside.json["error"]["code"]) == (422, "STOP_OUTSIDE_TRIP")
        missing_trip = client.post(
            ENDPOINT, json={**intent, "trip_id": str(uuid4())}, headers=headers
        )
        assert missing_trip.status_code == 503
        accepted = client.post(ENDPOINT, json=intent, headers=headers)
        assert accepted.status_code == 200
        assert accepted.json["decision"] == "accepted"
        assert accepted.json["validated_at"] == INSTANT


def test_nfr_sec_01_validation_requires_owned_passenger_ticket(app, ready, token):
    intent, headers, _ = ready
    client = app.test_client()
    assert client.post(ENDPOINT, json=intent).status_code == 401
    staff = {**headers, "Authorization": "Bearer " + token(role="staff")}
    assert client.post(ENDPOINT, json=intent, headers=staff).status_code == 403
    other = {**headers, "Authorization": "Bearer " + token(role="passenger")}
    other["X-Correlation-Id"] = str(uuid4())
    foreign = client.post(ENDPOINT, json=intent, headers=other)
    unknown = client.post(ENDPOINT, json={**intent, "ticket_id": str(uuid4())}, headers=other)
    assert (foreign.status_code, foreign.json) == (unknown.status_code, unknown.json)
    assert foreign.status_code == 404


def test_fr_val_04_accepted_validation_is_recorded(app, database, ready):
    intent, headers, _ = ready
    result = app.test_client().post(ENDPOINT, json=intent, headers=headers)
    assert result.status_code == 200
    with database.connect_app() as conn:
        row = conn.execute(
            "SELECT validation_id, decision, submitted_at FROM validations"
        ).fetchone()
    assert (str(row[0]), row[1], row[2]) == (
        result.json["validation_id"], "accepted", datetime.fromisoformat(intent["validated_at"]),
    )


def test_fr_val_05_validation_consumes_one_journey(app, database, ready):
    intent, headers, _ = ready
    response = app.test_client().post(ENDPOINT, json=intent, headers=headers)
    assert response.status_code == 200, response.json
    with database.connect_app() as conn:
        assert conn.execute("SELECT state, remaining_journeys FROM tickets").fetchone() == (
            "exhausted", 0,
        )


def parallel_boardings(app, requests):
    start = Barrier(2, timeout=5)

    def submit(values):
        intent, headers = values
        start.wait()
        return app.test_client().post(ENDPOINT, json=intent, headers=headers)

    with ThreadPoolExecutor(max_workers=2) as workers:
        return list(workers.map(submit, requests))


def test_fr_val_06_validation_replays_original_decision(app, database, ready):
    intent, headers, _ = ready
    equivalent = {**intent, "validated_at": "2026-12-05T14:10:00+01:00"}
    first, replay = parallel_boardings(app, [(intent, headers), (equivalent, headers)])
    assert first.status_code == replay.status_code == 200
    assert first.json == replay.json
    changed = {**intent, "trip_id": str(uuid4())}
    conflict = app.test_client().post(ENDPOINT, json=changed, headers=headers)
    assert (conflict.status_code, conflict.json["error"]["code"]) == (409, "IDEMPOTENCY_CONFLICT")
    with database.connect_app() as conn:
        assert conn.execute("SELECT count(*) FROM validations").fetchone() == (1,)


def test_fr_val_07_concurrent_validations_preserve_journeys(app, database, ready):
    intent, headers, _ = ready
    other = {**headers, "Idempotency-Key": "other boarding"}
    responses = parallel_boardings(app, [(intent, headers), (intent, other)])
    assert [response.status_code for response in responses] == [200, 200]
    assert sorted(response.json["decision"] for response in responses) == ["accepted", "rejected"]
    with database.connect_app() as conn:
        assert conn.execute("SELECT remaining_journeys FROM tickets").fetchone() == (0,)


def test_fr_val_08_rejected_validation_is_recorded(app, database, ready):
    intent, headers, _ = ready
    app.config["VALIDATION_CLOCK"] = lambda: datetime.fromisoformat("2026-12-05T14:00:00Z")
    response = app.test_client().post(ENDPOINT, json=intent, headers=headers)
    assert response.status_code == 200
    assert response.json["reason_code"] == "TICKET_EXPIRED"
    with database.connect_app() as conn:
        assert conn.execute("SELECT decision, reason_code FROM validations").fetchone() == (
            "rejected", "TICKET_EXPIRED",
        )
        assert conn.execute("SELECT remaining_journeys FROM tickets").fetchone() == (1,)


def test_fr_val_02_validation_outside_trip_does_not_consume_journey(app, database, ready):
    intent, headers, trip = ready
    trip["stops"][0]["expected_at"] = "2026-12-05T13:15:00Z"
    trip["updated_at"] = "2026-12-05T13:00:01Z"
    OccupancyRepository(database.app_url).retain_trip(read_model_row(trip))
    client = app.test_client()
    early = client.post(ENDPOINT, json=intent, headers=headers)
    assert (early.status_code, early.json["reason_code"]) == (200, "TRIP_OUTSIDE_BOARDING_WINDOW")
    app.config["VALIDATION_CLOCK"] = lambda: datetime.fromisoformat("2026-12-05T13:15:00Z")
    assert client.post(ENDPOINT, json=intent, headers=headers).json == early.json
    with database.connect_app() as conn:
        assert conn.execute("SELECT remaining_journeys FROM tickets").fetchone() == (1,)
    fresh_key = {**headers, "Idempotency-Key": "on time"}
    assert client.post(ENDPOINT, json=intent, headers=fresh_key).json["decision"] == "accepted"


def test_fr_val_02_terminal_validation_has_no_effect(app, database, ready):
    intent, headers, trip = ready
    client = app.test_client()
    terminal = trip["stops"][-1]
    invalid = client.post(
        ENDPOINT, json={**intent, "stop_id": terminal["stop_id"]}, headers=headers
    )
    assert (invalid.status_code, invalid.json["error"]["code"]) == (422, "STOP_OUTSIDE_TRIP")

    replacement = str(uuid4())
    terminal.update(not_served=True, alternative_stop_id=replacement)
    trip["updated_at"] = "2026-12-05T13:00:01Z"
    OccupancyRepository(database.app_url).retain_trip(read_model_row(trip))
    diverted = client.post(ENDPOINT, json={**intent, "stop_id": replacement}, headers=headers)
    assert (diverted.status_code, diverted.json["error"]["code"]) == (422, "STOP_OUTSIDE_TRIP")
    with database.connect_app() as conn:
        assert conn.execute("SELECT count(*) FROM validations").fetchone() == (0,)
        assert conn.execute("SELECT remaining_journeys FROM tickets").fetchone() == (1,)
    assert client.post(ENDPOINT, json=intent, headers=headers).json["decision"] == "accepted"


def test_nfr_rel_01_failed_validation_transaction_rolls_back(app, database, ready, monkeypatch):
    intent, headers, _ = ready

    def fail(*args):
        raise psycopg.OperationalError("simulated write failure")

    client = app.test_client()
    with monkeypatch.context() as failure:
        failure.setattr(ValidationTransaction, "consume", fail)
        assert client.post(ENDPOINT, json=intent, headers=headers).status_code == 503
    with database.connect_app() as conn:
        assert conn.execute("SELECT count(*) FROM validations").fetchone() == (0,)
        assert conn.execute("SELECT remaining_journeys FROM tickets").fetchone() == (1,)
    assert client.post(ENDPOINT, json=intent, headers=headers).json["decision"] == "accepted"


def test_nfr_dat_01_validation_migration_preserves_history(database_factory, tmp_path):
    database = database_factory("ticketing", migrate=False)
    for sql in migrations_dir("ticketing").glob("00[1-4]*.sql"):
        shutil.copy(sql, tmp_path)
    initial = database.migrate(tmp_path)
    assert initial.returncode == 0, initial.stderr
    trip = snapshot()
    row = read_model_row(trip)
    with database.connect_app() as conn:
        conn.execute(
            "INSERT INTO trip_read_model (trip_id, payload, source_occurred_at) "
            "VALUES (%s, %s, %s)",
            (row.trip_id, Jsonb(row.payload), row.source_occurred_at),
        )
    validation = boarding(database, trip)
    upgrade = database.migrate()
    assert upgrade.returncode == 0, upgrade.stderr
    with database.connect_app() as conn:
        assert conn.execute("SELECT validation_id, submitted_at FROM validations").fetchone() == (
            validation, None,
        )


def test_fr_val_04_committed_boarding_projects_once(app, database, ready):
    intent, headers, trip = ready
    client = app.test_client()
    result = client.post(ENDPOINT, json=intent, headers=headers)
    assert result.json["decision"] == "accepted"
    assert client.post(ENDPOINT, json=intent, headers=headers).json == result.json
    fresh_key = {**headers, "Idempotency-Key": "after boarding"}
    assert client.post(ENDPOINT, json=intent, headers=fresh_key).json["decision"] == "rejected"

    for _ in range(2):
        OccupancyProjector(OccupancyRepository(database.app_url)).project_batch()

    assert client.get(path(trip)).json["occupancy"] == 1
    with database.connect_app() as conn:
        rows = conn.execute("SELECT validation_id FROM trip_occupancy_observations").fetchall()
    assert [str(row[0]) for row in rows] == [result.json["validation_id"]]
