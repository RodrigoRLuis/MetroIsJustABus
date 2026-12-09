"""Subscription and preference endpoints without a database: authentication before anything else,
input validation, dependency failure and the route list (FR-SUB-01, FR-SUB-02, FR-SUB-03,
NFR-SEC-01, NFR-SEC-08, NFR-COM-03, NFR-COM-05; TD-008, TD-009, TD-010 of
add-subscriptions-and-preferences).

The database URL points at a port where nothing listens. An answer other than 503 therefore proves
that the request was decided before any database access."""

import logging
import uuid

import pytest

from notification.app import create_app
from platform_common.runtime import ConfigurationError
from testsupport import contracts
from testsupport.notification_api import UNREACHABLE, assert_error, send
from testsupport.tokens import NOW, NOW_AT, signer

LIST = "/api/v1/subscriptions"
ONE = "/api/v1/subscriptions/{subscription_id}"
PREFERENCES = "/api/v1/notification-preferences"
WINDOWS = "/api/v1/notification-preferences/time-windows"
SOME_ID = "2b0d7f5e-9c1a-4c55-8f0e-6a3b1d2c4e5f"
ONE_WINDOW = {"days": ["mon"], "start": "07:00", "end": "09:30"}

# (method, contract path, URL, a valid body)
OPERATIONS = [
    ("get", LIST, LIST, None),
    ("post", LIST, LIST, {"target_type": "line", "target_id": SOME_ID}),
    ("patch", ONE, f"{LIST}/{SOME_ID}", {"active": False}),
    ("delete", ONE, f"{LIST}/{SOME_ID}", None),
    ("get", PREFERENCES, PREFERENCES, None),
    ("put", PREFERENCES, PREFERENCES, {"event_types": ["delay"]}),
    ("get", WINDOWS, WINDOWS, None),
    ("put", WINDOWS, WINDOWS, {"time_windows": [ONE_WINDOW]}),
]


@pytest.fixture
def client():
    return create_app(
        database_url=UNREACHABLE, public_key=signer().public_pem, clock=lambda: NOW_AT
    ).test_client()


def passenger() -> dict[str, str]:
    return signer().headers(uuid.uuid4())


@pytest.mark.parametrize("method,path,url,body", OPERATIONS, ids=lambda value: str(value))
def test_nfr_sec_01_every_subscription_route_requires_passenger_token(
    client, method, path, url, body
):
    no_token = send(client, method, url, body)
    assert_error(no_token, 401, "AUTHENTICATION_REQUIRED", method, path)
    assert no_token.headers["WWW-Authenticate"] == "Bearer"

    expired = {"Authorization": f"Bearer {signer().token(uuid.uuid4(), exp=NOW)}"}
    assert_error(send(client, method, url, body, expired), 401, "AUTHENTICATION_REQUIRED",
                 method, path)

    staff = signer().headers(uuid.uuid4(), role="staff")
    assert_error(send(client, method, url, body, staff), 403, "FORBIDDEN", method, path)

    # The token is checked before the body: a malformed body without a token is still a 401.
    if body is not None:
        assert_error(send(client, method, url, {"junk": 1}), 401, "AUTHENTICATION_REQUIRED",
                     method, path)


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"target_type": "line"},
        {"target_id": SOME_ID},
        {"target_type": "route", "target_id": SOME_ID},
        {"target_type": "LINE", "target_id": SOME_ID},
        {"target_type": None, "target_id": SOME_ID},
        {"target_type": ["line"], "target_id": SOME_ID},
        {"target_type": "line", "target_id": "not-a-uuid"},
        {"target_type": "line", "target_id": SOME_ID.upper()},
        {"target_type": "line", "target_id": SOME_ID.replace("-", "")},
        {"target_type": "line", "target_id": 42},
        {"target_type": "line", "target_id": SOME_ID, "account_id": SOME_ID},
        ["line", SOME_ID],
        "line",
        None,
    ],
    ids=repr,
)
def test_fr_sub_01_malformed_subscription_returns_400(client, body):
    response = send(client, "post", LIST, body, passenger())

    assert_error(response, 400, "VALIDATION_ERROR", "post", LIST)


def test_fr_sub_01_body_that_is_not_json_returns_400(client):
    bodies = (("{not json", "application/json"), ("target_type=line", "text/plain"))
    for data, content_type in bodies:
        response = client.post(
            LIST, data=data, content_type=content_type,
            headers={"X-Correlation-Id": "api-test", **passenger()},
        )
        assert_error(response, 400, "VALIDATION_ERROR", "post", LIST)


