from contextlib import contextmanager

import pytest

from notification.app import create_app
from notification.repository import DependencyUnavailable, open_repository

URL = "/api/v1/subscriptions"
PREFERENCES_URL = "/api/v1/notification-preferences"
PASSENGER_ROUTES = [
    ("get", URL),
    ("post", URL),
    ("patch", f"{URL}/3f0c1b9e-5d0a-4a52-9a52-2f6f2d1d7c11"),
    ("delete", f"{URL}/3f0c1b9e-5d0a-4a52-9a52-2f6f2d1d7c11"),
    ("get", PREFERENCES_URL),
    ("put", PREFERENCES_URL),
    ("get", "/api/v1/notifications"),
    ("get", "/api/v1/notifications/3f0c1b9e-5d0a-4a52-9a52-2f6f2d1d7c11"),
]


def error_code(response):
    return response.json["error"]["code"]


# Authentication and authorization


@pytest.mark.parametrize("method,url", PASSENGER_ROUTES)
def test_nfr_sec_01_missing_or_invalid_token_is_unauthenticated(client, token, method, url):
    call = getattr(client, method)
    bad_headers = [
        {},
        {"Authorization": "Bearer not-a-jwt"},
        {"Authorization": f"Basic {token()}"},
        {"Authorization": f"Bearer {token(expires_in=-60)}"},
        {"Authorization": f"Bearer {token(secret='another-secret-of-sufficient-length-000')}"},
        {"Authorization": f"Bearer {token(account_id='not-a-uuid')}"},
    ]
    for headers in bad_headers:
        response = call(url, headers=headers)
        assert response.status_code == 401, headers
        assert error_code(response) == "UNAUTHENTICATED"
        assert response.json["error"]["correlation_id"]


@pytest.mark.parametrize("method,url", PASSENGER_ROUTES)
def test_nfr_sec_01_non_passenger_role_is_forbidden(client, token, method, url):
    response = getattr(client, method)(
        url, headers={"Authorization": f"Bearer {token(role='staff')}"}
    )
    assert response.status_code == 403
    assert error_code(response) == "FORBIDDEN"


def test_nfr_sec_01_token_signed_with_none_algorithm_is_rejected(client, new_id):
    import jwt

    forged = jwt.encode(
        {"sub": new_id(), "role": "passenger", "exp": 4102444800}, key="", algorithm="none"
    )
    response = client.get(URL, headers={"Authorization": f"Bearer {forged}"})
    assert response.status_code == 401


# FR-SUB-01


def test_fr_sub_01_passenger_subscribes_to_line_stop_and_trip(client, auth, new_id):
    account = new_id()
    for target_type in ("line", "stop", "trip"):
        target_id = new_id()
        response = client.post(
            URL,
            json={"target_type": target_type, "target_id": target_id},
            headers=auth(account),
        )
        assert response.status_code == 201
        assert response.json["target_type"] == target_type
        assert response.json["target_id"] == target_id
        assert response.json["active"] is True
        assert response.json["created_at"] == "2026-11-15T12:00:00Z"
        assert "account_id" not in response.json
    listed = client.get(URL, headers=auth(account)).json["subscriptions"]
    assert {row["target_type"] for row in listed} == {"line", "stop", "trip"}


def test_fr_sub_01_account_comes_from_token_not_from_body(client, auth, new_id):
    account, other = new_id(), new_id()
    response = client.post(
        URL,
        json={"target_type": "line", "target_id": new_id(), "account_id": other},
        headers=auth(account),
    )
    assert response.status_code == 400
    assert client.get(URL, headers=auth(other)).json["subscriptions"] == []


def test_fr_sub_01_duplicate_subscription_is_conflict(client, auth, new_id):
    account, body = new_id(), {"target_type": "stop", "target_id": new_id()}
    assert client.post(URL, json=body, headers=auth(account)).status_code == 201
    # A retried request and a differently-cased UUID are the same subscription.
    for repeat in (body, {**body, "target_id": body["target_id"].upper()}):
        response = client.post(URL, json=repeat, headers=auth(account))
        assert response.status_code == 409
        assert error_code(response) == "SUBSCRIPTION_EXISTS"
    assert len(client.get(URL, headers=auth(account)).json["subscriptions"]) == 1


def test_fr_sub_01_same_target_for_two_passengers_is_allowed(client, auth, new_id):
    body = {"target_type": "line", "target_id": new_id()}
    assert client.post(URL, json=body, headers=auth()).status_code == 201
    assert client.post(URL, json=body, headers=auth()).status_code == 201


