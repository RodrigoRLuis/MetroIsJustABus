"""Notification history endpoints without a database: authentication before anything else, input
validation and dependency failure (FR-NOT-06, NFR-SEC-01, NFR-SEC-08, NFR-COM-05; TD-007, TD-009 of
add-notification-history; TD-003, TD-005 of add-notification-read-state).

The database is unreachable (testsupport.notification_api), so any answer other than 503 was decided
before the database was touched. The route list is checked against the contract by
test_nfr_com_03_implemented_routes_match_contract in test_subscription_api.py, for the whole app."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from notification.api_support import RequestInvalid, parse_utc_instant
from notification.app import create_app
from notification.notifications.service import Position, encode_cursor
from testsupport.notification_api import UNREACHABLE, assert_error, send
from testsupport.tokens import NOW, NOW_AT, signer

LIST = "/api/v1/notifications"
ONE = "/api/v1/notifications/{notification_id}"
MARK_ONE = "/api/v1/notifications/{notification_id}/read"
MARK_UP_TO = "/api/v1/notifications/read"
UNREAD_COUNT = "/api/v1/notifications/unread-count"
SOME_ID = "23ff8093-e467-4e7d-96be-0693c1ceac14"
VALID_CURSOR = encode_cursor(
    Position(datetime(2026, 12, 7, 7, 20, 41, tzinfo=timezone.utc), uuid.UUID(SOME_ID))
)
UP_TO = {"up_to": "2026-12-07T07:20:41.512304Z"}

# (method, contract path, URL, body)
OPERATIONS = [
    ("get", LIST, LIST, None),
    ("get", ONE, f"{LIST}/{SOME_ID}", None),
    ("post", MARK_ONE, f"{LIST}/{SOME_ID}/read", None),
    ("post", MARK_UP_TO, MARK_UP_TO, UP_TO),
    ("get", UNREAD_COUNT, UNREAD_COUNT, None),
]


@pytest.fixture
def client():
    return create_app(
        database_url=UNREACHABLE, public_key=signer().public_pem, clock=lambda: NOW_AT
    ).test_client()


def passenger() -> dict[str, str]:
    return signer().headers(uuid.uuid4())


@pytest.mark.parametrize("method,path,url,body", OPERATIONS, ids=lambda value: str(value))
def test_nfr_sec_01_every_notification_route_requires_passenger_token(
    client, method, path, url, body
):
    no_token = send(client, method, url, body)
    assert_error(no_token, 401, "AUTHENTICATION_REQUIRED", method, path)
    assert no_token.headers["WWW-Authenticate"] == "Bearer"

    expired = {"Authorization": f"Bearer {signer().token(uuid.uuid4(), exp=NOW)}"}
    assert_error(send(client, method, url, body, headers=expired), 401, "AUTHENTICATION_REQUIRED",
                 method, path)

    wrong_audience = {"Authorization": f"Bearer {signer().token(uuid.uuid4(), aud='ticketing')}"}
    assert_error(send(client, method, url, body, headers=wrong_audience), 401,
                 "AUTHENTICATION_REQUIRED", method, path)

    # The database is unreachable, so 403 rather than 503 shows that staff never reached it.
    staff = signer().headers(uuid.uuid4(), role="staff")
    assert_error(send(client, method, url, body, headers=staff), 403, "FORBIDDEN", method, path)


def test_nfr_sec_01_token_is_checked_before_parameters(client):
    # Malformed parameters without a token are still a 401: nothing is validated for a stranger.
    response = send(client, "get", f"{LIST}?limit=0&cursor=junk")
    assert_error(response, 401, "AUTHENTICATION_REQUIRED", "get", LIST)
    response = send(client, "get", f"{LIST}/not-a-uuid")
    assert_error(response, 401, "AUTHENTICATION_REQUIRED", "get", ONE)


def test_nfr_sec_01_token_is_checked_before_up_to(client):
    for body in ({"up_to": "2026-10-25T01:30:00"}, {}, None):
        response = send(client, "post", MARK_UP_TO, body)
        assert_error(response, 401, "AUTHENTICATION_REQUIRED", "post", MARK_UP_TO)
    response = send(client, "post", f"{LIST}/not-a-uuid/read")
    assert_error(response, 401, "AUTHENTICATION_REQUIRED", "post", MARK_ONE)


@pytest.mark.parametrize(
    "query",
    [
        "limit=0",
        "limit=101",
        "limit=-1",
        "limit=+5",
        "limit=020",
        "limit=1.5",
        "limit=ten",
        "limit=",
        "cursor=",
        "cursor=not-a-cursor",
        "cursor=" + VALID_CURSOR + "x",
        "limit=20&cursor=eyJ2IjoyfQ",
    ],
)
def test_fr_not_06_malformed_limit_cursor_or_id_returns_400(client, query):
    response = send(client, "get", f"{LIST}?{query}", headers=passenger())
    assert_error(response, 400, "VALIDATION_ERROR", "get", LIST)


@pytest.mark.parametrize(
    "notification_id", ["not-a-uuid", SOME_ID.upper(), SOME_ID[:-1], f"{SOME_ID}0"]
)
def test_fr_not_06_malformed_notification_id_returns_400(client, notification_id):
    response = send(client, "get", f"{LIST}/{notification_id}", headers=passenger())
    assert_error(response, 400, "VALIDATION_ERROR", "get", ONE)
    response = send(client, "post", f"{LIST}/{notification_id}/read", headers=passenger())
    assert_error(response, 400, "VALIDATION_ERROR", "post", MARK_ONE)


@pytest.mark.parametrize(
    "body",
    [
        {"up_to": "2026-10-25T01:30:00"},
        {"up_to": "2026-10-25T01:30:00+01:00"},
        {"up_to": "2026-10-25T01:30:00+00:00"},
        {"up_to": "2026-10-25T01:30:00.1234567Z"},
        {"up_to": None},
        {},
        {**UP_TO, "ids": [SOME_ID]},
        [UP_TO],
        "2026-10-25T00:30:00Z",
        None,
    ],
    ids=str,
)
def test_fr_not_06_malformed_up_to_returns_400(client, body):
    response = send(client, "post", MARK_UP_TO, body, headers=passenger())
    assert_error(response, 400, "VALIDATION_ERROR", "post", MARK_UP_TO)


def test_fr_not_06_up_to_body_that_is_not_json_returns_400(client):
    response = send(
        client, "post", MARK_UP_TO, headers=passenger(), data="up_to=2026-10-25T00:30:00Z",
        content_type="application/x-www-form-urlencoded",
    )
    assert_error(response, 400, "VALIDATION_ERROR", "post", MARK_UP_TO)


def test_fr_not_06_unread_count_route_is_not_a_notification_id(client):
    # Static segments rank above <notification_id>: 503 from the unreachable database, not the 400 a
    # notification id that is not a UUID would get (TD-003).
    response = send(client, "get", UNREAD_COUNT, headers=passenger())
    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE", "get", UNREAD_COUNT)
    response = send(client, "post", MARK_UP_TO, UP_TO, headers=passenger())
    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE", "post", MARK_UP_TO)


@pytest.mark.parametrize(
    "query", ["", "limit=1", "limit=100", "limit=20", f"cursor={VALID_CURSOR}", "unknown=1"]
)
def test_fr_not_06_valid_parameters_reach_the_database(client, query):
    # 503 from the unreachable database shows that validation let the request through.
    response = send(client, "get", f"{LIST}?{query}", headers=passenger())
    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE", "get", LIST)


@pytest.mark.parametrize("method,path,url,body", OPERATIONS, ids=lambda value: str(value))
def test_nfr_com_05_notification_history_database_unavailable_returns_503(
    client, method, path, url, body
):
    response = send(client, method, url, body, headers=passenger())
    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE", method, path)
    assert response.json["error"]["message"] == "The notification database is unavailable."


@pytest.mark.parametrize(
    "value, instant",
    [
        ("2026-10-25T00:30:00Z", datetime(2026, 10, 25, 0, 30, tzinfo=timezone.utc)),
        ("2026-10-25T01:30:00Z", datetime(2026, 10, 25, 1, 30, tzinfo=timezone.utc)),
        ("2026-12-07T07:20:41.5Z", datetime(2026, 12, 7, 7, 20, 41, 500000, tzinfo=timezone.utc)),
        # The delivered_at that web echoes back keeps its microseconds, so "at or before" is exact.
        (
            "2026-12-07T07:20:41.512304Z",
            datetime(2026, 12, 7, 7, 20, 41, 512304, tzinfo=timezone.utc),
        ),
        ("2026-10-24T23:59:59Z", datetime(2026, 10, 24, 23, 59, 59, tzinfo=timezone.utc)),
    ],
)
def test_nfr_dat_03_utc_instant_parsed_to_the_microsecond(value, instant):
    parsed = parse_utc_instant("up_to", value)
    assert parsed == instant
    assert parsed.utcoffset() == timedelta(0)


@pytest.mark.parametrize(
    "value",
    [
        "2026-10-25T01:30:00",  # a local time: twice on the night the clocks go back
        "2026-10-25T01:30:00+01:00",
        "2026-10-25T01:30:00+00:00",
        "2026-10-25T01:30:00.1234567Z",
        "2026-10-25T01:30:00z",
        "2026-10-25 01:30:00Z",
        "2026-10-25T24:00:00Z",
        "2026-10-25T23:59:60Z",
        "2026-02-30T00:00:00Z",
        "2026-10-25",
        "",
        1793925000,
        None,
        ["2026-10-25T00:30:00Z"],
    ],
)
def test_nfr_sec_08_up_to_that_is_not_a_utc_instant_is_invalid(value):
    with pytest.raises(RequestInvalid, match="up_to must be a UTC instant"):
        parse_utc_instant("up_to", value)
