"""Acceptance of add-event-publishing: a staff change made through core's real API reaches its
consumer's queue through one pass of core-worker and the real broker, and the API keeps working
while the broker is down (TD-009).

Requirements: FR-NET-06, FR-DIS-06, NFR-REL-02, NFR-AVL-02.
"""

import json
import time
import uuid
from datetime import datetime, timedelta, timezone

import pika
import pytest

from core.app import create_app
from core.worker import Worker
from testsupport.clock import FixedClock
from testsupport.core_api import CORRELATION_ID, STOPS, new_line, new_stop
from testsupport.worker import outbox_relay

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 1, 9, 30, tzinfo=timezone.utc)
NOTIFICATION_QUEUE = "notification.core-events.v1"
TICKETING_QUEUE = "ticketing.core-events.v1"
ALL_QUEUES = tuple(
    primary + suffix
    for primary in (TICKETING_QUEUE, NOTIFICATION_QUEUE)
    for suffix in ("", ".retry", ".dlq")
)
# Nothing listens on port 1: every connection to it is refused at once.
UNREACHABLE_BROKER = "amqp://core:unused@127.0.0.1:1/"
WAIT_SECONDS = 5


@pytest.fixture
def core_db(database_factory):
    return database_factory("core")


@pytest.fixture
def client(core_db):
    return create_app(database_url=core_db.app_url, clock=FixedClock(NOW)).test_client()


@pytest.fixture
def staff(client):
    token = client.application.extensions["core.token_issuer"].issue(uuid.uuid4(), "staff", NOW)
    return {"Authorization": f"Bearer {token}", "X-Correlation-Id": CORRELATION_ID}


@pytest.fixture
def broker_url(rabbitmq_url):
    def purge_all() -> None:
        connection = pika.BlockingConnection(pika.URLParameters(rabbitmq_url))
        channel = connection.channel()
        for queue in ALL_QUEUES:
            channel.queue_purge(queue=queue)
        connection.close()

    purge_all()
    yield rabbitmq_url
    purge_all()


def worker_for(core_db, broker_url: str, tmp_path):
    """core-worker's relay, as main builds it, in a worker the test drives pass by pass."""
    relay = outbox_relay(core_db.app_url, broker_url, lambda: NOW)
    worker = Worker([relay], lambda: NOW, heartbeat_file=tmp_path / "alive")
    return worker, relay


def received(broker_url: str, queue: str) -> list[dict]:
    """The events waiting in the queue, consumed: until the queue stays quiet for a second, or
    the deadline passes. Never a sleep."""
    connection = pika.BlockingConnection(pika.URLParameters(broker_url))
    channel = connection.channel()
    events = []
    deadline = time.monotonic() + WAIT_SECONDS
    for method, _, body in channel.consume(queue, inactivity_timeout=1):
        if method is None or time.monotonic() > deadline:
            break
        events.append(json.loads(body))
        channel.basic_ack(method.delivery_tag)
    channel.cancel()
    connection.close()
    return events


def outbox(core_db) -> list[tuple]:
    with core_db.connect_owner() as connection:
        return connection.execute(
            "SELECT event_id::text, event_type, published_at FROM outbox_events"
            " ORDER BY occurred_at, event_type"
        ).fetchall()


def test_fr_net_06_stop_created_event_reaches_notification_queue(
    core_db, client, staff, broker_url, tmp_path
):
    stop_id = new_stop(client, staff, "Cais do Sodré")
    worker, relay = worker_for(core_db, broker_url, tmp_path)

    worker.run_once(NOW)
    relay.disconnect()

    [delivered] = received(broker_url, NOTIFICATION_QUEUE)
    assert delivered["event_type"] == "core.stop.created"
    assert delivered["data"]["stop_id"] == stop_id
    assert delivered["correlation_id"] == CORRELATION_ID
    # Ticketing does not consume stop events.
    assert received(broker_url, TICKETING_QUEUE) == []
    assert outbox(core_db) == [(delivered["event_id"], "core.stop.created", NOW)]


