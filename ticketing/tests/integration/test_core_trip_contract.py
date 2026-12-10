"""Consumer contract: ticketing reads a real core trip response.

Requirements: NFR-COM-03, NFR-COM-05; decisions TD-012, TD-014.
"""

import threading
from datetime import date

import pytest
from psycopg.types.json import Jsonb
from werkzeug.serving import make_server

from core.app import create_app
from testsupport.core_seed import seed_trip
from ticketing.backfill import CoreBackfillClient
from ticketing.occupancy_repository import OccupancyRepository
from ticketing.trip_read_model import read_model_row

pytestmark = pytest.mark.integration


@pytest.fixture
def core_url(database_factory):
    """Core's real app on a local port, over a migrated and seeded core database."""
    core_db = database_factory("core")
    server = make_server("127.0.0.1", 0, create_app(database_url=core_db.app_url))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", core_db
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def test_nfr_com_03_ticketing_parses_core_trip_response(core_url, database_factory):
    base_url, core_db = core_url
    with core_db.connect_owner(autocommit=True) as connection:
        seeded = seed_trip(
            connection,
            service_day=date(2026, 10, 24),
            stop_times=[("23:50", "2026-10-24T22:50:00Z"), ("24:35", "2026-10-24T23:35:00Z")],
            updated_at="2026-10-01T09:00:00.250000Z",
        )

    # A generous timeout: this checks the response shape, not core's latency.
    snapshot = CoreBackfillClient(base_url, timeout=5).get_trip(seeded.trip_id, "consumer-test")
    row = read_model_row(snapshot)

    assert row.trip_id == seeded.trip_id
    assert row.source_occurred_at.isoformat() == "2026-10-01T09:00:00.250000+00:00"
    assert [stop["local_time"] for stop in row.payload["stops"]] == ["23:50", "24:35"]

    ticketing_db = database_factory("ticketing")
    with ticketing_db.connect_app(autocommit=True) as connection:
        connection.execute(
            "INSERT INTO trip_read_model (trip_id, payload, source_occurred_at)"
            " VALUES (%s, %s, %s)",
            (row.trip_id, Jsonb(row.payload), row.source_occurred_at),
        )
        stored = connection.execute(
            "SELECT payload, source_occurred_at FROM trip_read_model WHERE trip_id = %s",
            (row.trip_id,),
        ).fetchone()
    assert stored[0] == snapshot
    assert stored[1] == row.source_occurred_at


def test_nfr_com_05_cold_occupancy_recovers_from_core_database_timeout(
    app, database, core_url,
):
    base_url, core_db = core_url
    with core_db.connect_owner() as connection:
        trip = seed_trip(
            connection,
            service_day=date(2026, 12, 8),
            stop_times=[("13:00", "2026-12-08T13:00:00Z"), ("13:20", "2026-12-08T13:20:00Z")],
            capacity=6,
        )

    pauses: list[float] = []
    # Measure retry scheduling independently of the speed of the local test runner.
    app.config["OCCUPANCY_BACKFILL"] = CoreBackfillClient(base_url, timeout=5, sleep=pauses.append)
    client = app.test_client()
    url = f"/api/v1/trips/{trip.trip_id}/occupancy"
    repository = OccupancyRepository(database.app_url)
    with core_db.connect_owner() as connection:
        connection.execute("LOCK TABLE trips IN ACCESS EXCLUSIVE MODE")
        response = client.get(url)
        assert (response.status_code, response.json["error"]["code"]) == (
            503, "DEPENDENCY_UNAVAILABLE",
        )
    assert pauses == [0.05, 0.1]
    assert repository.trip(trip.trip_id) is None

    response = client.get(url)
    assert response.status_code == 200
    assert response.json["capacity"] == response.json["available_capacity"] == 6
    assert repository.trip(trip.trip_id)["payload"]["capacity"] == 6

    with core_db.connect_owner() as connection:
        connection.execute("LOCK TABLE trips IN ACCESS EXCLUSIVE MODE")
        cached = client.get(url)
    assert (cached.status_code, cached.json) == (200, response.json)
    assert pauses == [0.05, 0.1]
