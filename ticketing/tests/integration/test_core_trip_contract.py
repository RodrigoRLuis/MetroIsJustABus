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
