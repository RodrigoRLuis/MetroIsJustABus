"""Ticketing backfill from core's public trip endpoint (NFR-COM-05, NFR-COM-03; TD-014)."""

import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from testsupport import contracts
from ticketing.backfill import CoreBackfillClient, DependencyUnavailable, TripNotFound
from ticketing.trip_read_model import InvalidTripSnapshot, read_model_row

TRIP = contracts.load(contracts.CONTRACTS / "schemas" / "trip-v1.schema.json")["examples"][0]


@contextmanager
def stub_core(
    status: int, body: dict, *, withhold_response: bool = False,
) -> Iterator[tuple[str, list[dict]]]:
    """Record each request and optionally hold it open until the test finishes."""
    requests: list[dict] = []
    finished = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - http.server naming
            requests.append({"path": self.path, "correlation_id": self.headers["X-Correlation-Id"]})
            if withhold_response:
                finished.wait()
                return
            payload = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", requests
    finally:
        finished.set()
        server.shutdown()
        thread.join()
        server.server_close()


def error_body(code: str) -> dict:
    return {"error": {"code": code, "message": "m", "correlation_id": "c"}}


def test_nfr_com_05_backfill_requests_public_trip_endpoint():
    with stub_core(200, TRIP) as (base_url, requests):
        trip = CoreBackfillClient(base_url).get_trip(TRIP["trip_id"], "correlation-backfill")

    assert requests == [
        {"path": f"/api/v1/trips/{TRIP['trip_id']}", "correlation_id": "correlation-backfill"}
    ]
    assert trip == TRIP


def test_nfr_com_05_backfill_trip_not_found_is_not_retried():
    pauses: list[float] = []
    with stub_core(404, error_body("TRIP_NOT_FOUND")) as (base_url, requests):
        client = CoreBackfillClient(base_url, sleep=pauses.append)
        with pytest.raises(TripNotFound):
            client.get_trip(TRIP["trip_id"], "correlation")

    assert len(requests) == 1
    assert pauses == []


def test_nfr_com_05_backfill_retries_dependency_failures_with_backoff():
    pauses: list[float] = []
    with stub_core(503, error_body("DEPENDENCY_UNAVAILABLE")) as (base_url, requests):
        client = CoreBackfillClient(base_url, sleep=pauses.append)
        with pytest.raises(DependencyUnavailable):
            client.get_trip(TRIP["trip_id"], "correlation")

    assert len(requests) == 3
    assert pauses == [0.05, 0.1]


def test_nfr_com_05_backfill_times_out_and_retries():
    pauses: list[float] = []
    trip_id = TRIP["trip_id"]
    with stub_core(200, TRIP, withhold_response=True) as (base_url, requests):
        client = CoreBackfillClient(base_url, sleep=pauses.append)
        with pytest.raises(DependencyUnavailable, match="retries exhausted"):
            client.get_trip(trip_id, "correlation")

    assert requests == [
        {"path": f"/api/v1/trips/{trip_id}", "correlation_id": "correlation"},
    ] * 3
    assert pauses == [0.05, 0.1]


def test_nfr_com_05_backfill_rejected_request_is_not_retried():
    with stub_core(400, error_body("VALIDATION_ERROR")) as (base_url, requests):
        with pytest.raises(DependencyUnavailable):
            CoreBackfillClient(base_url, sleep=lambda _: None).get_trip("bad", "correlation")

    assert len(requests) == 1


def test_nfr_com_03_trip_snapshot_maps_to_read_model_row():
    row = read_model_row(TRIP)

    assert row.trip_id == TRIP["trip_id"]
    assert row.payload == TRIP
    assert row.source_occurred_at == datetime(2026, 10, 1, 9, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "snapshot",
    [{k: v for k, v in TRIP.items() if k != "updated_at"}, {**TRIP, "trip_id": "x"},
     {**TRIP, "updated_at": "2026-10-01T09:00:00"}],
    ids=["missing-updated-at", "malformed-trip-id", "naive-updated-at"],
)
def test_nfr_com_03_malformed_trip_snapshot_rejected(snapshot):
    with pytest.raises(InvalidTripSnapshot):
        read_model_row(snapshot)
