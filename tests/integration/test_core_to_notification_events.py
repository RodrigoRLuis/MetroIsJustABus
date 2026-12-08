"""Core's publisher reaches notification's worker through core's real routing (NFR-COM-02,
NFR-TST-04; TD-009 of add-core-event-consumer, TD-001 of accept-network-events-v2)."""

import logging
from datetime import datetime, timezone
from functools import partial

import pika
import pytest

from core.messaging import (
    DEAD_LETTER_SUFFIX,
    NOTIFICATION_QUEUE,
    QUEUE_BINDINGS,
    RETRY_SUFFIX,
    EventPublisher,
)
from notification.worker import Worker, broker_parameters, handle_event
from platform_common.events import event_envelope
from testsupport.core_events import body, core_event

pytestmark = pytest.mark.integration


def reset(url: str) -> None:
    """No core exchange and no consumer queues (nor their retry and dead-letter queues), as on a
    broker where core has never published."""
    connection = pika.BlockingConnection(pika.URLParameters(url))
    deletions = [
        lambda channel, queue=queue: channel.queue_delete(queue=queue)
        for primary in QUEUE_BINDINGS
        for queue in (primary, f"{primary}{RETRY_SUFFIX}", f"{primary}{DEAD_LETTER_SUFFIX}")
    ]
    deletions.append(lambda channel: channel.exchange_delete(exchange=EventPublisher.exchange))
    for delete in deletions:
        # One channel per deletion: a missing queue or exchange may close the channel (404).
        channel = connection.channel()
        try:
            delete(channel)
        except pika.exceptions.ChannelClosedByBroker as error:
            if error.reply_code != 404:
                raise
        if channel.is_open:
            channel.close()
    connection.close()


@pytest.fixture
def broker_url(rabbitmq_url):
    reset(rabbitmq_url)
    yield rabbitmq_url
    reset(rabbitmq_url)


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

    # Both sides name the same queue: notification from the contracts, core from its bindings.
    assert notification_worker().queue == NOTIFICATION_QUEUE
    # Notification starts first and declares the queue core has not declared yet.
    assert notification_worker().run() == 0

    # Core then declares its topology on that queue, which must not conflict, and publishes.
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


def network_event(event_type: str, version: int, minute: int, **data_changes) -> dict:
    """An event as core writes it: core's envelope with the data of the contract's example."""
    data = {**core_event(event_type, version=version)["data"], **data_changes}
    at = datetime(2026, 12, 7, 8, minute, tzinfo=timezone.utc)
    data["updated_at"] = at.isoformat().replace("+00:00", "Z")
    return event_envelope(
        event_type, data, "core-v2-network", "core", occurred_at=at, event_version=version
    )


def test_fr_net_06_core_v2_network_events_reach_notification_worker(
    broker_url, database_factory, tmp_path, caplog
):
    database = database_factory("notification")
    assert worker_for(broker_url, database, tmp_path / "alive").run() == 0

    stop_v2 = network_event("core.stop.updated", 2, 5)
    stop_id = stop_v2["data"]["stop_id"]
    # A v1 event of the same stop, older than the v2 one, and a v2 line change after both.
    stop_v1 = network_event("core.stop.updated", 1, 0, stop_id=stop_id)
    line_v2 = network_event("core.line.updated", 2, 10)
    broken = network_event("core.line.updated", 2, 12)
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
    dead = channel.queue_declare(queue=f"{NOTIFICATION_QUEUE}{DEAD_LETTER_SUFFIX}", passive=True)
    check.close()
    assert (waiting.method.message_count, dead.method.message_count) == (0, 1)
