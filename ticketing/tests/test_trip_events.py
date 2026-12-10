import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from functools import partial
from threading import Barrier, Event
from unittest.mock import Mock
from uuid import UUID, uuid4

import pika
import pytest

from core.audit.log import AuditLog
from core.messaging import EventPublisher
from core.outbox import Outbox
from core.trips.repository import TripRepository
from core.trips.service import TripService
from platform_common.db import DependencyUnavailable
from platform_common.runtime import utc_instant
from testsupport.clock import FixedClock
from testsupport.core_api import TEST_ACTOR, events
from testsupport.core_events import core_event
from testsupport.core_seed import seed_trip
from testsupport.worker import outbox_relay, publish_pending
from ticketing.consumer import EventConsumer, persist_trip_event
from ticketing.occupancy_repository import OccupancyRepository
from ticketing.occupancy_service import OccupancyProjector
from ticketing.tests.test_occupancy import START, boarding, path, snapshot
from ticketing.trip_event_worker import (
    QUEUE,
    broker_parameters,
    consume_session,
    consume_trip_events,
    handle_delivery,
)
from ticketing.trip_read_model import read_model_row

pytestmark = pytest.mark.integration


@pytest.fixture
def trip_store(database):
    return OccupancyRepository(database.app_url)


@pytest.fixture
def event_consumer(database):
    return EventConsumer(partial(persist_trip_event, database.app_url))


def update(trip, capacity, version):
    data = {**trip, "capacity": capacity, "updated_at": utc_instant(version)}
    return core_event("core.trip.updated", data=data)


def test_fr_occ_01_apply_trip_capacity_event(app, trip_store, event_consumer):
    trip = snapshot(capacity=4)
    trip_store.retain_trip(read_model_row(trip))
    event_consumer.handle(update(trip, 2, START + timedelta(seconds=1)))

    estimate = app.test_client().get(path(trip))
    assert estimate.status_code == 200
    assert estimate.json["capacity"] == estimate.json["available_capacity"] == 2


def test_nfr_com_06_duplicate_trip_delivery(database, trip_store, event_consumer):
    trip = snapshot()
    event = update(trip, 6, START + timedelta(seconds=1))
    start = Barrier(2, timeout=5)

    def deliver():
        start.wait()
        return event_consumer.handle(event)

    with ThreadPoolExecutor(max_workers=2) as workers:
        jobs = [workers.submit(deliver) for _ in range(2)]
        assert all(job.result(timeout=10) for job in jobs)

    replay_with_changed_body = {**event, "data": {**event["data"], "capacity": 9}}
    replay_with_changed_body["data"]["updated_at"] = utc_instant(START + timedelta(seconds=2))
    event_consumer.handle(replay_with_changed_body)
    assert trip_store.trip(trip["trip_id"])["payload"]["capacity"] == 6
    with database.connect_app() as connection:
        assert connection.execute("SELECT COUNT(*) FROM processed_events").fetchone() == (1,)


def test_nfr_rel_06_older_trip_snapshot_is_ignored(trip_store, event_consumer):
    trip = snapshot()
    latest = update(trip, 3, START + timedelta(seconds=2))["data"]
    event_consumer.handle(core_event("core.trip.updated", data=latest))
    event_consumer.handle(update(trip, 7, START + timedelta(seconds=1)))
    event_consumer.handle(update(trip, 9, START + timedelta(seconds=2)))
    assert trip_store.retain_trip(read_model_row(trip))["payload"] == latest


def test_nfr_com_05_trip_delivery_rolls_back(database, trip_store, event_consumer):
    event = update(snapshot(), 8, START + timedelta(seconds=1))
    with database.connect_owner() as connection:
        connection.execute("LOCK TABLE trip_read_model IN ACCESS EXCLUSIVE MODE")
        with pytest.raises(DependencyUnavailable):
            event_consumer.handle(event)
    with database.connect_app() as connection:
        assert connection.execute("SELECT COUNT(*) FROM processed_events").fetchone() == (0,)
    assert trip_store.trip(event["data"]["trip_id"]) is None
    event_consumer.handle(event)
    assert trip_store.trip(event["data"]["trip_id"])["payload"]["capacity"] == 8


def test_nfr_com_05_cached_occupancy_survives_broker_outage(
    app, database, trip_store, monkeypatch,
):
    trip = snapshot(4)
    trip_store.retain_trip(read_model_row(trip))
    app.config["OCCUPANCY_BACKFILL"] = None
    stop = Event()
    client = app.test_client()

    def unavailable(_parameters):
        stop.set()
        raise OSError("broker unavailable")

    monkeypatch.setattr(pika, "BlockingConnection", Mock(side_effect=unavailable))
    consume_trip_events(database.app_url, "amqp://localhost/", stop)
    observed = client.get(path(trip))
    assert observed.status_code == 200
    assert observed.json["capacity"] == 4


