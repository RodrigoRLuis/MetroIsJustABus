from datetime import datetime
from unittest.mock import Mock
from uuid import uuid4

import pytest

from testsupport import contracts
from ticketing.app import create_app
from ticketing.catalogue import InvalidInput
from ticketing.tests.test_ticketing_schema import INSTANT
from ticketing.tests.test_validations import ENDPOINT, provision
from ticketing.validation_api import decode_history_cursor, encode_history_cursor
from ticketing.validation_service import validation_history

HISTORY = "/api/v1/admin/validations"
HISTORY_SCHEMA = (
    contracts.uri(contracts.CONTRACTS / "openapi/ticketing-v1.yaml")
    + "#/components/schemas/History"
)


def test_fr_acc_04_staff_validation_history_requires_auth_in_standard_app():
    assert create_app().test_client().get(HISTORY).status_code == 401


def test_fr_val_09_validation_history_uses_one_extra_row():
    first = {"validated_at": datetime.fromisoformat(INSTANT), "validation_id": uuid4()}
    extra = {**first, "validation_id": uuid4()}
    repository = Mock()
    repository.history.side_effect = [([first, extra], 4, 3), ([first], 4, 3)]

    assert validation_history(repository, limit=1, after=None) == (
        [first], 4, 3, (first["validated_at"], first["validation_id"]),
    )
    repository.history.assert_called_once_with(limit=2, after=None)
    assert validation_history(repository, limit=1, after=None) == ([first], 4, 3, None)


def test_fr_val_09_validation_history_cursor_rejects_another_query():
    position = datetime.fromisoformat("2026-12-05T13:00:00.000123Z"), uuid4()
    cursor = encode_history_cursor(position, "query")
    assert decode_history_cursor(cursor, "query") == position
    with pytest.raises(InvalidInput):
        decode_history_cursor(cursor, "other")
    with pytest.raises(InvalidInput):
        decode_history_cursor("not a cursor", "query")


@pytest.fixture
def history_client(app, token):
    app.config["VALIDATION_CLOCK"] = lambda: datetime.fromisoformat(INSTANT)
    return app.test_client(), {"Authorization": "Bearer " + token(role="staff")}


@pytest.mark.integration
def test_fr_val_09_staff_validation_history_filters_and_totals(database, token, history_client):
    client, staff_headers = history_client
    intent, passenger_headers, trip = provision(database, token)
    other_intent, other_headers, _ = provision(database, token)

    accepted = client.post(ENDPOINT, json=intent, headers=passenger_headers).json
    rejected = client.post(
        ENDPOINT, json=intent, headers={**passenger_headers, "Idempotency-Key": "second"},
    ).json
    other = client.post(ENDPOINT, json=other_intent, headers=other_headers).json
    assert (accepted["decision"], rejected["decision"], other["decision"]) == (
        "accepted", "rejected", "accepted",
    )
    with database.connect_app() as conn:
        (type_id,) = conn.execute(
            "SELECT r.ticket_type_id FROM tickets t JOIN purchases p USING (purchase_id)"
            " JOIN ticket_type_revisions r USING (revision_id) WHERE t.ticket_id=%s",
            (intent["ticket_id"],),
        ).fetchone()
        conn.execute("UPDATE ticket_types SET active=false WHERE ticket_type_id=%s", (type_id,))

    filters = {
        "ticket_id": intent["ticket_id"], "ticket_type_id": str(type_id),
        "line_id": trip["line_id"], "trip_id": intent["trip_id"], "stop_id": intent["stop_id"],
        "from": "2026-12-05T13:00:00Z", "until": "2026-12-05T13:00:01Z",
    }
    result = client.get(HISTORY, query_string=filters, headers=staff_headers)
    assert result.status_code == 200
    assert not contracts.errors(HISTORY_SCHEMA, result.json)
    assert result.json == {
        "validations": sorted(
            [accepted, rejected], key=lambda decision: decision["validation_id"], reverse=True
        ),
        "accepted_count": 1,
        "rejected_count": 1,
        "next_cursor": None,
    }
    empty = {"validations": [], "accepted_count": 0, "rejected_count": 0, "next_cursor": None}
    for field in ("ticket_id", "ticket_type_id", "line_id", "trip_id", "stop_id"):
        assert client.get(
            HISTORY, query_string={**filters, field: str(uuid4())}, headers=staff_headers
        ).json == empty
    everything = client.get(HISTORY, headers=staff_headers).json
    assert everything["accepted_count"] == 2
    assert everything["rejected_count"] == 1
    assert other in everything["validations"]


