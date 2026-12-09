"""Disruption staff handlers without a database: authentication, body validation and the request
hash of TD-009 (FR-DIS-01, NFR-SEC-01, NFR-COM-06). Endpoint behaviour against a database is in
core/tests/integration/test_disruption_endpoints.py."""

import uuid
from datetime import datetime, timezone

import pytest

from core.app import create_app
from core.disruptions.api import registration, request_hash
from testsupport.clock import FixedClock
from testsupport.contracts import validate_response

UNREACHABLE = "postgresql://core_app:unused@127.0.0.1:1/core_db"
NOW = datetime(2026, 12, 1, 9, 30, tzinfo=timezone.utc)
REGISTER = "/api/v1/admin/disruptions"
PREVIEW = "/api/v1/admin/disruptions/preview"
LINE = str(uuid.uuid4())


@pytest.fixture
def app():
    return create_app(database_url=UNREACHABLE, clock=FixedClock(NOW))


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def token(app):
    def issue(role: str) -> dict:
        value = app.extensions["core.token_issuer"].issue(uuid.uuid4(), role, NOW)
        return {"Authorization": f"Bearer {value}"}

    return issue


def valid(**changes) -> dict:
    body = {
        "type": "cancellation",
        "description": "Line 3 does not run.",
        "starts_at": "2026-12-07T06:00:00Z",
        "ends_at": "2026-12-07T20:00:00Z",
        "line_ids": [LINE],
    }
    return {**body, **changes}


@pytest.mark.parametrize("path", [REGISTER, PREVIEW])
def test_nfr_sec_01_anonymous_cannot_register_or_preview(client, path):
    for headers in ({}, {"Authorization": "Bearer not-a-token"}):
        response = client.post(path, json=valid(), headers=headers)

        assert response.status_code == 401
        assert response.json["error"]["code"] == "AUTHENTICATION_REQUIRED"
        assert validate_response(path, "post", 401, response.json) == []


@pytest.mark.parametrize("path", [REGISTER, PREVIEW])
def test_nfr_sec_01_passenger_cannot_register_or_preview(client, token, path):
    response = client.post(path, json=valid(), headers=token("passenger"))

    assert response.status_code == 403
    assert response.json["error"]["code"] == "FORBIDDEN"
    assert validate_response(path, "post", 403, response.json) == []


MALFORMED = [
    "not an object",
    {"description": "x", "starts_at": "2026-12-07T06:00:00Z"},  # type missing
    valid(type="strike"),
    valid(description="   "),
    valid(description="x" * 2001),
    valid(starts_at="2026-12-07 06:00"),
    valid(starts_at=1765087200),
    valid(ends_at="tomorrow"),
    valid(ends_at="2026-12-07T06:00:00Z"),  # at starts_at
    valid(ends_at="2026-12-07T05:00:00Z"),  # before starts_at
    valid(line_ids=LINE),
    valid(line_ids=["not-a-uuid"]),
    valid(line_ids=[LINE, LINE]),
    valid(trip_ids=[7]),
    valid(stops=[{"alternative_stop_id": LINE}]),
    valid(stops=[{"stop_id": LINE, "note": "x"}]),
    valid(stops=[LINE]),
    valid(delay_minutes=0),
    valid(delay_minutes=True),
    valid(delay_from_sequence="1"),
    valid(status="planned"),  # read-only
]


@pytest.mark.parametrize("path", [REGISTER, PREVIEW])
@pytest.mark.parametrize("body", MALFORMED)
def test_fr_dis_01_malformed_body_400(client, token, path, body):
    response = client.post(path, json=body, headers=token("staff"))

    assert response.status_code == 400, body
    assert response.json["error"]["code"] == "VALIDATION_ERROR"
    assert validate_response(path, "post", 400, response.json) == []


@pytest.mark.parametrize("key", ["", "k" * 201])
def test_nfr_com_06_malformed_idempotency_key_400(client, token, key):
    headers = {**token("staff"), "Idempotency-Key": key}

    response = client.post(REGISTER, json=valid(), headers=headers)

    assert response.status_code == 400
    assert response.json["error"]["code"] == "VALIDATION_ERROR"


