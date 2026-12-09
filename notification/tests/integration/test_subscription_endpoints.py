"""Acceptance tests of subscriptions and notification preferences against a real, migrated
notification database, reached with the application role as in the deployed topology (FR-SUB-01,
FR-SUB-02, FR-SUB-03, FR-SUB-04, NFR-SEC-01, NFR-COM-03; TD-004, TD-006, TD-007 of
add-subscriptions-and-preferences; TD-001, TD-005 of add-notification-time-windows).

Core is not running in these tests: tokens are verified with the configured public key only."""

import threading
import uuid
from datetime import datetime

import pytest

from notification.app import create_app
from testsupport import contracts
from testsupport.tokens import NOW_AT, signer

pytestmark = pytest.mark.integration

LIST = "/api/v1/subscriptions"
ONE = "/api/v1/subscriptions/{subscription_id}"
PREFERENCES = "/api/v1/notification-preferences"
WINDOWS = "/api/v1/notification-preferences/time-windows"
ALL_TYPES = ["delay", "cancellation", "diversion", "schedule_change"]


@pytest.fixture
def notification_db(database_factory):
    return database_factory("notification")


@pytest.fixture
def app(notification_db):
    return create_app(
        database_url=notification_db.app_url, public_key=signer().public_pem, clock=lambda: NOW_AT
    )


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def owner(notification_db):
    # The migration (owner) role, for seeding and inspecting rows directly.
    with notification_db.connect_owner(autocommit=True) as connection:
        yield connection


class Passenger:
    def __init__(self, client):
        self.client = client
        self.account_id = uuid.uuid4()
        self.headers = signer().headers(self.account_id)

    def subscribe(self, target_type: str, target_id=None):
        body = {"target_type": target_type, "target_id": str(target_id or uuid.uuid4())}
        return self.client.post(LIST, json=body, headers=self.headers)

    def subscriptions(self) -> list[dict]:
        response = self.client.get(LIST, headers=self.headers)
        assert response.status_code == 200, response.json
        return response.json["items"]

    def set_active(self, subscription_id: str, active):
        return self.client.patch(f"{LIST}/{subscription_id}", json={"active": active},
                                 headers=self.headers)

    def remove(self, subscription_id: str):
        return self.client.delete(f"{LIST}/{subscription_id}", headers=self.headers)

    def preferences(self):
        return self.client.get(PREFERENCES, headers=self.headers)

    def set_preferences(self, event_types):
        return self.client.put(PREFERENCES, json={"event_types": event_types},
                               headers=self.headers)

    def windows(self):
        return self.client.get(WINDOWS, headers=self.headers)

    def set_windows(self, windows):
        return self.client.put(WINDOWS, json={"time_windows": windows}, headers=self.headers)


def count(owner, table: str, account_id: uuid.UUID) -> int:
    return owner.execute(
        f"SELECT count(*) FROM {table} WHERE account_id = %s", (account_id,)
    ).fetchone()[0]


def seed_subscriptions(owner, account_id: uuid.UUID, number: int) -> None:
    owner.execute(
        "INSERT INTO subscriptions (account_id, target_type, target_id)"
        " SELECT %s, 'stop', gen_random_uuid() FROM generate_series(1, %s)",
        (account_id, number),
    )