@pytest.mark.integration
def test_fr_val_09_staff_validation_history_pages(app, database, token, history_client):
    client, staff_headers = history_client
    intent, passenger_headers, _ = provision(database, token)
    other, other_headers, _ = provision(database, token)
    records = [
        client.post(
            ENDPOINT, json=intent, headers={**passenger_headers, "Idempotency-Key": str(index)},
        ).json
        for index in range(2)
    ]
    app.config["VALIDATION_CLOCK"] = lambda: datetime.fromisoformat("2026-12-05T13:00:00.000123Z")
    records.append(client.post(
        ENDPOINT, json=intent, headers={**passenger_headers, "Idempotency-Key": "later"},
    ).json)
    assert client.post(ENDPOINT, json=other, headers=other_headers).status_code == 200
    expected_order = sorted(
        records,
        key=lambda row: (datetime.fromisoformat(row["validated_at"]), row["validation_id"]),
        reverse=True,
    )
    filters = {"trip_id": intent["trip_id"], "from": "2026-12-05T13:00:00Z", "limit": 1}
    page = client.get(HISTORY, query_string=filters, headers=staff_headers).json
    for expected in expected_order[:-1]:
        assert page["validations"] == [expected]
        assert (page["accepted_count"], page["rejected_count"]) == (1, 2)
        assert page["next_cursor"]
        page = client.get(
            HISTORY,
            query_string={**filters, "from": "2026-12-05T14:00:00+01:00",
                          "cursor": page["next_cursor"]},
            headers=staff_headers,
        ).json
    assert page == {
        "validations": expected_order[-1:],
        "accepted_count": 1,
        "rejected_count": 2,
        "next_cursor": None,
    }

    cursor = client.get(HISTORY, query_string=filters, headers=staff_headers).json["next_cursor"]
    for invalid in (
        {**filters, "cursor": ""},
        {**filters, "cursor": "malformed"},
        {**filters, "cursor": cursor, "limit": 2},
        {**filters, "cursor": cursor, "trip_id": other["trip_id"]},
        {**filters, "limit": 0},
        {**filters, "limit": 101},
        {**filters, "limit": [1, 2]},
    ):
        response = client.get(HISTORY, query_string=invalid, headers=staff_headers)
        assert (response.status_code, response.json["error"]["code"]) == (400, "INVALID_INPUT")


@pytest.mark.integration
def test_nfr_dat_03_validation_history_utc_bounds(app, database, token, history_client):
    client, staff_headers = history_client
    intent, passenger_headers, _ = provision(database, token)
    app.config["VALIDATION_CLOCK"] = lambda: datetime.fromisoformat("2026-10-25T00:30:00Z")
    first = client.post(ENDPOINT, json=intent, headers=passenger_headers).json
    app.config["VALIDATION_CLOCK"] = lambda: datetime.fromisoformat("2026-10-25T01:30:00Z")
    client.post(
        ENDPOINT, json=intent, headers={**passenger_headers, "Idempotency-Key": "at-until"},
    )
    range_filters = {"from": "2026-10-25T01:30:00+01:00", "until": "2026-10-25T01:30:00+00:00"}
    response = client.get(HISTORY, query_string=range_filters, headers=staff_headers)
    assert response.json["validations"] == [first]
    midnight = {"from": "2026-12-05T23:59:00Z", "until": "2026-12-06T00:01:00Z"}
    midnight_result = client.get(HISTORY, query_string=midnight, headers=staff_headers)
    assert midnight_result.json["validations"] == []

    for bad_query in (
        {**range_filters, "from": range_filters["until"]},
        {**range_filters, "from": "2026-10-25T01:30:00"},
        {"ticket_id": "invalid"},
        {"ticket_id": [str(uuid4()), str(uuid4())]},
        {"account_id": str(uuid4())},
    ):
        response = client.get(HISTORY, query_string=bad_query, headers=staff_headers)
        assert (response.status_code, response.json["error"]["code"]) == (400, "INVALID_INPUT")


@pytest.mark.integration
def test_fr_acc_04_validation_history_is_staff_only(token, history_client):
    client, staff_headers = history_client
    assert client.get(HISTORY).status_code == 401
    assert client.get(HISTORY, headers={"Authorization": "Bearer invalid"}).status_code == 401
    passenger = {"Authorization": "Bearer " + token(role="passenger")}
    denied = client.get(HISTORY, headers=passenger, query_string={"trip_id": "invalid"})
    assert denied.status_code == 403
    assert client.get(HISTORY, headers=staff_headers).status_code == 200


@pytest.mark.integration
def test_nfr_com_05_validation_history_storage_failure(app, database, history_client):
    client, staff_headers = history_client
    with database.connect_owner() as conn:
        conn.execute("LOCK TABLE validations IN ACCESS EXCLUSIVE MODE")
        unavailable = client.get(HISTORY, headers=staff_headers)
    assert (unavailable.status_code, unavailable.json["error"]["code"]) == (
        503, "DEPENDENCY_UNAVAILABLE",
    )
    app.config["TICKETING_DATABASE_URL"] = None
    assert client.get(HISTORY, headers=staff_headers).status_code == 503
