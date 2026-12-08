"""Core's publisher reaches notification's worker through the declarative broker topology
(NFR-COM-02, NFR-TST-04; TD-009 of add-core-event-consumer, TD-001 of
migrate-declarative-broker-topology)."""

import json
from functools import partial
from pathlib import Path

import pika
import pytest

from core.messaging import EventPublisher
from notification.worker import Worker, broker_parameters, handle_event
from platform_common.events import event_envelope
from testsupport.core_events import core_event

pytestmark = pytest.mark.integration
DEFINITIONS = Path(__file__).resolve().parents[2] / "infra" / "rabbitmq" / "definitions.json"


def bound_queues() -> set[str]:
    """Queues that RabbitMQ's declarative definitions bind to core's exchange."""
    definitions = json.loads(DEFINITIONS.read_text(encoding="utf-8"))
    return {
        binding["destination"]
        for binding in definitions["bindings"]
        if binding["source"] == EventPublisher.exchange
        and binding["destination_type"] == "queue"
    }


def purge(url: str) -> None:
    """Empty the consumer queues. They are not deleted: the topology belongs to the broker's
    definitions, loaded before the tests, and core no longer declares it."""
    connection = pika.BlockingConnection(pika.URLParameters(url))
    channel = connection.channel()
    for queue in bound_queues():
        channel.queue_purge(queue=queue)
    connection.close()


@pytest.fixture
def broker_url(rabbitmq_url):
    purge(rabbitmq_url)
    yield rabbitmq_url
    purge(rabbitmq_url)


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
    assert notification_worker().queue in bound_queues()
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
