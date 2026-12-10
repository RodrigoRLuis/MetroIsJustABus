from datetime import datetime, timedelta, timezone
from unittest.mock import Mock
from uuid import uuid4

import pytest

from testsupport import contracts
from ticketing.app import create_app

TICKETS = "/api/v1/tickets"
STAFF_TICKETS = "/api/v1/admin/tickets"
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


@pytest.mark.integration
def test_fr_tkt_10_staff_ticket_reads(app, database, headers, token, type_id):
    client = app.test_client()
    owner_id = str(uuid4())
    owner = {"Authorization": "Bearer " + token(role="passenger", sub=owner_id)}
    other = passenger_headers(token)
    app.config["PURCHASE_CLOCK"] = lambda: START
    first = purchase(client, owner, type_id, "first")
    revised = client.put(
        f"{TYPES}/{type_id}", headers=headers, json={**TERMS, "permitted_journeys": 1},
    )
    assert revised.status_code == 200
    second = purchase(client, other, type_id, "second")
    assert client.get(f"{TICKETS}/{second}", headers=owner).status_code == 404
    app.config["TICKET_CLOCK"] = lambda: START + timedelta(hours=1)
    with database.connect_app() as conn:
        conn.execute("UPDATE tickets SET remaining_journeys = 0 WHERE ticket_id = %s", (second,))

    page = client.get(STAFF_TICKETS, headers=headers, query_string={"limit": 1})
    assert page.status_code == 200
    assert not contracts.errors(SCHEMAS + "StaffTicketPage", page.json)
    cursor = page.json["next_cursor"]
    assert cursor
    following = client.get(
        STAFF_TICKETS, headers=headers, query_string={"limit": 1, "cursor": cursor},
    )
    assert following.status_code == 200
    assert following.json["next_cursor"] is None
    rows = page.json["items"] + following.json["items"]
    assert [row["ticket_id"] for row in rows] == sorted((first, second), reverse=True)
    assert {row["ticket_id"]: row["state"] for row in rows} == {
        first: "expired", second: "exhausted",
    }
    for changed in ({"limit": 2}, {"state": "exhausted"}, {"account_id": owner_id}):
        rejected = client.get(
            STAFF_TICKETS, headers=headers,
            query_string={"limit": 1, "cursor": cursor, **changed},
        )
        assert (rejected.status_code, rejected.json["error"]["code"]) == (400, "INVALID_INPUT")

    lookup = client.get(f"{STAFF_TICKETS}/{first}", headers=headers)
    assert lookup.status_code == 200
    assert not contracts.errors(SCHEMAS + "StaffTicket", lookup.json)
    assert lookup.json["purchased_at"] == "2026-03-29T00:30:00Z"
    assert lookup.json["account_id"] == owner_id
    assert lookup.json["revision"] == 1
    assert lookup.json["state"] == client.get(f"{TICKETS}/{first}", headers=owner).json["state"]
    filtered = client.get(STAFF_TICKETS, headers=headers, query_string={
        "account_id": owner_id, "ticket_type_id": type_id, "state": "expired",
    })
    assert filtered.json == {"items": [lookup.json], "next_cursor": None}
    exhausted = client.get(STAFF_TICKETS, headers=headers, query_string={"state": "exhausted"})
    assert [row["ticket_id"] for row in exhausted.json["items"]] == [second]
    assert exhausted.json["items"][0]["revision"] == 2
    empty = client.get(STAFF_TICKETS, headers=headers, query_string={"ticket_type_id": uuid4()})
    assert empty.json == {"items": [], "next_cursor": None}
    missing = client.get(f"{STAFF_TICKETS}/{uuid4()}", headers=headers)
    assert (missing.status_code, missing.json["error"]["code"]) == (404, "NOT_FOUND")


@pytest.mark.integration
@pytest.mark.parametrize(("start", "end"), [
    ("2026-10-25T01:30:00+01:00", "2026-10-25T01:30:00+00:00"),
    ("2026-12-08T23:45:00+00:00", "2026-12-09T00:15:00+00:00"),
])
def test_nfr_dat_03_staff_ticket_purchase_bounds(app, headers, token, type_id, start, end):
    client = app.test_client()
    owner = passenger_headers(token)
    app.config["PURCHASE_CLOCK"] = lambda: datetime.fromisoformat(start)
    first = purchase(client, owner, type_id, "first")
    app.config["PURCHASE_CLOCK"] = lambda: datetime.fromisoformat(end)
    purchase(client, owner, type_id, "second")
    response = client.get(
        STAFF_TICKETS, headers=headers, query_string={"from": start, "until": end},
    )
    assert response.status_code == 200
    assert [row["ticket_id"] for row in response.json["items"]] == [first]


def test_fr_acc_04_nfr_sec_01_staff_ticket_access(keys, token):
    app = create_app()
    app.config.update(JWT_PUBLIC_KEY=keys[1], TICKETING_DATABASE_URL=None)
    client = app.test_client()
    for auth, status, code in (
        ({}, 401, "AUTHENTICATION_REQUIRED"),
        ({"Authorization": "Bearer invalid"}, 401, "AUTHENTICATION_REQUIRED"),
        (passenger_headers(token), 403, "FORBIDDEN"),
    ):
        for path in (STAFF_TICKETS + "?limit=0", STAFF_TICKETS + "/invalid"):
            response = client.get(path, headers=auth)
            assert (response.status_code, response.json["error"]["code"]) == (status, code)


@pytest.mark.parametrize("suffix", [
    "?account_id=invalid", "?ticket_type_id=invalid", "?state=unknown", "?limit=101",
    "?cursor=invalid", "?state=issued&state=expired", "?unknown=value", "/invalid",
    "?from=2026-01-01", "?from=2026-01-02T00:00:00Z&until=2026-01-01T00:00:00Z",
    "?from=2026-01-01T00:00:00Z&until=2026-01-01T00:00:00Z",
])
def test_fr_tkt_10_staff_ticket_invalid_queries(keys, headers, suffix):
    app = create_app()
    app.config.update(JWT_PUBLIC_KEY=keys[1], TICKETING_DATABASE_URL=None)
    response = app.test_client().get(STAFF_TICKETS + suffix, headers=headers)
    assert (response.status_code, response.json["error"]["code"]) == (400, "INVALID_INPUT")


@pytest.mark.integration
def test_nfr_com_05_staff_ticket_storage_unavailable(app, database, headers):
    client = app.test_client()
    paths = (STAFF_TICKETS, f"{STAFF_TICKETS}/{uuid4()}")
    with database.connect_app() as conn:
        conn.execute("LOCK TABLE tickets IN ACCESS EXCLUSIVE MODE")
        for path in paths:
            response = client.get(path, headers=headers)
            assert (response.status_code, response.json["error"]["code"]) == (
                503, "DEPENDENCY_UNAVAILABLE",
            )
    assert client.get(STAFF_TICKETS, headers=headers).status_code == 200