def instant(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def test_fr_sub_01_passenger_subscribes_to_line_stop_and_trip(client, owner):
    ana = Passenger(client)
    targets = {kind: str(uuid.uuid4()) for kind in ("line", "stop", "trip")}

    responses = {kind: ana.subscribe(kind, target) for kind, target in targets.items()}

    for kind, response in responses.items():
        assert response.status_code == 201, response.json
        created = response.json
        assert (created["target_type"], created["target_id"]) == (kind, targets[kind])
        assert created["active"] is True
        assert created["created_at"].endswith("Z") and created["updated_at"].endswith("Z")
        assert uuid.UUID(created["subscription_id"]).version == 4
    listed = {item["subscription_id"] for item in ana.subscriptions()}
    assert listed == {response.json["subscription_id"] for response in responses.values()}
    assert count(owner, "subscriptions", ana.account_id) == 3


def test_fr_sub_01_repeated_subscription_returns_409(client, owner):
    ana = Passenger(client)
    line = uuid.uuid4()
    assert ana.subscribe("line", line).status_code == 201

    retried = ana.subscribe("line", line)

    assert retried.status_code == 409
    assert retried.json["error"]["code"] == "SUBSCRIPTION_ALREADY_EXISTS"
    assert count(owner, "subscriptions", ana.account_id) == 1


def run_together(app, requests) -> list[int]:
    """Send the requests from separate threads, released at the same moment; return the statuses."""
    barrier = threading.Barrier(len(requests))
    statuses: list[int | None] = [None] * len(requests)

    def send(index: int, headers: dict, body: dict) -> None:
        client = app.test_client()
        barrier.wait()
        statuses[index] = client.post(LIST, json=body, headers=headers).status_code

    threads = [
        threading.Thread(target=send, args=(index, headers, body))
        for index, (headers, body) in enumerate(requests)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    return statuses


def test_fr_sub_01_concurrent_subscriptions_store_one(app, owner):
    ana = Passenger(app.test_client())
    body = {"target_type": "stop", "target_id": str(uuid.uuid4())}

    statuses = run_together(app, [(ana.headers, body)] * 8)

    assert sorted(statuses) == [201] + [409] * 7
    assert count(owner, "subscriptions", ana.account_id) == 1


def test_fr_sub_01_concurrent_subscriptions_never_pass_limit(app, owner):
    ana = Passenger(app.test_client())
    seed_subscriptions(owner, ana.account_id, 98)
    bodies = [{"target_type": "trip", "target_id": str(uuid.uuid4())} for _ in range(6)]

    statuses = run_together(app, [(ana.headers, body) for body in bodies])

    assert sorted(statuses) == [201, 201, 422, 422, 422, 422]
    assert count(owner, "subscriptions", ana.account_id) == 100


def test_fr_sub_01_two_passengers_subscribe_to_same_trip(client, owner):
    ana, rui = Passenger(client), Passenger(client)
    trip = uuid.uuid4()

    assert ana.subscribe("trip", trip).status_code == 201
    assert rui.subscribe("trip", trip).status_code == 201

    assert [item["target_id"] for item in ana.subscriptions()] == [str(trip)]
    assert [item["target_id"] for item in rui.subscriptions()] == [str(trip)]


def test_fr_sub_01_subscription_limit_reached_returns_422(client, owner):
    ana = Passenger(client)
    seed_subscriptions(owner, ana.account_id, 99)
    last = uuid.uuid4()
    assert ana.subscribe("line", last).status_code == 201

    over = ana.subscribe("line")
    retry_of_last = ana.subscribe("line", last)

    assert over.status_code == 422
    assert over.json["error"]["code"] == "SUBSCRIPTION_LIMIT_REACHED"
    assert retry_of_last.status_code == 409
    assert count(owner, "subscriptions", ana.account_id) == 100
    assert len(ana.subscriptions()) == 100
    # Removing one makes room again.
    assert ana.remove(ana.subscriptions()[0]["subscription_id"]).status_code == 204
    assert ana.subscribe("line").status_code == 201


def test_fr_sub_01_malformed_subscription_stores_nothing(client, owner):
    ana = Passenger(client)

    response = client.post(LIST, json={"target_type": "route", "target_id": str(uuid.uuid4())},
                           headers=ana.headers)

    assert response.status_code == 400
    assert owner.execute("SELECT count(*) FROM subscriptions").fetchone()[0] == 0


def test_fr_sub_02_list_returns_only_own_subscriptions_newest_first(client):
    ana, rui = Passenger(client), Passenger(client)
    created = [ana.subscribe(kind).json["subscription_id"] for kind in ("line", "stop", "trip")]
    rui.subscribe("line")

    items = ana.subscriptions()

    assert [item["subscription_id"] for item in items] == list(reversed(created))
    times = [instant(item["created_at"]) for item in items]
    assert times == sorted(times, reverse=True)
    assert len(rui.subscriptions()) == 1


def test_fr_sub_02_pause_and_resume_subscription(client, owner):
    ana = Passenger(client)
    created = ana.subscribe("line").json

    paused = ana.set_active(created["subscription_id"], False)

    assert paused.status_code == 200
    assert paused.json["active"] is False
    assert instant(paused.json["updated_at"]) > instant(created["updated_at"])
    assert (paused.json["created_at"], paused.json["target_id"]) == (
        created["created_at"], created["target_id"],
    )
    assert ana.subscriptions()[0]["active"] is False

    resumed = ana.set_active(created["subscription_id"], True)

    assert resumed.status_code == 200 and resumed.json["active"] is True
    assert owner.execute(
        "SELECT active FROM subscriptions WHERE id = %s", (created["subscription_id"],)
    ).fetchone()[0] is True


def test_fr_sub_02_remove_and_repeated_removal(client, owner):
    ana = Passenger(client)
    kept = ana.subscribe("stop").json["subscription_id"]
    removed = ana.subscribe("trip").json["subscription_id"]

    response = ana.remove(removed)

    assert response.status_code == 204 and response.get_data() == b""
    assert [item["subscription_id"] for item in ana.subscriptions()] == [kept]
    # Deleted, not kept as history.
    assert owner.execute(
        "SELECT count(*) FROM subscriptions WHERE id = %s", (removed,)
    ).fetchone()[0] == 0

    again = ana.remove(removed)

    assert again.status_code == 404
    assert again.json["error"]["code"] == "SUBSCRIPTION_NOT_FOUND"
    assert count(owner, "subscriptions", ana.account_id) == 1


def test_fr_sub_02_other_passengers_subscription_returns_404(client, owner):
    ana, rui = Passenger(client), Passenger(client)
    anas = ana.subscribe("line").json

    attempts = [rui.set_active(anas["subscription_id"], False), rui.remove(anas["subscription_id"])]

    for response in attempts:
        assert response.status_code == 404
        assert response.json["error"]["code"] == "SUBSCRIPTION_NOT_FOUND"
    # Indistinguishable from an id that does not exist.
    missing = rui.remove(str(uuid.uuid4()))
    assert (missing.status_code, missing.json["error"]["message"]) == (
        404, attempts[1].json["error"]["message"],
    )
    assert ana.subscriptions() == [anas]
    assert rui.subscriptions() == []


def test_fr_sub_03_default_replace_and_empty_preferences(client, owner):
    ana = Passenger(client)

    assert ana.preferences().json == {"event_types": ALL_TYPES}
    assert count(owner, "notification_preferences", ana.account_id) == 0

    replaced = ana.set_preferences(["cancellation", "delay"])

    assert replaced.status_code == 200
    assert replaced.json == {"event_types": ["delay", "cancellation"]}
    assert ana.preferences().json == {"event_types": ["delay", "cancellation"]}

    emptied = ana.set_preferences([])

    assert emptied.status_code == 200 and emptied.json == {"event_types": []}
    assert ana.preferences().json == {"event_types": []}


def test_fr_sub_03_repeated_put_keeps_one_row(client, owner):
    ana = Passenger(client)

    first = ana.set_preferences(["diversion"])
    second = ana.set_preferences(["diversion"])

    assert (first.status_code, second.status_code) == (200, 200)
    assert first.json == second.json == {"event_types": ["diversion"]}
    assert count(owner, "notification_preferences", ana.account_id) == 1


def test_fr_sub_03_malformed_preferences_leave_stored_unchanged(client):
    ana = Passenger(client)
    ana.set_preferences(["schedule_change"])

    rejected = ana.set_preferences(["schedule_change", "alert"])

    assert rejected.status_code == 400
    assert ana.preferences().json == {"event_types": ["schedule_change"]}


def test_fr_sub_03_preferences_independent_per_passenger(client):
    ana, rui = Passenger(client), Passenger(client)
    ana.set_preferences(["delay"])
    rui.set_preferences(["diversion", "schedule_change"])

    ana.set_preferences([])

    assert ana.preferences().json == {"event_types": []}
    assert rui.preferences().json == {"event_types": ["diversion", "schedule_change"]}


MORNINGS = {"days": ["mon", "tue", "wed", "thu", "fri"], "start": "07:00", "end": "09:30"}
SATURDAY_NIGHT = {"days": ["sat"], "start": "22:00", "end": "02:00"}


def test_fr_sub_04_passenger_replaces_time_windows(client, owner):
    ana = Passenger(client)

    assert ana.windows().json == {"time_windows": []}
    assert count(owner, "notification_time_windows", ana.account_id) == 0

    replaced = ana.set_windows([SATURDAY_NIGHT, MORNINGS])

    assert replaced.status_code == 200
    assert replaced.json == {"time_windows": [SATURDAY_NIGHT, MORNINGS]}
    assert ana.windows().json == {"time_windows": [SATURDAY_NIGHT, MORNINGS]}
    assert count(owner, "notification_time_windows", ana.account_id) == 2

    emptied = ana.set_windows([])

    assert emptied.status_code == 200 and emptied.json == {"time_windows": []}
    assert ana.windows().json == {"time_windows": []}
    assert count(owner, "notification_time_windows", ana.account_id) == 0


def test_fr_sub_04_repeated_time_windows_put_keeps_one_list(client, owner):
    ana = Passenger(client)

    first = ana.set_windows([MORNINGS])
    second = ana.set_windows([MORNINGS])

    assert (first.status_code, second.status_code) == (200, 200)
    assert first.json == second.json == {"time_windows": [MORNINGS]}
    assert count(owner, "notification_time_windows", ana.account_id) == 1


def test_fr_sub_04_concurrent_time_windows_replacements_leave_one_list(app, owner):
    ana = Passenger(app.test_client())
    lists = [[MORNINGS] * size for size in range(1, 9)]
    barrier = threading.Barrier(len(lists))
    statuses: list[int | None] = [None] * len(lists)

    def replace(index: int) -> None:
        client = app.test_client()
        barrier.wait()
        statuses[index] = client.put(
            WINDOWS, json={"time_windows": lists[index]}, headers=ana.headers
        ).status_code

    threads = [threading.Thread(target=replace, args=(index,)) for index in range(len(lists))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert statuses == [200] * len(lists)
    stored = ana.windows().json["time_windows"]
    assert stored in lists
    assert count(owner, "notification_time_windows", ana.account_id) == len(stored)


def test_fr_sub_04_malformed_time_windows_leave_stored_unchanged(client):
    ana = Passenger(client)
    ana.set_windows([MORNINGS])

    rejected = ana.set_windows([MORNINGS, {**SATURDAY_NIGHT, "days": ["sat", "sat"]}])

    assert rejected.status_code == 400
    assert rejected.json["error"]["code"] == "VALIDATION_ERROR"
    assert ana.windows().json == {"time_windows": [MORNINGS]}


def test_fr_sub_04_time_windows_and_event_types_independent(client):
    ana = Passenger(client)
    ana.set_preferences(["delay"])

    ana.set_windows([MORNINGS])
    assert ana.preferences().json == {"event_types": ["delay"]}

    ana.set_preferences(["cancellation"])
    assert ana.windows().json == {"time_windows": [MORNINGS]}


def test_fr_sub_04_time_windows_independent_per_passenger(client):
    ana, rui = Passenger(client), Passenger(client)
    ana.set_windows([MORNINGS])
    rui.set_windows([SATURDAY_NIGHT])

    ana.set_windows([])

    assert ana.windows().json == {"time_windows": []}
    assert rui.windows().json == {"time_windows": [SATURDAY_NIGHT]}


def test_nfr_com_03_time_windows_endpoints_match_contract(client):
    ana = Passenger(client)
    staff = signer().headers(uuid.uuid4(), role="staff")
    down = create_app(
        database_url="postgresql://notification_app:unused@127.0.0.1:1/notification_db",
        public_key=signer().public_pem,
        clock=lambda: NOW_AT,
    ).test_client()
    body = {"time_windows": [MORNINGS]}

    responses = [
        ("get", ana.windows()),
        ("get", client.get(WINDOWS)),
        ("get", client.get(WINDOWS, headers=staff)),
        ("get", down.get(WINDOWS, headers=ana.headers)),
        ("put", ana.set_windows([MORNINGS, SATURDAY_NIGHT])),
        ("put", ana.set_windows([{**MORNINGS, "start": "24:00"}])),
        ("put", client.put(WINDOWS, json=body)),
        ("put", client.put(WINDOWS, json=body, headers=staff)),
        ("put", down.put(WINDOWS, json=body, headers=ana.headers)),
    ]

    assert [response.status_code for _, response in responses] == [
        200, 401, 403, 503, 200, 400, 401, 403, 503,
    ]
    for method, response in responses:
        problems = contracts.validate_response(
            WINDOWS, method, response.status_code, response.json,
            openapi=contracts.NOTIFICATION_OPENAPI,
        )
        assert problems == [], f"{method.upper()} {WINDOWS} {response.status_code}: {problems}"


def test_nfr_com_03_subscription_endpoints_match_contract(client, owner):
    ana, rui = Passenger(client), Passenger(client)
    staff = signer().headers(uuid.uuid4(), role="staff")
    created = ana.subscribe("line")
    subscription = created.json["subscription_id"]
    seed_subscriptions(owner, rui.account_id, 100)
    down = create_app(
        database_url="postgresql://notification_app:unused@127.0.0.1:1/notification_db",
        public_key=signer().public_pem,
        clock=lambda: NOW_AT,
    ).test_client()
    bad = {"target_type": "route", "target_id": "x"}

    responses = [
        (LIST, "post", created),
        (LIST, "post", ana.subscribe("line", created.json["target_id"])),
        (LIST, "post", rui.subscribe("stop")),
        (LIST, "post", client.post(LIST, json=bad, headers=ana.headers)),
        (LIST, "post", client.post(LIST, json=bad)),
        (LIST, "post", client.post(LIST, json=bad, headers=staff)),
        (LIST, "post", down.post(LIST, json={"target_type": "stop", "target_id": subscription},
                                 headers=ana.headers)),
        (LIST, "get", client.get(LIST, headers=ana.headers)),
        (LIST, "get", client.get(LIST, headers=rui.headers)),
        (LIST, "get", client.get(LIST)),
        (LIST, "get", client.get(LIST, headers=staff)),
        (LIST, "get", down.get(LIST, headers=ana.headers)),
        (ONE, "patch", ana.set_active(subscription, False)),
        (ONE, "patch", rui.set_active(subscription, True)),
        (ONE, "patch", ana.set_active("not-a-uuid", True)),
        (ONE, "patch", client.patch(f"{LIST}/{subscription}", json={"active": True})),
        (ONE, "patch", client.patch(f"{LIST}/{subscription}", json={"active": True},
                                    headers=staff)),
        (ONE, "patch", down.patch(f"{LIST}/{subscription}", json={"active": True},
                                  headers=ana.headers)),
        (ONE, "delete", rui.remove(subscription)),
        (ONE, "delete", ana.remove("not-a-uuid")),
        (ONE, "delete", client.delete(f"{LIST}/{subscription}")),
        (ONE, "delete", client.delete(f"{LIST}/{subscription}", headers=staff)),
        (ONE, "delete", down.delete(f"{LIST}/{subscription}", headers=ana.headers)),
        (ONE, "delete", ana.remove(subscription)),
        (PREFERENCES, "get", ana.preferences()),
        (PREFERENCES, "get", client.get(PREFERENCES)),
        (PREFERENCES, "get", client.get(PREFERENCES, headers=staff)),
        (PREFERENCES, "get", down.get(PREFERENCES, headers=ana.headers)),
        (PREFERENCES, "put", ana.set_preferences(["delay"])),
        (PREFERENCES, "put", ana.set_preferences(["delay", "delay"])),
        (PREFERENCES, "put", client.put(PREFERENCES, json={"event_types": []})),
        (PREFERENCES, "put", client.put(PREFERENCES, json={"event_types": []}, headers=staff)),
        (PREFERENCES, "put", down.put(PREFERENCES, json={"event_types": []},
                                      headers=ana.headers)),
    ]

    statuses = [(path, method, response.status_code) for path, method, response in responses]
    assert [status for _, _, status in statuses] == [
        201, 409, 422, 400, 401, 403, 503,
        200, 200, 401, 403, 503,
        200, 404, 400, 401, 403, 503,
        404, 400, 401, 403, 503, 204,
        200, 401, 403, 503,
        200, 400, 401, 403, 503,
    ]
    for path, method, response in responses:
        if response.status_code == 204:
            assert response.get_data() == b""
            continue
        problems = contracts.validate_response(
            path, method, response.status_code, response.json,
            openapi=contracts.NOTIFICATION_OPENAPI,
        )
        assert problems == [], f"{method.upper()} {path} {response.status_code}: {problems}"