@pytest.fixture
def broker_url(rabbitmq_url):
    def purge():
        with pika.BlockingConnection(broker_parameters(rabbitmq_url)) as broker:
            channel = broker.channel()
            for queue in (QUEUE, f"{QUEUE}.dlq", "notification.core-events.v1"):
                channel.queue_purge(queue=queue)

    purge()
    yield rabbitmq_url
    purge()


def test_nfr_rel_02_nfr_com_06_trip_event_redelivered_after_consumer_disconnect(
    database, trip_store, event_consumer, broker_url,
):
    event = update(snapshot(), 7, START + timedelta(seconds=1))
    trip_id = event["data"]["trip_id"]
    parameters = broker_parameters(broker_url)
    # Fetch manually to stop at the commit-to-ACK boundary without starting the consume loop.
    with pika.BlockingConnection(parameters) as broker:
        EventPublisher(broker).publish(event)
        delivery, _, body = broker.channel().basic_get(QUEUE, auto_ack=False)
        assert delivery is not None and not delivery.redelivered
        event_consumer.handle(json.loads(body))
        assert trip_store.trip(trip_id)["payload"]["capacity"] == 7
        # Closing before the ACK reproduces a lost consumer connection after commit.

    replacement_consumer = EventConsumer(partial(persist_trip_event, database.app_url))
    with pika.BlockingConnection(parameters) as broker:
        channel = broker.channel()
        delivery, _, body = channel.basic_get(QUEUE, auto_ack=False)
        assert delivery is not None and delivery.redelivered
        handle_delivery(broker, channel, delivery.delivery_tag, body, replacement_consumer)

    with pika.BlockingConnection(parameters) as broker:
        assert broker.channel().basic_get(QUEUE, auto_ack=False) == (None, None, None)
    with database.connect_app() as connection:
        processed = connection.execute("SELECT event_id FROM processed_events").fetchall()
    assert processed == [(UUID(event["event_id"]),)]
    assert trip_store.trip(trip_id)["payload"] == event["data"]


def test_fr_occ_03_core_capacity_update_reaches_occupancy(
    database_factory, database, app, headers, trip_store, event_consumer, broker_url,
):
    core_db = database_factory("core")
    with core_db.connect_owner() as owner:
        seeded = seed_trip(
            owner,
            service_day=date(2026, 12, 8),
            stop_times=[("13:00", "2026-12-08T13:00:00Z"), ("13:20", "2026-12-08T13:20:00Z")],
            capacity=4,
            updated_at=START.isoformat(),
        )
    trip_id = UUID(seeded.trip_id)
    now = START + timedelta(seconds=1)
    clock = FixedClock(now)
    with core_db.connect_app() as connection:
        trips = TripService(
            TripRepository(connection), clock, Outbox(connection),
            audit=AuditLog(connection, TEST_ACTOR),
        )
        old_snapshot = trips.get_trip(trip_id)
        trips.override_capacity(trip_id, 1, "ticketing-capacity-test")

    trip_store.retain_trip(read_model_row(old_snapshot))
    boarding(database, old_snapshot)
    boarding(database, old_snapshot)
    OccupancyProjector(trip_store).project_batch()
    client = app.test_client()
    original = client.get(path(old_snapshot, staff=True), headers=headers).json
    assert [row["capacity"] for row in original] == [4, 4]
    assert client.get(path(old_snapshot)).json["occupancy"] == 2

    publish_pending(outbox_relay(core_db.app_url, broker_url, clock), now)
    with core_db.connect_owner() as owner:
        published = events(owner, "core.trip.updated")
    assert len(published) == 1
    with pika.BlockingConnection(broker_parameters(broker_url)) as broker:
        publisher = EventPublisher(broker)
        publisher.publish(published[0])
        publisher.publish(core_event("core.trip.updated", data=old_snapshot, event_id=uuid4()))
        broker.channel().basic_publish(exchange="", routing_key=QUEUE, body=b"invalid")
        consume_session(broker, event_consumer, Event(), idle_timeout=0.2, stop_when_idle=True)
        dead_letters = broker.channel().queue_declare(queue=f"{QUEUE}.dlq", passive=True)
        assert dead_letters.method.message_count == 1

    occupancy = client.get(path(old_snapshot)).json
    assert (occupancy["capacity"], occupancy["occupancy"], occupancy["available_capacity"]) == (
        1, 1, 0,
    )
    assert client.get(path(old_snapshot, staff=True), headers=headers).json == original
    with database.connect_app() as connection:
        assert connection.execute("SELECT COUNT(*) FROM processed_events").fetchone() == (2,)
