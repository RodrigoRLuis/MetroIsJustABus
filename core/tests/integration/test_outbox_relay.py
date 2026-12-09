"""Core's outbox relay against real PostgreSQL and RabbitMQ (add-event-publishing TD-002, TD-009;
the publish rules of add-event-delivery-retries TD-002, TD-003, TD-007).

Requirements: NFR-REL-02, NFR-DAT-03, NFR-COM-06, FR-DIS-06, NFR-AVL-02.
"""

import json
import logging
import threading
import uuid
from datetime import datetime, timedelta, timezone

import pika
import pytest

from core.app import create_app
from core.messaging import EventPublisher
from core.outbox import Outbox
from core.relay import PublishFailed
from core.worker import Worker
from testsupport.clock import FixedClock
from testsupport.core_events import core_event
from testsupport.worker import drive, outbox_relay, publish_pending

pytestmark = pytest.mark.integration


@pytest.fixture
def core_db(database_factory):
    return database_factory("core")


def append(core_db, *events) -> None:
    with core_db.connect_app() as connection:
        outbox = Outbox(connection)
        for event in events:
            outbox.append(event)


def test_nfr_dat_03_outbox_claimed_in_instant_order_across_clock_change(core_db):
    # 01:30+01:00 is 00:30Z and 01:10+00:00 is 01:10Z: local time says the opposite order.
    later = core_event("core.trip.delayed", occurred_at="2026-10-25T01:10:00+00:00")
    earlier = core_event("core.trip.cancelled", occurred_at="2026-10-25T01:30:00+01:00")
    append(core_db, later, earlier)

    claimed = []
    with core_db.connect_app() as connection:
        outbox = Outbox(connection)
        for _ in range(2):
            event = outbox.claim_next()
            claimed.append(event)
            outbox.mark_published(event["event_id"], datetime(2026, 10, 25, 2, tzinfo=timezone.utc))
        assert outbox.claim_next() is None

    assert [event["event_id"] for event in claimed] == [earlier["event_id"], later["event_id"]]
    assert claimed[0]["occurred_at"] == "2026-10-25T00:30:00+00:00"
    # The claimed event is the stored one, so it still passes its contract.
    assert claimed[0]["data"] == earlier["data"]


def test_nfr_rel_02_locked_row_skipped_by_second_claim(core_db):
    first = core_event("core.trip.delayed", occurred_at="2026-12-08T10:00:00Z")
    second = core_event("core.trip.delayed", occurred_at="2026-12-08T10:01:00Z")
    append(core_db, first, second)

    with core_db.connect_app() as one, core_db.connect_app() as two:
        held = Outbox(one).claim_next()
        # The first transaction still holds its row: the second relay takes the next one.
        taken = Outbox(two).claim_next()
        assert held["event_id"] == first["event_id"]
        assert taken["event_id"] == second["event_id"]
        one.rollback()
        # Released by the rollback, unpublished: it is claimable again.
        assert Outbox(one).claim_next()["event_id"] == first["event_id"]


def test_nfr_obs_01_oldest_pending_read_without_lock(core_db):
    first = core_event("core.trip.delayed", occurred_at="2026-12-08T10:00:00Z")
    second = core_event("core.trip.delayed", occurred_at="2026-12-08T10:01:00Z")
    append(core_db, second, first)

    with core_db.connect_app() as one, core_db.connect_app() as two:
        held = Outbox(one).claim_next()
        # The lag check sees the oldest pending event even while a relay holds it.
        oldest = Outbox(two).oldest_pending()

    assert held["event_id"] == oldest["event_id"] == first["event_id"]
    assert oldest["correlation_id"] == first["correlation_id"]
    assert oldest["occurred_at"] == datetime(2026, 12, 8, 10, tzinfo=timezone.utc)