def test_nfr_com_05_valid_registration_without_database_503(client, token):
    for path in (REGISTER, PREVIEW):
        response = client.post(path, json=valid(), headers=token("staff"))

        assert response.status_code == 503, path
        assert response.json["error"]["code"] == "DEPENDENCY_UNAVAILABLE"


def parsed(app, body: dict):
    with app.test_request_context(json=body):
        return registration()


def test_nfr_com_06_request_hash_ignores_spelling(app):
    other_line, stop = str(uuid.uuid4()), str(uuid.uuid4())
    first = parsed(app, valid(line_ids=[LINE, other_line], stops=[{"stop_id": stop}]))
    second = parsed(app, valid(
        line_ids=[other_line, LINE],
        stops=[{"stop_id": stop, "alternative_stop_id": None}],
        starts_at="2026-12-07T07:00:00+01:00",
        description="  Line 3 does not run. ",
    ))

    assert request_hash(first) == request_hash(second)
    assert request_hash(first) != request_hash(parsed(app, valid(ends_at=None)))


# Staff list and read (TD-012, TD-015) ------------------------------------------------------------

LIST = "/api/v1/admin/disruptions"
READ_TEMPLATE = "/api/v1/admin/disruptions/{disruption_id}"
READ = f"/api/v1/admin/disruptions/{uuid.uuid4()}"
REVERSED = "?from=2026-12-08T00:00:00Z&until=2026-12-07T00:00:00Z"
STAFF_READS = [(LIST, LIST), (READ, READ_TEMPLATE)]


def test_nfr_sec_01_anonymous_cannot_list_disruptions(client):
    # Authentication comes before the query string is parsed: a bad filter still answers 401.
    for (path, template), query in zip(STAFF_READS * 2, ["", "", REVERSED, "?status=ended"]):
        for headers in ({}, {"Authorization": "Bearer not-a-token"}):
            response = client.get(path + query, headers=headers)

            assert response.status_code == 401, (path, query)
            assert response.json["error"]["code"] == "AUTHENTICATION_REQUIRED"
            assert validate_response(template, "get", 401, response.json) == []


def test_fr_acc_04_passenger_cannot_list_or_read_disruptions(client, token):
    for path, template in STAFF_READS + [(LIST + REVERSED, LIST)]:
        response = client.get(path, headers=token("passenger"))

        assert response.status_code == 403, path
        assert response.json["error"]["code"] == "FORBIDDEN"
        assert validate_response(template, "get", 403, response.json) == []


@pytest.mark.parametrize("query", [
    REVERSED,
    "?from=2026-12-07T00:00:00Z&until=2026-12-07T00:00:00Z",
    # The same instant in two offsets is still an empty period.
    "?from=2026-12-07T01:00:00%2B01:00&until=2026-12-07T00:00:00Z",
])
def test_fr_his_02_reversed_or_empty_period_400(client, token, query):
    response = client.get(LIST + query, headers=token("staff"))

    assert response.status_code == 400, query
    assert response.json["error"]["code"] == "VALIDATION_ERROR"
    assert validate_response(LIST, "get", 400, response.json) == []


@pytest.mark.parametrize("query", [
    "status=ended",
    "status=",
    "line_id=line-3",
    "stop_id=1234",
    "from=2026-12-07T00:00:00",
    "until=2026-12-07",
    "cursor=bm90LWEtY3Vyc29y",
    "cursor=%21%21%21",
    "limit=0",
    "limit=501",
    "limit=ten",
])
def test_fr_dis_02_malformed_staff_list_filter_400(client, token, query):
    response = client.get(f"{LIST}?{query}", headers=token("staff"))

    assert response.status_code == 400, query
    assert response.json["error"]["code"] == "VALIDATION_ERROR"
    assert validate_response(LIST, "get", 400, response.json) == []


def test_nfr_com_05_valid_staff_reads_without_database_503(client, token):
    query = "?status=resolved&from=2026-12-07T00:00:00Z&until=2026-12-08T00:00:00Z&limit=500"
    for path, template in [(LIST + query, LIST), (READ, READ_TEMPLATE)]:
        response = client.get(path, headers=token("staff"))

        assert response.status_code == 503, path
        assert response.json["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
        assert validate_response(template, "get", 503, response.json) == []