@pytest.mark.parametrize(
    "body",
    [
        None,
        [],
        {},
        {"target_type": "route", "target_id": "3f0c1b9e-5d0a-4a52-9a52-2f6f2d1d7c11"},
        {"target_type": "line", "target_id": "42"},
        {"target_type": "line", "target_id": 42},
        {"target_type": "line"},
        {"target_id": "3f0c1b9e-5d0a-4a52-9a52-2f6f2d1d7c11"},
    ],
)
def test_fr_sub_01_invalid_subscription_input_is_rejected(client, auth, new_id, body):
    account = new_id()
    response = client.post(URL, json=body, headers=auth(account))
    assert response.status_code == 400
    assert error_code(response) == "VALIDATION_ERROR"
    assert client.get(URL, headers=auth(account)).json["subscriptions"] == []


def test_fr_sub_01_body_that_is_not_json_is_rejected(client, auth):
    response = client.post(URL, data="target_type=line", headers=auth())
    assert response.status_code == 400
    assert error_code(response) == "VALIDATION_ERROR"


# FR-SUB-02


def test_fr_sub_02_passenger_lists_modifies_and_removes_subscriptions(
    client, auth, new_id, clock
):
    account = new_id()
    first = client.post(
        URL, json={"target_type": "line", "target_id": new_id()}, headers=auth(account)
    ).json
    clock.advance(60)
    second = client.post(
        URL, json={"target_type": "stop", "target_id": new_id()}, headers=auth(account)
    ).json

    listed = client.get(URL, headers=auth(account)).json["subscriptions"]
    assert [row["subscription_id"] for row in listed] == [
        second["subscription_id"],
        first["subscription_id"],
    ]

    clock.advance(60)
    paused = client.patch(
        f"{URL}/{first['subscription_id']}", json={"active": False}, headers=auth(account)
    )
    assert paused.status_code == 200
    assert paused.json["active"] is False
    assert paused.json["updated_at"] == "2026-11-15T12:02:00Z"
    assert paused.json["created_at"] == "2026-11-15T12:00:00Z"

    new_target = new_id()
    moved = client.patch(
        f"{URL}/{first['subscription_id']}",
        json={"target_type": "trip", "target_id": new_target},
        headers=auth(account),
    )
    assert moved.status_code == 200
    assert (moved.json["target_type"], moved.json["target_id"]) == ("trip", new_target)
    assert moved.json["active"] is False

    removed = client.delete(f"{URL}/{second['subscription_id']}", headers=auth(account))
    assert removed.status_code == 204
    remaining = client.get(URL, headers=auth(account)).json["subscriptions"]
    assert [row["subscription_id"] for row in remaining] == [first["subscription_id"]]


def test_fr_sub_02_target_change_colliding_is_conflict(client, auth, new_id):
    account = new_id()
    kept = client.post(
        URL, json={"target_type": "line", "target_id": new_id()}, headers=auth(account)
    ).json
    other = client.post(
        URL, json={"target_type": "stop", "target_id": new_id()}, headers=auth(account)
    ).json
    response = client.patch(
        f"{URL}/{other['subscription_id']}",
        json={"target_type": kept["target_type"], "target_id": kept["target_id"]},
        headers=auth(account),
    )
    assert response.status_code == 409
    assert error_code(response) == "SUBSCRIPTION_EXISTS"
    listed = client.get(URL, headers=auth(account)).json["subscriptions"]
    assert {(row["target_type"], row["target_id"]) for row in listed} == {
        (kept["target_type"], kept["target_id"]),
        (other["target_type"], other["target_id"]),
    }


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"active": "no"},
        {"target_type": "line"},
        {"target_id": "3f0c1b9e-5d0a-4a52-9a52-2f6f2d1d7c11"},
        {"target_type": "bus", "target_id": "3f0c1b9e-5d0a-4a52-9a52-2f6f2d1d7c11"},
        {"active": True, "account_id": "3f0c1b9e-5d0a-4a52-9a52-2f6f2d1d7c11"},
    ],
)
def test_fr_sub_02_invalid_patch_is_rejected(client, auth, new_id, body):
    account = new_id()
    created = client.post(
        URL, json={"target_type": "line", "target_id": new_id()}, headers=auth(account)
    ).json
    response = client.patch(
        f"{URL}/{created['subscription_id']}", json=body, headers=auth(account)
    )
    assert response.status_code == 400
    assert error_code(response) == "VALIDATION_ERROR"


def test_fr_sub_02_unknown_subscription_is_not_found(client, auth, new_id):
    for subscription_id in (new_id(), "not-a-uuid"):
        patched = client.patch(f"{URL}/{subscription_id}", json={"active": False}, headers=auth())
        deleted = client.delete(f"{URL}/{subscription_id}", headers=auth())
        for response in (patched, deleted):
            assert response.status_code == 404
            assert error_code(response) == "SUBSCRIPTION_NOT_FOUND"


