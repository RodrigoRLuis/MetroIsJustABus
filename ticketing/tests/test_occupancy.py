from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from unittest.mock import Mock
from uuid import uuid4

import pytest

from testsupport import contracts
from ticketing.backfill import CoreBackfillClient, DependencyUnavailable, TripNotFound
from ticketing.occupancy_repository import OccupancyProjectionRepository, OccupancyRepository
from ticketing.occupancy_service import OccupancyProjector
from ticketing.tests.test_ticketing_schema import issue, issued_purchase
from ticketing.trip_read_model import read_model_row

pytestmark = pytest.mark.integration
TRIP_SCHEMA = contracts.CONTRACTS / "schemas/trip-v1.schema.json"
OCCUPANCY_SCHEMA = (
    contracts.uri(contracts.CONTRACTS / "openapi/ticketing-v1.yaml")
    + "#/components/schemas/Occupancy"
)
START = datetime(2026, 12, 8, 12, tzinfo=timezone.utc)


def snapshot(capacity=4, trip_id=None, updated_at=START):
    template = contracts.load(TRIP_SCHEMA)["examples"][0]
    stops = [
        {
            **stop,
            "local_time": time,
            "scheduled_at": f"2026-12-08T{time}:00Z",
            "expected_at": f"2026-12-08T{time}:00Z",
        }
        for stop, time in zip(template["stops"], ("11:55", "12:20"), strict=True)
    ]
    return {
        **template,
        "trip_id": str(trip_id or uuid4()),
        "capacity": capacity,
        "updated_at": updated_at.isoformat(),
        "service_day": "2026-12-08",
        "stops": stops,
    }


def path(trip, *, staff=False):
    prefix = "/api/v1/admin" if staff else "/api/v1"
    return f"{prefix}/trips/{trip['trip_id']}/occupancy"


@pytest.fixture
def repository(database):
    return OccupancyRepository(database.app_url)


@pytest.fixture
def trip(repository):
    selected = snapshot()
    repository.retain_trip(read_model_row(selected))
    return selected


def boarding(database, trip, decision="accepted", *, validated_at=START):
    with database.connect_app() as conn:
        purchase = issued_purchase(conn)
        ticket = issue(conn, purchase)
        return conn.execute(
            """
            INSERT INTO validations (ticket_id, account_id, idempotency_key, trip_id,
                stop_id, line_id, validated_at, decision, reason_code)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING validation_id
            """,
            (
                ticket, purchase[1], str(uuid4()), trip["trip_id"], uuid4(),
                trip["line_id"], validated_at, decision,
                None if decision == "accepted" else "TICKET_EXPIRED",
            ),
        ).fetchone()[0]


def test_fr_occ_01_known_trip_capacity(app, trip):
    app.config["OCCUPANCY_BACKFILL"] = None
    result = app.test_client().get(path(trip))
    assert result.status_code == 200
    assert result.json == {
        "trip_id": trip["trip_id"],
        "observed_at": "2026-12-08T12:00:00Z",
        "capacity": 4,
        "occupancy": 0,
        "available_capacity": 4,
    }
    assert not contracts.errors(OCCUPANCY_SCHEMA, result.json)


def test_nfr_com_05_occupancy_backfill(app, repository):
    missing, cold = snapshot(), snapshot()
    correlation_id = str(uuid4())
    backfill = Mock(spec=CoreBackfillClient)
    app.config["OCCUPANCY_BACKFILL"] = backfill
    client = app.test_client()
    backfill.get_trip.side_effect = [TripNotFound(), DependencyUnavailable(), cold]
    assert client.get(path(missing)).status_code == 404
    down = client.get(path(cold))
    assert (down.status_code, down.json["error"]["code"]) == (503, "DEPENDENCY_UNAVAILABLE")
    ready = client.get(path(cold), headers={"X-Correlation-Id": correlation_id})
    assert ready.status_code == 200
    backfill.get_trip.assert_called_with(cold["trip_id"], correlation_id)
    assert repository.trip(cold["trip_id"])["payload"] == cold

    newer = snapshot(8, cold["trip_id"], START + timedelta(seconds=1))
    repository.retain_trip(read_model_row(newer))
    assert repository.retain_trip(read_model_row(cold))["payload"] == newer
    backfill.reset_mock()
    assert client.get(path(cold)).json["capacity"] == 8
    backfill.get_trip.assert_not_called()
    app.config["TICKETING_DATABASE_URL"] = None
    assert client.get(path(cold)).status_code == 503


def test_fr_occ_03_current_occupancy(app, database, repository, trip):
    boarding(database, trip)
    OccupancyProjector(repository).project_batch()
    result = app.test_client().get(path(trip))
    assert result.status_code == 200
    assert result.json["occupancy"] == 1
    assert result.json["available_capacity"] == 3
    assert not contracts.errors(OCCUPANCY_SCHEMA, result.json)


def test_fr_occ_04_occupancy_history(app, database, trip, headers):
    client = app.test_client()
    endpoint = path(trip, staff=True)
    empty = client.get(endpoint, headers=headers)
    assert (empty.status_code, empty.json) == (200, [])
    next_instant = START + timedelta(minutes=5)
    with database.connect_app() as conn:
        conn.execute(
            """
            INSERT INTO trip_occupancy_observations
                (trip_id, version, observed_at, occupancy, capacity)
            VALUES (%s, 1, %s, 2, 5), (%s, 2, %s, 3, 6)
            """,
            (trip["trip_id"], START, trip["trip_id"], next_instant),
        )
    all_rows = client.get(endpoint, headers=headers)
    assert [row["capacity"] for row in all_rows.json] == [5, 6]
    bounds = {"from": START.isoformat(), "until": next_instant.isoformat()}
    bounded = client.get(endpoint, headers=headers, query_string=bounds)
    assert bounded.json == all_rows.json[:1]
    invalid = client.get(endpoint, headers=headers, query_string={"from": "2026-12-08"})
    assert invalid.status_code == 400
    assert client.get(
        endpoint, headers=headers, query_string={"from": bounds["until"], "until": bounds["from"]}
    ).status_code == 400