def test_fr_net_06_schedule_published_events_reach_their_queues(
    core_db, client, staff, broker_url, tmp_path
):
    stops = [new_stop(client, staff, name) for name in ("Santos", "Rato")]
    line_id = new_line(client, staff, stops, code="3", name="Santos - Rato", minutes=[0, 10])
    schedule = client.post("/api/v1/admin/schedules", headers=staff, json={
        "line_id": line_id,
        "name": "Line 3 Monday",
        "days_of_week": [1],
        "valid_from": "2026-12-07",
        "valid_to": "2026-12-07",
        "priority": 0,
        "trips": [{"departure": departure, "capacity": 80} for departure in ("07:15", "10:00")],
    })
    assert schedule.status_code == 201, schedule.json
    published = client.post(
        f"/api/v1/admin/schedules/{schedule.json['schedule_id']}/publication", headers=staff
    )
    assert published.status_code == 200, published.json
    worker, relay = worker_for(core_db, broker_url, tmp_path)

    worker.run_once(NOW)
    relay.disconnect()

    to_notification = received(broker_url, NOTIFICATION_QUEUE)
    to_ticketing = received(broker_url, TICKETING_QUEUE)
    [schedule_event] = [
        event for event in to_notification if event["event_type"] == "core.schedule.published"
    ]
    assert schedule_event["data"]["schedule_id"] == schedule.json["schedule_id"]
    # The generated trips go to ticketing, which keeps its copy of trips; notification does not
    # consume core.trip.scheduled.
    assert [event["event_type"] for event in to_ticketing] == ["core.trip.scheduled"] * 2
    assert "core.trip.scheduled" not in {event["event_type"] for event in to_notification}
    assert all(published_at == NOW for _, _, published_at in outbox(core_db))


def test_fr_dis_06_disruption_registered_event_reaches_notification_queue(
    core_db, client, staff, broker_url, tmp_path
):
    stops = [new_stop(client, staff, name) for name in ("Santos", "Rato")]
    line_id = new_line(client, staff, stops, code="3", name="Santos - Rato", minutes=[0, 10])
    registered = client.post(
        "/api/v1/admin/disruptions",
        headers=staff,
        json={
            "type": "cancellation",
            "description": "Line 3 does not run on Monday.",
            "starts_at": "2026-12-07T00:00:00Z",
            "ends_at": "2026-12-08T00:00:00Z",
            "line_ids": [line_id],
        },
    )
    assert registered.status_code == 201, registered.json
    worker, relay = worker_for(core_db, broker_url, tmp_path)

    worker.run_once(NOW)
    relay.disconnect()

    delivered = received(broker_url, NOTIFICATION_QUEUE)
    # The API's clock is fixed, so the four share one occurred_at; their order is covered by
    # test_outbox_relay.py.
    assert sorted(event["event_type"] for event in delivered) == [
        "core.disruption.registered",
        "core.line.created",
        "core.stop.created",
        "core.stop.created",
    ]
    [disruption] = [
        event for event in delivered if event["event_type"] == "core.disruption.registered"
    ]
    assert disruption["data"]["disruption_id"] == registered.json["disruption_id"]
    assert disruption["correlation_id"] == CORRELATION_ID
    assert all(published_at == NOW for _, _, published_at in outbox(core_db))


def test_nfr_avl_02_staff_change_accepted_while_broker_down(core_db, client, staff, tmp_path):
    worker, relay = worker_for(core_db, UNREACHABLE_BROKER, tmp_path)
    worker.run_once(NOW)

    created = client.post(
        STOPS,
        json={"name": "Cais do Sodré", "latitude": 38.7057, "longitude": -9.1449},
        headers=staff,
    )
    # The relay's retry after its 1 s backoff fails again.
    worker.run_once(NOW + timedelta(seconds=1))

    assert created.status_code == 201, created.json
    assert client.get("/health").json["status"] == "ready"
    [(_, event_type, published_at)] = outbox(core_db)
    assert (event_type, published_at) == ("core.stop.created", None)
    # The worker keeps running: the failures are the relay task's, retried on its backoff, and
    # two in a row are an outage, not yet a stuck worker.
    assert relay.failures == 2
    assert worker.healthy()
