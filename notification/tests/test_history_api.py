import pytest

from notification.channels import default_channels
from notification.services import DeliveryService, EventProcessor

URL = "/api/v1/notifications"
LINE = "11111111-1111-4111-8111-111111111111"


@pytest.fixture
def publish(repository_factory, clock, make_event):
    """Process an event as the worker would, optionally delivering what it creates."""

    def run(event_type, data, deliver=True):
        event = make_event(event_type, data)
        with repository_factory() as repository:
            EventProcessor(repository, clock).process(event)
            if deliver:
                DeliveryService(repository, default_channels(), clock).deliver_due()
        return event

    return run


def test_fr_not_06_passenger_lists_and_reads_notification_history(
    client, auth, subscribe, publish, new_id, clock
):
    account = new_id()
    subscribe(account, "line", LINE)
    first = publish("core.trip.cancelled", {"trip_id": new_id(), "line_id": LINE})
    clock.advance(60)
    second = publish("core.line.updated", {"line_id": LINE}, deliver=False)

    response = client.get(URL, headers=auth(account))
    assert response.status_code == 200
    assert (response.json["limit"], response.json["offset"]) == (50, 0)
    newest, oldest = response.json["notifications"]
    assert newest == {
        "notification_id": newest["notification_id"],
        "event_id": second["event_id"],
        "event_type": "core.line.updated",
        "category": "network_change",
        "data": {"line_id": LINE},
        "channel": "in_app",
        "status": "pending",
        "attempts": 0,
        "occurred_at": "2026-11-15T12:01:00Z",
        "created_at": "2026-11-15T12:01:00Z",
        "delivered_at": None,
    }
    assert oldest["event_id"] == first["event_id"]
    assert (oldest["status"], oldest["attempts"]) == ("delivered", 1)
    assert oldest["delivered_at"] == "2026-11-15T12:00:00Z"

    one = client.get(f"{URL}/{oldest['notification_id']}", headers=auth(account))
    assert one.status_code == 200
    assert one.json == oldest


def test_fr_not_06_history_is_paginated(client, auth, subscribe, publish, new_id, clock):
    account = new_id()
    subscribe(account, "line", LINE)
    events = []
    for _ in range(5):
        events.append(publish("core.line.updated", {"line_id": LINE})["event_id"])
        clock.advance(1)
    newest_first = events[::-1]

    def page(query):
        body = client.get(f"{URL}?{query}", headers=auth(account)).json
        return [row["event_id"] for row in body["notifications"]]

    assert page("limit=2") == newest_first[:2]
    assert page("limit=2&offset=2") == newest_first[2:4]
    assert page("limit=2&offset=4") == newest_first[4:]
    assert page("offset=5") == []
    assert page("limit=100") == newest_first


@pytest.mark.parametrize(
    "query", ["limit=0", "limit=101", "limit=-1", "limit=ten", "offset=-1", "offset=1.5", "limit="]
)
def test_fr_not_06_invalid_pagination_is_rejected(client, auth, query):
    response = client.get(f"{URL}?{query}", headers=auth())
    assert response.status_code == 400
    assert response.json["error"]["code"] == "VALIDATION_ERROR"


def test_fr_not_06_other_passengers_notification_is_not_found(
    client, auth, subscribe, publish, new_id
):
    owner, intruder = new_id(), new_id()
    subscribe(owner, "line", LINE)
    publish("core.line.updated", {"line_id": LINE})
    [mine] = client.get(URL, headers=auth(owner)).json["notifications"]

    assert client.get(URL, headers=auth(intruder)).json["notifications"] == []
    for notification_id in (mine["notification_id"], new_id(), "not-a-uuid"):
        response = client.get(f"{URL}/{notification_id}", headers=auth(intruder))
        assert response.status_code == 404
        assert response.json["error"]["code"] == "NOTIFICATION_NOT_FOUND"
    assert client.get(f"{URL}/{mine['notification_id']}", headers=auth(owner)).status_code == 200


def test_fr_his_01_notification_history_is_retained_after_later_events(
    client, auth, subscribe, publish, new_id, clock
):
    account, disruption = new_id(), new_id()
    subscription_id = subscribe(account, "line", LINE)
    data = {"disruption_id": disruption, "line_ids": [LINE], "description": "Delay on line 7"}
    publish("core.disruption.changed", {**data, "status": "active"})
    [original] = client.get(URL, headers=auth(account)).json["notifications"]

    clock.advance(600)
    publish("core.disruption.changed", {**data, "status": "resolved"})
    # Removing the subscription afterwards does not remove what was already notified.
    assert (
        client.delete(f"/api/v1/subscriptions/{subscription_id}", headers=auth(account)).status_code
        == 204
    )
    clock.advance(600)
    publish("core.disruption.changed", {**data, "status": "withdrawn"})

    resolved, kept = client.get(URL, headers=auth(account)).json["notifications"]
    assert kept == original
    assert kept["data"]["status"] == "active"
    assert resolved["data"]["status"] == "resolved"