def instant(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def pending_ids(core_db) -> list[str]:
    with core_db.connect_owner() as connection:
        rows = connection.execute(
            "SELECT event_id FROM outbox_events WHERE published_at IS NULL ORDER BY occurred_at"
        ).fetchall()
    return [str(row[0]) for row in rows]


def published_at(core_db, event_id: str) -> datetime | None:
    with core_db.connect_owner() as connection:
        return connection.execute(
            "SELECT published_at FROM outbox_events WHERE event_id = %s", (event_id,)
        ).fetchone()[0]



# --- The relay against the real broker ------------------------------------------------------

NOTIFICATION_QUEUE = "notification.core-events.v1"
TICKETING_QUEUE = "ticketing.core-events.v1"
ALL_QUEUES = tuple(
    primary + suffix
    for primary in (TICKETING_QUEUE, NOTIFICATION_QUEUE)
    for suffix in ("", ".retry", ".dlq")
)
PUBLISHED_AT = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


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


def relay_for(core_db, broker_url: str, clock=lambda: PUBLISHED_AT):
    """The relay as the worker's main builds it, with the app role."""
    return outbox_relay(core_db.app_url, broker_url, clock)


def publish(core_db, broker_url: str) -> None:
    publish_pending(relay_for(core_db, broker_url), PUBLISHED_AT)


def queued(broker_url: str, queue: str) -> list[tuple]:
    """Every message in the queue as (properties, event), consumed."""
    connection = pika.BlockingConnection(pika.URLParameters(broker_url))
    channel = connection.channel()
    messages = []
    while True:
        method, properties, body = channel.basic_get(queue=queue, auto_ack=True)
        if method is None:
            break
        messages.append((properties, json.loads(body)))
    connection.close()
    return messages


def queued_ids(broker_url: str, queue: str) -> list[str]:
    return [event["event_id"] for _, event in queued(broker_url, queue)]


class Unbound:
    """core.trip.scheduled has only the ticketing binding: without it, the broker returns the
    event as unroutable."""

    def __init__(self, broker_url: str):
        self.connection = pika.BlockingConnection(pika.URLParameters(broker_url))
        self.channel = self.connection.channel()

    binding = {
        "queue": TICKETING_QUEUE,
        "exchange": EventPublisher.exchange,
        "routing_key": "core.trip.scheduled",
    }

    def __enter__(self):
        self.channel.queue_unbind(**self.binding)
        return self

    def __exit__(self, *_):
        self.channel.queue_bind(**self.binding)
        self.connection.close()


def test_fr_dis_06_committed_disruption_published_and_marked(core_db, broker_url):
    disruption = core_event("core.disruption.registered", correlation_id="corr-disruption")
    append(core_db, disruption)

    publish(core_db, broker_url)

    [(properties, delivered)] = queued(broker_url, NOTIFICATION_QUEUE)
    # The outbox stores occurred_at as TIMESTAMPTZ, so the published event writes it as +00:00
    # whatever offset notation the original used; consumers compare instants (NFR-REL-06).
    assert instant(delivered.pop("occurred_at")) == instant(disruption["occurred_at"])
    assert delivered == {key: value for key, value in disruption.items() if key != "occurred_at"}
    assert properties.delivery_mode == 2
    assert properties.message_id == disruption["event_id"]
    assert properties.type == "core.disruption.registered"
    assert queued(broker_url, TICKETING_QUEUE) == []
    assert pending_ids(core_db) == []
    assert published_at(core_db, disruption["event_id"]) == PUBLISHED_AT


def test_nfr_rel_02_rolled_back_change_not_published(core_db, broker_url):
    with core_db.connect_app() as connection:
        Outbox(connection).append(core_event("core.disruption.registered"))
        connection.rollback()

    publish(core_db, broker_url)

    assert queued(broker_url, NOTIFICATION_QUEUE) == []
    assert pending_ids(core_db) == []


def test_nfr_rel_02_unroutable_event_stays_pending(core_db, broker_url, tmp_path, caplog):
    scheduled = core_event("core.trip.scheduled")
    append(core_db, scheduled)
    relay = relay_for(core_db, broker_url)
    worker = Worker([relay], lambda: PUBLISHED_AT, heartbeat_file=tmp_path / "alive")

    with Unbound(broker_url), caplog.at_level(logging.WARNING, logger="core.relay"):
        # The worker's retries after 1, 2, 4 and 8 s: five failed runs.
        drive(worker, PUBLISHED_AT, PUBLISHED_AT + timedelta(seconds=15))
    relay.disconnect()

    assert pending_ids(core_db) == [scheduled["event_id"]]
    failures = [
        record for record in caplog.records
        if record.name == "core.relay" and record.getMessage().startswith("Publishing core.")
    ]
    assert [record.levelname for record in failures] == ["WARNING"] * 4 + ["ERROR"]
    assert "UnroutableError" in failures[-1].getMessage()
    assert scheduled["event_id"] in failures[-1].getMessage()
    assert not worker.healthy()

    # With the binding back, the same row is published on the next run.
    publish(core_db, broker_url)
    assert queued_ids(broker_url, TICKETING_QUEUE) == [scheduled["event_id"]]
    assert pending_ids(core_db) == []


def test_nfr_rel_02_failed_event_holds_back_later_events(core_db, broker_url):
    first = core_event("core.trip.scheduled", occurred_at="2026-12-08T10:00:00Z")
    second = core_event("core.trip.cancelled", occurred_at="2026-12-08T10:05:00Z")
    append(core_db, second, first)

    with Unbound(broker_url):
        with pytest.raises(PublishFailed):
            publish(core_db, broker_url)

    # The broker returned the first; the second was not published before it.
    assert pending_ids(core_db) == [first["event_id"], second["event_id"]]
    assert queued(broker_url, NOTIFICATION_QUEUE) == []
    assert queued(broker_url, TICKETING_QUEUE) == []

    # Once the broker accepts the first, both are published, the first first.
    publish(core_db, broker_url)
    assert queued_ids(broker_url, TICKETING_QUEUE) == [first["event_id"], second["event_id"]]
    assert queued_ids(broker_url, NOTIFICATION_QUEUE) == [second["event_id"]]
    assert pending_ids(core_db) == []


def test_nfr_com_06_two_workers_publish_each_event_once(core_db, broker_url, caplog):
    events = [
        core_event("core.disruption.registered", occurred_at=PUBLISHED_AT - timedelta(seconds=n))
        for n in range(50)
    ]
    append(core_db, *events)
    relays = [relay_for(core_db, broker_url) for _ in range(2)]
    start = threading.Barrier(2)
    errors: list[BaseException] = []

    def run(relay):
        try:
            start.wait()
            publish_pending(relay, PUBLISHED_AT)
        except BaseException as error:  # reported to the test's thread
            errors.append(error)

    with caplog.at_level(logging.INFO, logger="core.relay"):
        threads = [threading.Thread(target=run, args=(relay,)) for relay in relays]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)

    assert errors == []
    assert not any(thread.is_alive() for thread in threads)
    expected = sorted(event["event_id"] for event in events)
    # Each event delivered once, and marked once: one "published" line per event in all.
    assert sorted(queued_ids(broker_url, NOTIFICATION_QUEUE)) == expected
    marked = [
        record.getMessage().split()[1].rstrip(":")
        for record in caplog.records
        if record.name == "core.relay" and record.getMessage().endswith(": published.")
    ]
    assert sorted(marked) == expected
    assert pending_ids(core_db) == []


