"""Consultation handlers without a database (NFR-PRF-01, FR-INF-09; TD-001 and the interaction table
of add-passenger-consultation): an unreachable database answers 503 fast, and malformed input is
rejected before any database access."""

import uuid

import pytest

from core.app import create_app
from testsupport.contracts import validate_response

UNREACHABLE = "postgresql://core_app:unused@127.0.0.1:1/core_db"
CORRELATION = "correlation-503"
LINE, STOP = uuid.uuid4(), uuid.uuid4()
READS = {
    "/api/v1/lines": "/api/v1/lines",
    f"/api/v1/lines/{LINE}": "/api/v1/lines/{line_id}",
    "/api/v1/stops?name=cais": "/api/v1/stops",
    f"/api/v1/stops/{STOP}": "/api/v1/stops/{stop_id}",
    f"/api/v1/lines/{LINE}/timetable?date=2026-12-07": "/api/v1/lines/{line_id}/timetable",
    f"/api/v1/stops/{STOP}/departures": "/api/v1/stops/{stop_id}/departures",
    f"/api/v1/disruptions?stop_id={STOP}": "/api/v1/disruptions",
}


def client():
    return create_app(database_url=UNREACHABLE).test_client()


def test_nfr_prf_01_consultation_reads_unavailable_return_503():
    for url, template in READS.items():
        response = client().get(url, headers={"X-Correlation-Id": CORRELATION})

        assert response.status_code == 503, url
        assert response.json["error"]["code"] == "DEPENDENCY_UNAVAILABLE", url
        assert response.json["error"]["correlation_id"] == CORRELATION, url
        assert validate_response(template, "get", 503, response.json) == [], url


@pytest.mark.parametrize(
    "url",
    [
        "/api/v1/lines/abc",
        "/api/v1/stops/abc",
        "/api/v1/stops?name=",
        f"/api/v1/stops?name={'x' * 201}",
        f"/api/v1/lines/{LINE}/timetable",
        f"/api/v1/lines/{LINE}/timetable?date=2026-02-30",
        "/api/v1/lines/abc/timetable?date=2026-12-07",
        f"/api/v1/stops/{STOP}/departures?limit=0",
        f"/api/v1/stops/{STOP}/departures?limit=51",
        f"/api/v1/stops/{STOP}/departures?limit=ten",
        f"/api/v1/stops/{STOP}/departures?from=2026-12-07T09:00:00",
        "/api/v1/stops/abc/departures",
        "/api/v1/disruptions?line_id=abc",
        "/api/v1/disruptions?stop_id=abc",
    ],
)
def test_fr_inf_09_malformed_consultation_query_returns_400(url):
    # The database is unreachable: a 400 proves the input is validated before any database access.
    response = client().get(url)

    assert response.status_code == 400, response.json
    assert response.json["error"]["code"] == "VALIDATION_ERROR"
