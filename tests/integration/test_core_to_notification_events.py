"""Core's publisher reaches notification's worker through the declarative broker topology
(NFR-COM-02, NFR-TST-04; TD-009 of add-core-event-consumer, TD-001 of accept-network-events-v2,
TD-001 of migrate-declarative-broker-topology, TD-001 of accept-schedule-events-v2)."""

import json
import logging
import uuid
from datetime import datetime, timezone
from functools import partial
from pathlib import Path

import pika
import pytest

from core.messaging import EventPublisher
from notification.worker import Worker, broker_parameters, handle_event
from platform_common.events import event_envelope
from testsupport.core_events import body, core_event

pytestmark = pytest.mark.integration
DEFINITIONS = Path(__file__).resolve().parents[2] / "infra" / "rabbitmq" / "definitions.json"
NOTIFICATION_QUEUE = "notification.core-events.v1"
NOTIFICATION_DEAD_LETTER_QUEUE = f"{NOTIFICATION_QUEUE}.dlq"


def definitions() -> dict:
    return json.loads(DEFINITIONS.read_text(encoding="utf-8"))


def bound_queues() -> set[str]:
    """Queues that RabbitMQ's declarative definitions bind to core's exchange."""
    return {
        binding["destination"]
        for binding in definitions()["bindings"]
        if binding["source"] == EventPublisher.exchange
        and binding["destination_type"] == "queue"
    }


def purge(url: str) -> None:
    """Empty every queue of the definitions, retry and dead-letter queues included. They are not
    deleted: the topology belongs to the broker's definitions, loaded before the tests, and core
    no longer declares it."""
    connection = pika.BlockingConnection(pika.URLParameters(url))
    channel = connection.channel()
    for queue in definitions()["queues"]:
        channel.queue_purge(queue=queue["name"])
    connection.close()


@pytest.fixture
def broker_url(rabbitmq_url):
    purge(rabbitmq_url)
    yield rabbitmq_url
    purge(rabbitmq_url)


def worker_for(broker_url: str, database, heartbeat) -> Worker:
    return Worker(
        lambda: pika.BlockingConnection(broker_parameters(broker_url)),
        partial(handle_event, database.app_url),
        heartbeat=heartbeat,
        idle_tick=0.2,
        stop_when_idle=True,
    )


def test_nfr_com_02_core_publisher_reaches_notification_worker(
    broker_url, database_factory, tmp_path
):
    database = database_factory("notification")

    def notification_worker() -> Worker:
        return Worker(
            lambda: pika.BlockingConnection(broker_parameters(broker_url)),
            partial(handle_event, database.app_url),
            heartbeat=tmp_path / "alive",
            idle_tick=0.2,
            stop_when_idle=True,
        )

    # Both sides name the same queue: notification from the contracts, the broker from its
    # declarative bindings to core's exchange.
    assert notification_worker().queue == NOTIFICATION_QUEUE
    assert NOTIFICATION_QUEUE in bound_queues()
    # Notification declares the queue the definitions already declared, which must not conflict.
    assert notification_worker().run() == 0

    # Core publishes through the declarative bindings.
    connection = pika.BlockingConnection(pika.URLParameters(broker_url))
    publisher = EventPublisher(connection)
    events = [
        event_envelope(event_type, core_event(event_type)["data"], "core-to-notification", "core")
        for event_type in (
            "core.trip.cancelled",
            "core.disruption.registered",
            "core.account.deleted",
            # Routed to ticketing only.
            "core.trip.scheduled",
        )
    ]
    for event in events:
        publisher.publish(event)
    connection.close()

    assert notification_worker().run() == 0

    with database.connect_owner() as owner:
        processed = {str(row[0]) for row in owner.execute("SELECT event_id FROM processed_events")}
    assert processed == {event["event_id"] for event in events[:3]}


def written_by_core(event_type: str, version: int, minute: int, **data_changes) -> dict:
    """An event as core writes it: core's envelope with the data of the contract's example."""
    data = {**core_event(event_type, version=version)["data"], **data_changes}
    at = datetime(2026, 12, 7, 8, minute, tzinfo=timezone.utc)
    data["updated_at"] = at.isoformat().replace("+00:00", "Z")
    return event_envelope(
        event_type, data, "core-written-event", "core", occurred_at=at, event_version=version
    )