def test_nfr_sec_01_occupancy_history_access(app, trip, token):
    client = app.test_client()
    endpoint = path(trip, staff=True)
    invalid = {"Authorization": "Bearer invalid"}
    passenger = {"Authorization": "Bearer " + token(role="passenger")}
    assert client.get(endpoint).status_code == 401
    assert client.get(endpoint, headers=invalid).status_code == 401
    assert client.get(endpoint, headers=passenger).status_code == 403


def test_nfr_com_05_occupancy_history_storage_failure(app, database, trip, headers):
    endpoint = path(trip, staff=True)
    with database.connect_owner() as conn:
        conn.execute("LOCK TABLE trip_occupancy_observations IN ACCESS EXCLUSIVE MODE")
        failed = app.test_client().get(endpoint, headers=headers)
        assert (failed.status_code, failed.json["error"]["code"]) == (503, "DEPENDENCY_UNAVAILABLE")
    assert app.test_client().get(endpoint, headers=headers).status_code == 200


def test_fr_occ_02_project_boarding(database, repository, trip):
    accepted = boarding(database, trip)
    rejected = boarding(database, trip, "rejected")
    projector = OccupancyProjector(repository)
    projector.project_batch()
    projector.project_boarding(rejected)
    with database.connect_app() as conn:
        assert conn.execute(
            "SELECT validation_id, occupancy FROM trip_occupancy_observations"
        ).fetchall() == [(accepted, 1)]


def test_fr_occ_06_projection_is_idempotent(database, repository, trip, monkeypatch):
    validation_id = boarding(database, trip)
    second = boarding(database, trip)
    append = OccupancyProjectionRepository.append_boarding

    def interrupt(transaction, *args):
        append(transaction, *args)
        raise RuntimeError("interrupted projection")

    with monkeypatch.context() as patch:
        patch.setattr(OccupancyProjectionRepository, "append_boarding", interrupt)
        with pytest.raises(RuntimeError, match="interrupted projection"):
            OccupancyProjector(repository).project_boarding(validation_id)
    assert repository.history(trip["trip_id"], None, None) == []

    ready = Barrier(3, timeout=5)

    def project(identifier):
        ready.wait()
        OccupancyProjector(repository).project_boarding(identifier)

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(project, [validation_id, validation_id, second]))
    OccupancyProjector(repository).project_batch()
    with database.connect_app() as conn:
        rows = conn.execute(
            "SELECT validation_id, version, occupancy FROM trip_occupancy_observations"
            " ORDER BY version"
        ).fetchall()
    assert {row[0] for row in rows} == {validation_id, second}
    assert [row[1:] for row in rows] == [(1, 1), (2, 2)]


def test_fr_occ_03_capacity_bounds(app, database, repository):
    selected = snapshot(capacity=2)
    repository.retain_trip(read_model_row(selected))
    for _ in range(3):
        boarding(database, selected)
    OccupancyProjector(repository).project_batch()
    client = app.test_client()
    assert client.get(path(selected)).json["occupancy"] == 2
    repository.retain_trip(
        read_model_row(snapshot(1, selected["trip_id"], START + timedelta(minutes=1)))
    )
    lower = client.get(path(selected)).json
    assert (lower["occupancy"], lower["available_capacity"]) == (1, 0)
    repository.retain_trip(
        read_model_row(snapshot(5, selected["trip_id"], START + timedelta(minutes=2)))
    )
    higher = client.get(path(selected)).json
    assert (higher["occupancy"], higher["available_capacity"]) == (3, 2)
    history = repository.history(selected["trip_id"], None, None)
    assert [row["capacity"] for row in history] == [2, 2, 2]


@pytest.mark.parametrize("batch_size", [1, 32])
def test_fr_occ_02_projection_isolates_failed_trip(database, repository, trip, caplog, batch_size):
    bad = snapshot()
    repository.retain_trip(read_model_row(bad))
    boarding(database, bad)
    boarding(database, trip, validated_at=START + timedelta(seconds=1))
    with database.connect_app() as conn:
        conn.execute(
            "UPDATE trip_read_model SET payload = jsonb_set(payload, '{capacity}', '0')"
            " WHERE trip_id = %s",
            (bad["trip_id"],),
        )

    projector = OccupancyProjector(repository)
    projector.project_batch(limit=batch_size)
    if batch_size == 1:
        projector.project_batch(limit=batch_size)
    assert repository.projected_boardings(trip["trip_id"])["boardings"] == 1
    assert repository.projected_boardings(bad["trip_id"])["boardings"] == 0
    assert "Occupancy boarding projection failed (DependencyUnavailable)" in caplog.text

    repaired = snapshot(4, bad["trip_id"], START + timedelta(seconds=2))
    repository.retain_trip(read_model_row(repaired))
    projector.project_batch(limit=batch_size)
    projector.project_batch(limit=batch_size)
    assert repository.projected_boardings(bad["trip_id"])["boardings"] == 1
    assert repository.projected_boardings(trip["trip_id"])["boardings"] == 1
