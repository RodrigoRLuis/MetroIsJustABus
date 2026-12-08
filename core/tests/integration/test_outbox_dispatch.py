"""Core's outbox dispatcher against real PostgreSQL and RabbitMQ (add-event-delivery-retries TD-002,
TD-003, TD-007).

Requirements: NFR-REL-02, NFR-DAT-03, FR-DIS-06, NFR-AVL-02.
"""

import json
import logging
import uuid
from datetime import datetime, timezone
from functools import partial

import pika
import pytest

from core.app import create_app
from core.database import connect
from core.dispatcher import Dispatcher, broker_parameters
from core.messaging import EventPublisher
from core.outbox import Outbox
from testsupport.clock import FixedClock
from testsupport.core_events import core_event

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
        # The first transaction still holds its row: the second dispatcher takes the next one.
        taken = Outbox(two).claim_next()
        assert held["event_id"] == first["event_id"]
        assert taken["event_id"] == second["event_id"]
        one.rollback()
        # Released by the rollback, unpublished: it is claimable again.
        assert Outbox(one).claim_next()["event_id"] == first["event_id"]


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



# --- The dispatcher against the real broker -------------------------------------------------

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


def dispatcher_for(core_db, broker_url: str, tmp_path) -> Dispatcher:
    """The dispatcher as main builds it, with the app role, stopping once the outbox is empty."""
    return Dispatcher(
        partial(connect, core_db.app_url),
        lambda: pika.BlockingConnection(broker_parameters(broker_url)),
        lambda: PUBLISHED_AT,
        sleep=lambda seconds: None,
        heartbeat_file=tmp_path / "alive",
        stop_when_idle=True,
    )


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


def test_fr_dis_06_committed_disruption_published_and_marked(core_db, broker_url, tmp_path):
    disruption = core_event("core.disruption.registered", correlation_id="corr-disruption")
    append(core_db, disruption)

    assert dispatcher_for(core_db, broker_url, tmp_path).run() == 0

    [(properties, delivered)] = queued(broker_url, NOTIFICATION_QUEUE)
    # The outbox stores occurred_at as TIMESTAMPTZ, so the published event writes it as +00:00
    # whatever offset notation the original used; consumers compare instants (NFR-REL-06).
    assert instant(delivered.pop("occurred_at")) == instant(disruption["occurred_at"])
    assert delivered == {key: value for key, value in disruption.items() if key != "occurred_at"}
    assert properties.delivery_mode == 2
    assert properties.message_id == disruption["event_id"]
    assert queued(broker_url, TICKETING_QUEUE) == []
    assert pending_ids(core_db) == []
    assert published_at(core_db, disruption["event_id"]) == PUBLISHED_AT


def test_nfr_rel_02_rolled_back_change_not_published(core_db, broker_url, tmp_path):
    with core_db.connect_app() as connection:
        Outbox(connection).append(core_event("core.disruption.registered"))
        connection.rollback()

    assert dispatcher_for(core_db, broker_url, tmp_path).run() == 0

    assert queued(broker_url, NOTIFICATION_QUEUE) == []
    assert pending_ids(core_db) == []


def test_nfr_rel_02_unroutable_event_stays_pending(core_db, broker_url, tmp_path, caplog):
    # Every catalogued type is bound, so make one unroutable: core.trip.scheduled has only the
    # ticketing binding.
    scheduled = core_event("core.trip.scheduled")
    append(core_db, scheduled)
    connection = pika.BlockingConnection(pika.URLParameters(broker_url))
    channel = connection.channel()
    channel.queue_unbind(
        queue=TICKETING_QUEUE, exchange=EventPublisher.exchange, routing_key="core.trip.scheduled"
    )
    try:
        with caplog.at_level(logging.WARNING, logger="core.dispatcher"):
            assert dispatcher_for(core_db, broker_url, tmp_path).run() == 1
    finally:
        channel.queue_bind(
            queue=TICKETING_QUEUE,
            exchange=EventPublisher.exchange,
            routing_key="core.trip.scheduled",
        )
        connection.close()

    assert pending_ids(core_db) == [scheduled["event_id"]]
    # pika logs the test's own connection close after the dispatcher's last line.
    last = [record for record in caplog.records if record.name == "core.dispatcher"][-1]
    assert last.levelno == logging.ERROR
    assert "UnroutableError" in last.getMessage()
    assert scheduled["event_id"] in last.getMessage()

    # With the binding back, the same row is published on the next run.
    assert dispatcher_for(core_db, broker_url, tmp_path).run() == 0
    assert [event["event_id"] for _, event in queued(broker_url, TICKETING_QUEUE)] == [
        scheduled["event_id"]
    ]
    assert pending_ids(core_db) == []


def test_nfr_avl_02_staff_change_accepted_while_dispatcher_stopped(core_db, signing_keys):
    # No dispatcher runs and no broker URL is configured: the API only writes the outbox. The
    # disruption endpoint does not exist yet (#53), so a staff network change stands for it.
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