@pytest.mark.parametrize(
    "method,subscription_id,body",
    [
        ("patch", "not-a-uuid", {"active": False}),
        ("patch", SOME_ID.upper(), {"active": False}),
        ("delete", "123", None),
        ("delete", f"{{{SOME_ID}}}", None),
        ("patch", SOME_ID, {}),
        ("patch", SOME_ID, {"active": "false"}),
        ("patch", SOME_ID, {"active": 0}),
        ("patch", SOME_ID, {"active": None}),
        ("patch", SOME_ID, {"active": True, "target_id": SOME_ID}),
        ("patch", SOME_ID, [True]),
    ],
    ids=repr,
)
def test_fr_sub_02_malformed_update_returns_400(client, method, subscription_id, body):
    response = send(client, method, f"{LIST}/{subscription_id}", body, passenger())

    assert_error(response, 400, "VALIDATION_ERROR", method, ONE)


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"event_types": "delay"},
        {"event_types": None},
        {"event_types": ["alert"]},
        {"event_types": ["Delay"]},
        {"event_types": ["delay", "delay"]},
        {"event_types": [None]},
        {"event_types": [["delay"]]},
        {"event_types": ["delay"], "channels": ["in_app"]},
        [],
    ],
    ids=repr,
)
def test_fr_sub_03_malformed_preferences_returns_400(client, body):
    response = send(client, "put", PREFERENCES, body, passenger())

    assert_error(response, 400, "VALIDATION_ERROR", "put", PREFERENCES)


def time_window(**changes):
    return {"days": ["mon"], "start": "07:00", "end": "09:30", **changes}


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"time_windows": None},
        {"time_windows": time_window()},
        {"time_windows": [time_window()] * 11},
        {"time_windows": [time_window(days=["monday"])]},
        {"time_windows": [time_window(days=["mon", "mon"])]},
        {"time_windows": [time_window(days=[])]},
        {"time_windows": [time_window(start="7:00")]},
        {"time_windows": [time_window(end="24:00")]},
        {"time_windows": [time_window(start="07:00:00")]},
        {"time_windows": [{"days": ["mon"], "start": "07:00"}]},
        {"time_windows": [time_window(timezone="Europe/Lisbon")]},
        {"time_windows": [], "event_types": ["delay"]},
        [],
    ],
    ids=repr,
)
def test_fr_sub_04_malformed_time_windows_returns_400(client, body):
    response = send(client, "put", WINDOWS, body, passenger())

    assert_error(response, 400, "VALIDATION_ERROR", "put", WINDOWS)


@pytest.mark.parametrize("method,path,url,body", OPERATIONS, ids=lambda value: str(value))
def test_nfr_com_05_notification_database_unavailable_returns_503(
    client, method, path, url, body
):
    response = send(client, method, url, body, passenger())

    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE", method, path)
    assert "unused" not in response.get_data(as_text=True)  # no password or URL in the answer


def test_nfr_sec_01_token_not_logged_or_returned(client, caplog):
    rejected = signer().token(uuid.uuid4(), aud="someone-else")
    accepted = signer().token(uuid.uuid4())

    with caplog.at_level(logging.DEBUG):
        responses = [
            send(client, "get", LIST, headers={"Authorization": f"Bearer {token}"})
            for token in (rejected, accepted)
        ]

    assert [response.status_code for response in responses] == [401, 503]
    for token, response in zip((rejected, accepted), responses):
        assert token not in response.get_data(as_text=True)
        assert token not in caplog.text


# The placeholder of .env.example: notification must refuse it at startup, as core refuses its own.
PLACEHOLDER_KEY = "replace-with-rs256-public-key-pem"


@pytest.mark.parametrize("key", [None, PLACEHOLDER_KEY], ids=["missing", "placeholder"])
def test_nfr_sec_01_missing_or_placeholder_public_key_stops_startup(monkeypatch, key):
    monkeypatch.delenv("JWT_PUBLIC_KEY", raising=False)
    if key is not None:
        monkeypatch.setenv("JWT_PUBLIC_KEY", key)

    with pytest.raises(ConfigurationError, match="JWT_PUBLIC_KEY") as error:
        create_app(database_url=UNREACHABLE)

    assert PLACEHOLDER_KEY not in str(error.value)  # the variable is named, never its value


def test_nfr_com_03_implemented_routes_match_contract():
    app = create_app(database_url=UNREACHABLE, public_key=signer().public_pem)
    implemented = {
        (rule.rule.replace("<", "{").replace(">", "}"), method.lower())
        for rule in app.url_map.iter_rules()
        if rule.endpoint != "static"
        for method in rule.methods - {"HEAD", "OPTIONS"}
    }
    document = contracts.load(contracts.NOTIFICATION_OPENAPI)
    operations = list(contracts.operations(document))
    # An operation documented before its code says so with x-implemented: false, as in core's and
    # ticketing's contracts.
    assert all(isinstance(operation.get("x-implemented"), bool) for _, _, operation in operations)
    documented = {
        (path, method) for path, method, operation in operations if operation["x-implemented"]
    }

    assert implemented == documented
