"""Per-consumer routing against a real RabbitMQ broker (NFR-COM-02, NFR-COM-03; TD-013)."""

import json

import pika
import pytest

from core.messaging import (
    CATCH_ALL,
    NOTIFICATION_QUEUE,
    QUEUE_BINDINGS,
    TICKETING_QUEUE,
    EventPublisher,
)
from platform_common.events import event_envelope
from testsupport import contracts

pytestmark = pytest.mark.integration


def example_data(event_type: str) -> dict:
    document = contracts.load(contracts.CONTRACTS / "events" / f"{event_type}-v1.schema.json")
    return document["examples"][0]["data"]


def event(event_type: str) -> dict:
    return event_envelope(event_type, example_data(event_type), "routing-test", producer="core")


@pytest.fixture
def broker_url(rabbitmq_url):
    """A broker without core's exchange and queues, before and after each test."""

    def reset() -> None:
        connection = pika.BlockingConnection(pika.URLParameters(rabbitmq_url))
        deletions = [lambda channel, queue=queue: channel.queue_delete(queue=queue)
                     for queue in QUEUE_BINDINGS]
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

    reset()
    connection = pika.BlockingConnection(pika.URLParameters(rabbitmq_url))
    try:
        EventPublisher(connection).declare_topology()
    finally:
        connection.close()
    yield rabbitmq_url
    reset()


@pytest.fixture
def connections(broker_url):
    opened = []

    def open_connection() -> pika.BlockingConnection:
        connection = pika.BlockingConnection(pika.URLParameters(broker_url))
        opened.append(connection)
        return connection

    yield open_connection
    for connection in opened:
        if connection.is_open:
            connection.close()


def received(connection: pika.BlockingConnection, queue: str) -> list[dict]:
    channel = connection.channel()
    messages = []
    while True:
        method, _, body = channel.basic_get(queue=queue, auto_ack=True)
        if method is None:
            return messages
        messages.append(json.loads(body))


def test_nfr_com_02_trip_scheduled_routed_to_ticketing_only(connections):
    published = event("core.trip.scheduled")
    EventPublisher(connections()).publish(published)

    consumer = connections()
    assert [message["event_id"] for message in received(consumer, TICKETING_QUEUE)] == [
        published["event_id"]
    ]
    assert received(consumer, NOTIFICATION_QUEUE) == []


def test_nfr_com_02_trip_cancelled_routed_to_both_consumers(connections):
    published = event("core.trip.cancelled")
    EventPublisher(connections()).publish(published)

    consumer = connections()
    for queue in (TICKETING_QUEUE, NOTIFICATION_QUEUE):
        assert [message["event_id"] for message in received(consumer, queue)] == [
            published["event_id"]
        ], queue


def test_nfr_com_02_disruption_routed_to_notification_only(connections):
    published = event("core.disruption.registered")
    EventPublisher(connections()).publish(published)

    consumer = connections()
    assert [message["event_id"] for message in received(consumer, NOTIFICATION_QUEUE)] == [
        published["event_id"]
    ]
    assert received(consumer, TICKETING_QUEUE) == []


def test_nfr_com_02_event_waits_in_queue_while_consumer_down(connections):
    publisher_connection = connections()
    published = event("core.disruption.registered")
    EventPublisher(publisher_connection).publish(published)
    publisher_connection.close()

    # The consumer starts only now; the durable queue has kept the persistent message.
    consumer = connections()
    channel = consumer.channel()
    waiting = channel.queue_declare(queue=NOTIFICATION_QUEUE, durable=True, passive=True)
    assert waiting.method.message_count == 1
    method, properties, body = channel.basic_get(queue=NOTIFICATION_QUEUE, auto_ack=True)
    assert method is not None
    assert properties.delivery_mode == 2
    assert json.loads(body)["event_id"] == published["event_id"]


def test_nfr_com_02_catch_all_binding_removed_and_redeclare_idempotent(connections):
    # Topology as an earlier release left it: both queues bound with the catch-all key.
    legacy = connections().channel()
    legacy.exchange_declare(exchange=EventPublisher.exchange, exchange_type="topic", durable=True)
    for queue in QUEUE_BINDINGS:
        legacy.queue_declare(queue=queue, durable=True)
        legacy.queue_bind(queue=queue, exchange=EventPublisher.exchange, routing_key=CATCH_ALL)

    publisher = EventPublisher(connections())
    publisher.declare_topology()
    publisher.publish(event("core.trip.scheduled"))

    consumer = connections()
    assert len(received(consumer, TICKETING_QUEUE)) == 1
    assert received(consumer, NOTIFICATION_QUEUE) == []

    again = EventPublisher(connections())
    again.declare_topology()
    again.declare_topology()
    again.publish(event("core.disruption.registered"))
    again.publish(event("core.trip.scheduled"))

    assert len(received(consumer, NOTIFICATION_QUEUE)) == 1
    assert len(received(consumer, TICKETING_QUEUE)) == 1
