"""Per-consumer routing against a real RabbitMQ broker (NFR-COM-02, NFR-COM-03; TD-013)."""

import json
import os
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import pika
import pytest

from core.messaging import (
    CATCH_ALL,
    NOTIFICATION_QUEUE,
    QUEUE_BINDINGS,
    TICKETING_QUEUE,
    EventPublisher,
)
from platform_common.events import event_envelope, serialize_event
from testsupport import contracts

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[3]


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
        queues = [
            primary_queue + suffix
            for primary_queue in QUEUE_BINDINGS
            for suffix in ("", ".retry", ".dlq")
        ]
        exchanges = {EventPublisher.exchange}
        for primary_queue in QUEUE_BINDINGS:
            consumer = primary_queue.split(".", 1)[0]
            exchanges.update((f"{consumer}.retry", f"{consumer}.dead-letter"))
        deletions = [
            lambda channel, queue=queue: channel.queue_delete(queue=queue)
            for queue in queues
        ]
        deletions.extend(
            lambda channel, exchange=exchange: channel.exchange_delete(exchange=exchange)
            for exchange in exchanges
        )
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


def test_nfr_com_02_stale_catchall_binding_is_removed(connections):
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


def test_nfr_rel_02_rejected_delivery_reaches_consumer_dlq(connections):
    published = event("core.trip.scheduled")
    EventPublisher(connections()).publish(published)

    consumer = connections()
    channel = consumer.channel()
    method, _, body = channel.basic_get(queue=TICKETING_QUEUE, auto_ack=False)
    assert method is not None
    assert json.loads(body)["event_id"] == published["event_id"]
    channel.basic_reject(method.delivery_tag, requeue=False)

    dead_letter_queue = f"{TICKETING_QUEUE}.dlq"
    method = None
    body = None
    for _ in range(10):
        method, _, body = channel.basic_get(queue=dead_letter_queue, auto_ack=True)
        if method is not None:
            break
    assert method is not None
    assert json.loads(body)["event_id"] == published["event_id"]
    assert channel.queue_declare(queue=NOTIFICATION_QUEUE, passive=True).method.message_count == 0
    assert (
        channel.queue_declare(
            queue=f"{NOTIFICATION_QUEUE}.dlq",
            passive=True,
        ).method.message_count
        == 0
    )


def test_nfr_dep_03_incompatible_legacy_queue_fails_without_data_loss(connections):
    legacy = connections().channel()
    legacy.exchange_declare(exchange="ticketing.retry", exchange_type="fanout", durable=True)
    legacy.queue_declare(
        queue=TICKETING_QUEUE,
        durable=True,
        arguments={"x-dead-letter-exchange": "ticketing.retry"},
    )
    published = event("core.trip.scheduled")
    legacy.basic_publish(
        exchange="",
        routing_key=TICKETING_QUEUE,
        body=json.dumps(published).encode("utf-8"),
        properties=pika.BasicProperties(delivery_mode=2),
    )

    publisher = EventPublisher(connections())
    with pytest.raises(RuntimeError, match="incompatible with Core's topology"):
        publisher.declare_topology()

    state = legacy.queue_declare(queue=TICKETING_QUEUE, passive=True).method
    assert state.message_count == 1
    assert publisher._channel is None


def test_nfr_rel_02_persistent_event_survives_broker_restart(broker_url, connections):
    project = os.getenv("RABBITMQ_TEST_COMPOSE_PROJECT")
    if not project:
        pytest.skip("RABBITMQ_TEST_COMPOSE_PROJECT must name the dedicated test broker project")

    broker = urlsplit(broker_url)
    management = urlsplit(os.getenv("RABBITMQ_MANAGEMENT_URL", ""))
    if (
        broker.hostname not in {"localhost", "127.0.0.1"}
        or broker.port != 5673
        or os.getenv("RABBITMQ_URL") != broker_url
        or management.hostname not in {"localhost", "127.0.0.1"}
        or management.port != 15673
        or management.path != "/api"
    ):
        pytest.fail(
            "The opt-in restart test requires the dedicated Compose broker at "
            "127.0.0.1:5673 and its Management API at 127.0.0.1:15673."
        )

    published = event("core.trip.cancelled")
    publisher_connection = connections()
    EventPublisher(publisher_connection).publish(published)
    publisher_connection.close()

    compose = [
        "docker",
        "compose",
        "--env-file",
        str(ROOT / ".env.example"),
        "-f",
        str(ROOT / "docker-compose.yml"),
        "-f",
        str(ROOT / "docker-compose.integration.yml"),
        "-p",
        project,
    ]
    subprocess.run(compose + ["restart", "rabbitmq"], cwd=ROOT, check=True)
    subprocess.run(
        compose + ["up", "--detach", "--wait", "--wait-timeout", "90", "rabbitmq"],
        cwd=ROOT,
        check=True,
    )

    consumer = connections()
    channel = consumer.channel()
    for exchange, exchange_type in (
        (EventPublisher.exchange, "topic"),
        ("ticketing.retry", "fanout"),
        ("ticketing.dead-letter", "fanout"),
        ("notification.retry", "fanout"),
        ("notification.dead-letter", "fanout"),
    ):
        channel.exchange_declare(
            exchange=exchange,
            exchange_type=exchange_type,
            durable=True,
            passive=True,
        )
    for queue in QUEUE_BINDINGS:
        for suffix in ("", ".retry", ".dlq"):
            channel.queue_declare(queue=f"{queue}{suffix}", durable=True, passive=True)

    for queue in (TICKETING_QUEUE, NOTIFICATION_QUEUE):
        assert [message["event_id"] for message in received(consumer, queue)] == [
            published["event_id"]
        ]

    routed_after_restart = event("core.trip.cancelled")
    channel.confirm_delivery()
    channel.basic_publish(
        exchange=EventPublisher.exchange,
        routing_key=routed_after_restart["event_type"],
        body=serialize_event(routed_after_restart),
        properties=pika.BasicProperties(
            content_type="application/json",
            delivery_mode=2,
            message_id=routed_after_restart["event_id"],
        ),
        mandatory=True,
    )
    for queue in (TICKETING_QUEUE, NOTIFICATION_QUEUE):
        assert [message["event_id"] for message in received(consumer, queue)] == [
            routed_after_restart["event_id"]
        ]