def test_fr_net_06_core_v2_network_events_reach_notification_worker(
    broker_url, database_factory, tmp_path, caplog
):
    database = database_factory("notification")
    assert worker_for(broker_url, database, tmp_path / "alive").run() == 0

    stop_v2 = written_by_core("core.stop.updated", 2, 5)
    stop_id = stop_v2["data"]["stop_id"]
    # A v1 event of the same stop, older than the v2 one, and a v2 line change after both.
    stop_v1 = written_by_core("core.stop.updated", 1, 0, stop_id=stop_id)
    line_v2 = written_by_core("core.line.updated", 2, 10)
    broken = written_by_core("core.line.updated", 2, 12)
    broken["data"]["stops"][0].pop("travel_minutes")

    connection = pika.BlockingConnection(pika.URLParameters(broker_url))
    publisher = EventPublisher(connection)
    for event in (stop_v1, stop_v2, stop_v2):  # the v2 stop change is delivered twice
        publisher.publish(event)
    # Core's publisher refuses a broken event, so this one goes to the exchange directly.
    publisher.channel().basic_publish(
        exchange=EventPublisher.exchange, routing_key=broken["event_type"], body=body(broken)
    )
    publisher.publish(line_v2)
    connection.close()

    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert worker_for(broker_url, database, tmp_path / "alive").run() == 0

    outcomes = [
        record.getMessage() for record in caplog.records if record.getMessage().startswith("core.")
    ]
    assert outcomes == [
        f"core.stop.updated {stop_v1['event_id']}: accepted",
        f"core.stop.updated {stop_v2['event_id']}: accepted",
        f"core.stop.updated {stop_v2['event_id']}: duplicate",
        f"core.line.updated {line_v2['event_id']}: accepted",
    ]
    with database.connect_owner() as owner:
        processed = [str(row[0]) for row in owner.execute("SELECT event_id FROM processed_events")]
        latest = {
            row[0]: (str(row[1]), row[2], str(row[3]))
            for row in owner.execute(
                "SELECT resource_type, resource_id, occurred_at, event_id FROM latest_changes"
            )
        }
    assert sorted(processed) == sorted(e["event_id"] for e in (stop_v1, stop_v2, line_v2))
    assert latest == {
        "stop": (stop_id, datetime(2026, 12, 7, 8, 5, tzinfo=timezone.utc), stop_v2["event_id"]),
        "line": (
            line_v2["data"]["line_id"],
            datetime(2026, 12, 7, 8, 10, tzinfo=timezone.utc),
            line_v2["event_id"],
        ),
    }
    # The broken event left the queue for its dead-letter queue (NFR-SEC-08), not to be retried.
    check = pika.BlockingConnection(pika.URLParameters(broker_url))
    channel = check.channel()
    waiting = channel.queue_declare(queue=NOTIFICATION_QUEUE, passive=True)
    dead = channel.queue_declare(queue=NOTIFICATION_DEAD_LETTER_QUEUE, passive=True)
    check.close()
    assert (waiting.method.message_count, dead.method.message_count) == (0, 1)


def test_fr_net_06_core_v2_schedule_events_reach_notification_worker(
    broker_url, database_factory, tmp_path, caplog
):
    database = database_factory("notification")
    assert worker_for(broker_url, database, tmp_path / "alive").run() == 0

    published = written_by_core("core.schedule.published", 2, 5)
    schedule_id = published["data"]["schedule_id"]
    # A v1 event of the same schedule, older than the v2 one, and a v2 change of another schedule.
    withdrawn_v1 = written_by_core("core.schedule.withdrawn", 1, 0, schedule_id=schedule_id)
    other = written_by_core("core.schedule.published", 2, 10, schedule_id=str(uuid.uuid4()))
    broken = written_by_core("core.schedule.published", 2, 12, schedule_id=str(uuid.uuid4()))
    broken["data"].pop("line_id")

    connection = pika.BlockingConnection(pika.URLParameters(broker_url))
    publisher = EventPublisher(connection)
    for event in (withdrawn_v1, published, published):  # the v2 publication is delivered twice
        publisher.publish(event)
    # Core's publisher refuses a broken event, so this one goes to the exchange directly.
    publisher.channel().basic_publish(
        exchange=EventPublisher.exchange, routing_key=broken["event_type"], body=body(broken)
    )
    publisher.publish(other)
    connection.close()

    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert worker_for(broker_url, database, tmp_path / "alive").run() == 0

    outcomes = [
        record.getMessage() for record in caplog.records if record.getMessage().startswith("core.")
    ]
    assert outcomes == [
        f"core.schedule.withdrawn {withdrawn_v1['event_id']}: accepted",
        f"core.schedule.published {published['event_id']}: accepted",
        f"core.schedule.published {published['event_id']}: duplicate",
        f"core.schedule.published {other['event_id']}: accepted",
    ]
    with database.connect_owner() as owner:
        processed = [str(row[0]) for row in owner.execute("SELECT event_id FROM processed_events")]
        latest = {
            (row[0], str(row[1])): (row[2], str(row[3]))
            for row in owner.execute(
                "SELECT resource_type, resource_id, occurred_at, event_id FROM latest_changes"
            )
        }
    assert sorted(processed) == sorted(e["event_id"] for e in (withdrawn_v1, published, other))
    assert latest == {
        ("schedule", schedule_id): (
            datetime(2026, 12, 7, 8, 5, tzinfo=timezone.utc),
            published["event_id"],
        ),
        ("schedule", other["data"]["schedule_id"]): (
            datetime(2026, 12, 7, 8, 10, tzinfo=timezone.utc),
            other["event_id"],
        ),
    }
    # The broken event left the queue for its dead-letter queue (NFR-SEC-08), not to be retried.
    check = pika.BlockingConnection(pika.URLParameters(broker_url))
    channel = check.channel()
    waiting = channel.queue_declare(queue=NOTIFICATION_QUEUE, passive=True)
    dead = channel.queue_declare(queue=NOTIFICATION_DEAD_LETTER_QUEUE, passive=True)
    check.close()
    assert (waiting.method.message_count, dead.method.message_count) == (0, 1)
