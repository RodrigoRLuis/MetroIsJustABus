from datetime import datetime, timedelta, timezone
from unittest.mock import Mock
from uuid import uuid4

import pytest

from testsupport import contracts

TICKETS = "/api/v1/tickets"
TYPES = "/api/v1/admin/ticket-types"
SCHEMAS = contracts.uri(contracts.CONTRACTS / "openapi/ticketing-v1.yaml") + "#/components/schemas/"
START = datetime(2026, 3, 29, 0, 30, tzinfo=timezone.utc)
TERMS = {
    "name": "Single",
    "conditions": "All lines",
    "price": {"amount": 150, "currency": "EUR"},
    "permitted_journeys": 2,
    "validity_minutes": 60,
    "active": True,
}


@pytest.fixture
def type_id(app, headers):
    response = app.test_client().post(TYPES, headers=headers, json=TERMS)
    assert response.status_code == 201
    return response.json["ticket_type_id"]


def passenger_headers(token):
    return {"Authorization": "Bearer " + token(role="passenger", sub=str(uuid4()))}


def purchase(client, auth, type_id, key):
    response = client.post(
        "/api/v1/purchases",
        headers={**auth, "Idempotency-Key": key},
        json={"ticket_type_id": type_id},
    )
    assert response.status_code == 201
    return response.json["ticket_id"]


@pytest.mark.integration
def test_fr_tkt_06_ticket_retrieval(app, database, headers, token, type_id):
    client = app.test_client()
    owner, other = passenger_headers(token), passenger_headers(token)
    app.config["PURCHASE_CLOCK"] = lambda: START
    app.config["TICKET_CLOCK"] = lambda: START
    first = purchase(client, owner, type_id, "first")

    updated = client.put(
        f"{TYPES}/{type_id}", headers=headers, json={**TERMS, "permitted_journeys": 5}
    )
    assert updated.status_code == 200
    app.config["PURCHASE_CLOCK"] = lambda: START + timedelta(minutes=10)
    second = purchase(client, owner, type_id, "second")

    own = client.get(TICKETS, headers=owner)
    assert own.status_code == 200
    assert not contracts.errors(SCHEMAS + "Tickets", own.json)
    assert [(row["ticket_id"], row["revision"]) for row in own.json] == [(second, 2), (first, 1)]
    empty = client.get(TICKETS, headers=other)
    assert (empty.status_code, empty.json) == (200, [])

    path = f"{TICKETS}/{first}"
    detail = client.get(path, headers=owner)
    assert detail.status_code == 200
    assert not contracts.errors(SCHEMAS + "Ticket", detail.json)
    assert detail.json == {
        "ticket_id": first,
        "ticket_type_id": type_id,
        "revision": 1,
        "state": "issued",
        "remaining_journeys": 2,
        "valid_from": "2026-03-29T00:30:00Z",
        "valid_until": "2026-03-29T01:30:00Z",
    }

    with database.connect_app() as conn:
        conn.execute("UPDATE tickets SET remaining_journeys = 0 WHERE ticket_id = %s", (second,))
    clock = Mock(return_value=START + timedelta(hours=2))
    app.config["TICKET_CLOCK"] = clock
    history = client.get(TICKETS, headers=owner)
    clock.assert_called_once_with()
    assert history.status_code == 200
    assert [(row["state"], row["remaining_journeys"]) for row in history.json] == [
        ("exhausted", 0), ("expired", 2),
    ]
    with database.connect_app() as conn:
        persisted = conn.execute("SELECT state FROM tickets").fetchall()
    assert persisted == [("issued",), ("issued",)]


@pytest.mark.integration
def test_nfr_sec_01_ticket_access(app, headers, token, type_id):
    client = app.test_client()
    owner, other = passenger_headers(token), passenger_headers(token)
    ticket_id = purchase(client, owner, type_id, "private")
    ticket_path = f"{TICKETS}/{ticket_id}"
    for path in (TICKETS, ticket_path):
        for credentials, status, code in (
            ({}, 401, "AUTHENTICATION_REQUIRED"),
            ({"Authorization": "Bearer invalid"}, 401, "AUTHENTICATION_REQUIRED"),
            (headers, 403, "FORBIDDEN"),
        ):
            response = client.get(path, headers=credentials)
            assert (response.status_code, response.json["error"]["code"]) == (status, code)

    correlation = str(uuid4())
    auth = {**other, "X-Correlation-Id": correlation}
    foreign = client.get(ticket_path, headers=auth)
    unknown = client.get(f"{TICKETS}/{uuid4()}", headers=auth)
    malformed = client.get(f"{TICKETS}/invalid", headers=auth)
    assert foreign.status_code == unknown.status_code == malformed.status_code == 404
    assert foreign.json == unknown.json == malformed.json
    assert unknown.json["error"]["code"] == "NOT_FOUND"


@pytest.mark.integration
def test_nfr_com_05_ticket_storage_unavailable(app, database, token, type_id):
    client = app.test_client()
    owner = passenger_headers(token)
    ticket_id = purchase(client, owner, type_id, "retry")
    paths = (TICKETS, f"{TICKETS}/{ticket_id}")
    url = app.config["TICKETING_DATABASE_URL"]
    app.config["TICKETING_DATABASE_URL"] = None
    for path in paths:
        response = client.get(path, headers=owner)
        assert (response.status_code, response.json["error"]["code"]) == (
            503, "DEPENDENCY_UNAVAILABLE",
        )
    app.config["TICKETING_DATABASE_URL"] = url
    # Hold a real PostgreSQL lock to exercise the configured statement deadline.
    with database.connect_app() as conn:
        conn.execute("LOCK TABLE tickets IN ACCESS EXCLUSIVE MODE")
        for path in paths:
            response = client.get(path, headers=owner)
            assert (response.status_code, response.json["error"]["code"]) == (
                503, "DEPENDENCY_UNAVAILABLE",
            )
    for path in paths:
        assert client.get(path, headers=owner).status_code == 200
