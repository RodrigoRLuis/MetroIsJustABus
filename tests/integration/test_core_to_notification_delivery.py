"""A change that core publishes reaches the passenger's history in notification: core's publisher
and routing, the declarative broker topology, notification's worker and its history API
(FR-NOT-02, NFR-PRF-03, NFR-TST-04; TD-004 of add-notification-matching-and-delivery)."""

import json
import uuid
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path

import pika
import pytest

from core.messaging import EventPublisher
from notification.app import create_app
from notification.worker import Worker, broker_parameters, handle_event
from platform_common.events import event_envelope
from testsupport import contracts
from testsupport.core_events import core_event
from testsupport.tokens import NOW_AT, signer

pytestmark = pytest.mark.integration
DEFINITIONS = Path(__file__).resolve().parents[2] / "infra" / "rabbitmq" / "definitions.json"
SUBSCRIPTIONS = "/api/v1/subscriptions"
NOTIFICATIONS = "/api/v1/notifications"


def purge(url: str) -> None:
    """Empty every queue of the broker's definitions, loaded before the tests."""
    queues = json.loads(DEFINITIONS.read_text(encoding="utf-8"))["queues"]
    connection = pika.BlockingConnection(pika.URLParameters(url))
    channel = connection.channel()
    for queue in queues:
        channel.queue_purge(queue=queue["name"])
    connection.close()


@pytest.fixture
def broker_url(rabbitmq_url):
    purge(rabbitmq_url)
    yield rabbitmq_url
    purge(rabbitmq_url)


@pytest.fixture
def notification_db(database_factory):
    return database_factory("notification")


@pytest.fixture
def client(notification_db):
    return create_app(
        database_url=notification_db.app_url, public_key=signer().public_pem, clock=lambda: NOW_AT
    ).test_client()


class Passenger:
    def __init__(self, client):
        self.client = client
        self.headers = signer().headers(uuid.uuid4())

    def subscribe(self, target_type: str, target_id: str) -> None:
        body = {"target_type": target_type, "target_id": target_id}
        response = self.client.post(SUBSCRIPTIONS, json=body, headers=self.headers)
        assert response.status_code == 201, response.json

    def notifications(self) -> dict:
        response = self.client.get(NOTIFICATIONS, headers=self.headers)
        assert response.status_code == 200, response.json
        problems = contracts.validate_response(
            NOTIFICATIONS, "get", 200, response.json, openapi=contracts.NOTIFICATION_OPENAPI
        )
        assert problems == [], problems
        return response.json


def publish_as_core(url: str, event: dict) -> None:
    connection = pika.BlockingConnection(pika.URLParameters(url))
    EventPublisher(connection).publish(event)
    connection.close()


def run_worker(url: str, database, tmp_path) -> int:
    return Worker(
        lambda: pika.BlockingConnection(broker_parameters(url)),
        partial(handle_event, database.app_url),
        heartbeat=tmp_path / "alive",
        idle_tick=0.2,
        stop_when_idle=True,
    ).run()


def cancelled_trip() -> dict:
    """core.trip.cancelled as core writes it, for a trip a staff member cancelled."""
    data = core_event("core.trip.cancelled")["data"]
    data.pop("cause_disruption_id", None)
    return event_envelope("core.trip.cancelled", data, "core-to-passenger", "core")


def test_fr_not_02_core_change_reaches_passenger_history(
    broker_url, notification_db, client, tmp_path
):
    ana, rui = Passenger(client), Passenger(client)
    event = cancelled_trip()
    ana.subscribe("line", event["data"]["line_id"])
    rui.subscribe("line", str(uuid.uuid4()))

    publish_as_core(broker_url, event)
    assert run_worker(broker_url, notification_db, tmp_path) == 0

    items = ana.notifications()["items"]
    assert len(items) == 1
    assert items[0]["event_type"] == "cancellation"
    assert items[0]["change_type"] == "core.trip.cancelled"
    assert items[0]["event_version"] == 1
    assert items[0]["snapshot"] == event["data"]
    assert rui.notifications()["items"] == []


def test_nfr_prf_03_delivered_within_60_seconds(broker_url, notification_db, client, tmp_path):
    ana = Passenger(client)
    event = cancelled_trip()
    ana.subscribe("trip", event["data"]["trip_id"])

    publish_as_core(broker_url, event)
    assert run_worker(broker_url, notification_db, tmp_path) == 0

    (item,) = ana.notifications()["items"]
    occurred_at = datetime.fromisoformat(item["occurred_at"])
    delivered_at = datetime.fromisoformat(item["delivered_at"])
    assert occurred_at == datetime.fromisoformat(event["occurred_at"])
    assert delivered_at - occurred_at < timedelta(seconds=60)