def test_fr_sub_02_other_passengers_subscription_is_not_found(client, auth, new_id):
    owner, intruder = new_id(), new_id()
    created = client.post(
        URL, json={"target_type": "line", "target_id": new_id()}, headers=auth(owner)
    ).json
    path = f"{URL}/{created['subscription_id']}"

    assert client.get(URL, headers=auth(intruder)).json["subscriptions"] == []
    patched = client.patch(path, json={"active": False}, headers=auth(intruder))
    deleted = client.delete(path, headers=auth(intruder))
    for response in (patched, deleted):
        assert response.status_code == 404
        assert error_code(response) == "SUBSCRIPTION_NOT_FOUND"
    assert client.get(URL, headers=auth(owner)).json["subscriptions"] == [created]


# FR-SUB-03


def test_fr_sub_03_default_preferences(client, auth):
    response = client.get(PREFERENCES_URL, headers=auth())
    assert response.status_code == 200
    assert response.json == {
        "channels": {"in_app": True},
        "event_categories": ["disruption", "network_change"],
    }


def test_fr_sub_03_passenger_replaces_preferences(client, auth, new_id):
    account, other = new_id(), new_id()
    wanted = {"channels": {"in_app": False}, "event_categories": ["disruption"]}
    stored = client.put(PREFERENCES_URL, json=wanted, headers=auth(account))
    assert stored.status_code == 200
    assert stored.json == wanted
    assert client.get(PREFERENCES_URL, headers=auth(account)).json == wanted

    # Replacing is idempotent, and one account's preferences never leak into another's.
    assert client.put(PREFERENCES_URL, json=wanted, headers=auth(account)).json == wanted
    assert client.get(PREFERENCES_URL, headers=auth(other)).json["channels"] == {"in_app": True}

    none_selected = {"channels": {"in_app": True}, "event_categories": []}
    assert client.put(PREFERENCES_URL, json=none_selected, headers=auth(account)).status_code == 200
    assert client.get(PREFERENCES_URL, headers=auth(account)).json == none_selected


@pytest.mark.parametrize(
    "body",
    [
        None,
        {},
        {"channels": {"in_app": True}},
        {"event_categories": ["disruption"]},
        {"channels": {"email": True}, "event_categories": []},
        {"channels": {"in_app": True, "email": True}, "event_categories": []},
        {"channels": {"in_app": "yes"}, "event_categories": []},
        {"channels": {}, "event_categories": []},
        {"channels": {"in_app": True}, "event_categories": ["alert"]},
        {"channels": {"in_app": True}, "event_categories": ["disruption", "disruption"]},
        {"channels": {"in_app": True}, "event_categories": "disruption"},
        {"channels": {"in_app": True}, "event_categories": [], "account_id": "x"},
    ],
)
def test_fr_sub_03_unsupported_channel_or_category_is_rejected(client, auth, new_id, body):
    account = new_id()
    before = {"channels": {"in_app": False}, "event_categories": ["network_change"]}
    client.put(PREFERENCES_URL, json=before, headers=auth(account))
    response = client.put(PREFERENCES_URL, json=body, headers=auth(account))
    assert response.status_code == 400
    assert error_code(response) == "VALIDATION_ERROR"
    assert client.get(PREFERENCES_URL, headers=auth(account)).json == before


# Dependency failure


def test_nfr_com_05_database_unavailable_returns_dependency_unavailable(
    monkeypatch, clock, token
):
    monkeypatch.setenv("JWT_SECRET", "test-secret-that-is-long-enough-for-hs256")

    @contextmanager
    def unavailable():
        raise DependencyUnavailable()
        yield

    client = create_app(unavailable, clock).test_client()
    headers = {"Authorization": f"Bearer {token()}"}
    for response in (
        client.get(URL, headers=headers),
        client.get(PREFERENCES_URL, headers=headers),
        client.get("/api/v1/notifications", headers=headers),
    ):
        assert response.status_code == 503
        assert error_code(response) == "DEPENDENCY_UNAVAILABLE"
    # Health does not depend on the database being reachable.
    assert client.get("/health").status_code == 200


def test_nfr_com_05_unreachable_postgres_is_reported_as_dependency_unavailable():
    # Nothing listens on port 1, so the connection is refused at once.
    with pytest.raises(DependencyUnavailable):
        with open_repository("postgresql://nobody:nothing@127.0.0.1:1/none"):
            pass
