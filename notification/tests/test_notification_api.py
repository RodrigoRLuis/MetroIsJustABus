"""Notification history endpoints without a database: authentication before anything else, input
validation and dependency failure (FR-NOT-06, NFR-SEC-01, NFR-SEC-08, NFR-COM-05; TD-007, TD-009 of
add-notification-history).

The database is unreachable (testsupport.notification_api), so any answer other than 503 was decided
before the database was touched. The route list is checked against the contract by
test_nfr_com_03_implemented_routes_match_contract in test_subscription_api.py, for the whole app."""

import uuid
from datetime import datetime, timezone

import pytest

from notification.app import create_app
from notification.notifications.service import Position, encode_cursor
from testsupport.notification_api import UNREACHABLE, assert_error, send
from testsupport.tokens import NOW, NOW_AT, signer

LIST = "/api/v1/notifications"
ONE = "/api/v1/notifications/{notification_id}"
SOME_ID = "23ff8093-e467-4e7d-96be-0693c1ceac14"
VALID_CURSOR = encode_cursor(
    Position(datetime(2026, 12, 7, 7, 20, 41, tzinfo=timezone.utc), uuid.UUID(SOME_ID))
)

# (contract path, URL)
OPERATIONS = [(LIST, LIST), (ONE, f"{LIST}/{SOME_ID}")]


@pytest.fixture
def client():
    return create_app(
        database_url=UNREACHABLE, public_key=signer().public_pem, clock=lambda: NOW_AT
    ).test_client()


def passenger() -> dict[str, str]:
    return signer().headers(uuid.uuid4())


@pytest.mark.parametrize("path,url", OPERATIONS, ids=lambda value: str(value))
def test_nfr_sec_01_every_notification_route_requires_passenger_token(client, path, url):
    no_token = send(client, "get", url)
    assert_error(no_token, 401, "AUTHENTICATION_REQUIRED", "get", path)
    assert no_token.headers["WWW-Authenticate"] == "Bearer"

    expired = {"Authorization": f"Bearer {signer().token(uuid.uuid4(), exp=NOW)}"}
    assert_error(send(client, "get", url, headers=expired), 401, "AUTHENTICATION_REQUIRED",
                 "get", path)

    wrong_audience = {"Authorization": f"Bearer {signer().token(uuid.uuid4(), aud='ticketing')}"}
    assert_error(send(client, "get", url, headers=wrong_audience), 401,
                 "AUTHENTICATION_REQUIRED", "get", path)

    staff = signer().headers(uuid.uuid4(), role="staff")
    assert_error(send(client, "get", url, headers=staff), 403, "FORBIDDEN", "get", path)


def test_nfr_sec_01_token_is_checked_before_parameters(client):
    # Malformed parameters without a token are still a 401: nothing is validated for a stranger.
    response = send(client, "get", f"{LIST}?limit=0&cursor=junk")
    assert_error(response, 401, "AUTHENTICATION_REQUIRED", "get", LIST)
    response = send(client, "get", f"{LIST}/not-a-uuid")
    assert_error(response, 401, "AUTHENTICATION_REQUIRED", "get", ONE)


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


@pytest.mark.parametrize(
    "query", ["", "limit=1", "limit=100", "limit=20", f"cursor={VALID_CURSOR}", "unknown=1"]
)
def test_fr_not_06_valid_parameters_reach_the_database(client, query):
    # 503 from the unreachable database shows that validation let the request through.
    response = send(client, "get", f"{LIST}?{query}", headers=passenger())
    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE", "get", LIST)


@pytest.mark.parametrize("path,url", OPERATIONS, ids=lambda value: str(value))
def test_nfr_com_05_notification_history_database_unavailable_returns_503(client, path, url):
    response = send(client, "get", url, headers=passenger())
    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE", "get", path)
    assert response.json["error"]["message"] == "The notification database is unavailable."