def test_nfr_rel_02_backlog_published_at_first_start(core_db, broker_url, caplog):
    days_old = [
        core_event("core.disruption.registered", occurred_at=PUBLISHED_AT - timedelta(days=days))
        for days in (2, 5, 3)
    ]
    append(core_db, *days_old)

    with caplog.at_level(logging.INFO, logger="core.relay"):
        publish(core_db, broker_url)

    # However old, every pending row is published, the oldest first, with no manual step.
    oldest_first = sorted(days_old, key=lambda event: event["occurred_at"])
    assert queued_ids(broker_url, NOTIFICATION_QUEUE) == [
        event["event_id"] for event in oldest_first
    ]
    assert pending_ids(core_db) == []
    [lag] = [
        record for record in caplog.records if record.getMessage().startswith("Publishing lags")
    ]
    assert oldest_first[0]["event_id"] in lag.getMessage()


def test_nfr_rel_02_restart_after_confirm_republishes_same_event_id(core_db, broker_url):
    disruption = core_event("core.disruption.registered")
    append(core_db, disruption)

    def stopped_before_mark():
        # The relay reads the clock for the mark, right after the broker confirmed.
        raise SystemExit(143)

    with pytest.raises(SystemExit):
        publish_pending(relay_for(core_db, broker_url, stopped_before_mark), PUBLISHED_AT)
    assert pending_ids(core_db) == [disruption["event_id"]]

    # The restarted worker publishes the same event again, with the same identity.
    publish(core_db, broker_url)

    delivered = queued(broker_url, NOTIFICATION_QUEUE)
    assert [event["event_id"] for _, event in delivered] == [disruption["event_id"]] * 2
    assert [properties.message_id for properties, _ in delivered] == [disruption["event_id"]] * 2
    assert pending_ids(core_db) == []
    assert published_at(core_db, disruption["event_id"]) == PUBLISHED_AT


def test_nfr_avl_02_staff_change_accepted_while_worker_stopped(core_db, signing_keys):
    # No worker runs and no broker URL is configured: the API only writes the outbox.
    app = create_app(database_url=core_db.app_url, clock=FixedClock(PUBLISHED_AT))
    token = app.extensions["core.token_issuer"].issue(uuid.uuid4(), "staff", PUBLISHED_AT)
    client = app.test_client()

    created = client.post(
        "/api/v1/admin/stops",
        json={"name": "Cais do Sodré", "latitude": 38.7057, "longitude": -9.1449},
        headers={"Authorization": f"Bearer {token}"},
    )
    consulted = client.get("/api/v1/trips")

    assert created.status_code == 201, created.get_data(as_text=True)
    assert consulted.status_code == 200
    with core_db.connect_owner() as connection:
        [row] = connection.execute(
            "SELECT event_type, published_at FROM outbox_events"
        ).fetchall()
    assert row == ("core.stop.created", None)
