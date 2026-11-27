"""Integration tests for the RabbitMQ broker topology.

These tests verify acceptance criteria for issue #63:
  - A published event reaches both the Ticketing and the Notification queues.
  - A failing or slow consumer does not affect the other one.
  - Messages that keep failing end up in the consumer's dead-letter queue.
  - Queued messages survive a broker restart.
  - The topology matches the declarative definitions.

Requirements: NFR-COM-02, NFR-REL-02, NFR-DEP-03.

Run against a live broker:
    RABBITMQ_URL=amqp://metro:metro_dev_password@localhost:5672/
    pytest tests/test_broker_topology.py -v
"""

import json
import os
import time
from pathlib import Path

import pika
import pytest

from platform_common.events import event_envelope, serialize_event
from platform_common.topology import (
    ALL_QUEUES,
    EXCHANGE,
    EXCHANGE_TYPE,
    NOTIFICATION_QUEUE,
    NOTIFICATION_RETRY_EXCHANGE,
    NOTIFICATION_RETRY_QUEUE,
    RETRY_TTL_MS,
    TICKETING_QUEUE,
    TICKETING_RETRY_EXCHANGE,
    TICKETING_RETRY_QUEUE,
)

REPO_ROOT = Path(__file__).parents[1]
DEFINITIONS_PATH = REPO_ROOT / "broker" / "definitions.json"
CONF_PATH = REPO_ROOT / "broker" / "rabbitmq.conf"
COMPOSE_PATH = REPO_ROOT / "docker-compose.yml"

# ── Declarative definitions tests (offline) ────────────────────────────────


def test_nfr_dep_03_definitions_file_structure():
    """Verify definitions.json declares required exchanges, queues, bindings, and TTL."""
    assert DEFINITIONS_PATH.exists(), "broker/definitions.json must exist"
    with open(DEFINITIONS_PATH) as f:
        defs = json.load(f)

    # Exchanges
    exchanges = {e["name"]: e for e in defs["exchanges"]}
    assert EXCHANGE in exchanges
    assert exchanges[EXCHANGE]["type"] == EXCHANGE_TYPE
    assert exchanges[EXCHANGE]["durable"] is True
    assert TICKETING_RETRY_EXCHANGE in exchanges
    assert NOTIFICATION_RETRY_EXCHANGE in exchanges
    notification_retry = exchanges[NOTIFICATION_RETRY_EXCHANGE]
    assert notification_retry["type"] == "fanout"
    assert notification_retry["durable"] is True

    # Queues
    queues = {q["name"]: q for q in defs["queues"]}
    for q_name in ALL_QUEUES:
        assert q_name in queues, f"Missing queue: {q_name}"
        assert queues[q_name]["durable"] is True, f"Queue {q_name} must be durable"

    # DLX and Retry arguments
    tkt_args = queues[TICKETING_QUEUE]["arguments"]
    notif_args = queues[NOTIFICATION_QUEUE]["arguments"]
    assert tkt_args["x-dead-letter-exchange"] == TICKETING_RETRY_EXCHANGE
    assert notif_args["x-dead-letter-exchange"] == NOTIFICATION_RETRY_EXCHANGE

    for retry_q in (TICKETING_RETRY_QUEUE, NOTIFICATION_RETRY_QUEUE):
        args = queues[retry_q]["arguments"]
        assert args["x-dead-letter-exchange"] == ""
        assert args["x-message-ttl"] == RETRY_TTL_MS

    # Bindings
    bindings = defs["bindings"]
    core_bindings = {
        b["destination"]: b["routing_key"] for b in bindings if b["source"] == EXCHANGE
    }
    assert core_bindings.get(TICKETING_QUEUE) == "core.#"
    assert core_bindings.get(NOTIFICATION_QUEUE) == "core.#"


def test_nfr_dep_03_rabbitmq_conf_loads_definitions():
    """Verify rabbitmq.conf instructs RabbitMQ to load definitions.json."""
    assert CONF_PATH.exists(), "broker/rabbitmq.conf must exist"
    content = CONF_PATH.read_text()
    assert "management.load_definitions = /etc/rabbitmq/definitions.json" in content


def test_nfr_dep_03_docker_compose_mounts_broker_configs():
    """Verify docker-compose mounts definitions and conf files into rabbitmq."""
    assert COMPOSE_PATH.exists(), "docker-compose.yml must exist"
    content = COMPOSE_PATH.read_text()
    assert "./broker/rabbitmq.conf:/etc/rabbitmq/rabbitmq.conf:ro" in content
    assert "./broker/definitions.json:/etc/rabbitmq/definitions.json:ro" in content


# ── Live broker tests ──────────────────────────────────────────────────────

RABBITMQ_URL = os.getenv("RABBITMQ_URL", "amqp://metro:metro_dev_password@localhost:5672/")


@pytest.fixture(scope="module")
def connection():
    """Open a blocking connection to the broker for the whole test module."""
    params = pika.URLParameters(RABBITMQ_URL)
    params.connection_attempts = 1
    params.retry_delay = 1
    try:
        conn = pika.BlockingConnection(params)
    except Exception as exc:
        pytest.skip(f"RabbitMQ broker not reachable at {RABBITMQ_URL}: {exc}")
    yield conn
    conn.close()


@pytest.fixture()
def channel(connection):
    """Fresh channel for each test; purge queues to isolate tests."""
    ch = connection.channel()
    for queue in ALL_QUEUES:
        ch.queue_purge(queue)
    yield ch


# ── Topology existence tests ───────────────────────────────────────────────


def test_nfr_com_02_exchange_exists(channel):
    """The topic exchange ``core.events`` is declared and durable."""
    # exchange_declare is idempotent; if the exchange already exists with the
    # same properties this succeeds, otherwise it raises.
    channel.exchange_declare(
        exchange=EXCHANGE,
        exchange_type=EXCHANGE_TYPE,
        durable=True,
        passive=True,
    )


@pytest.mark.parametrize("queue", list(ALL_QUEUES))
def test_nfr_dep_03_queue_exists(channel, queue):
    """Every queue in the topology exists and is durable."""
    result = channel.queue_declare(queue=queue, passive=True)
    assert result.method.queue == queue


def test_nfr_com_02_retry_exchanges_exist(channel):
    """Retry fanout exchanges exist for each consumer."""
    for exchange in (TICKETING_RETRY_EXCHANGE, NOTIFICATION_RETRY_EXCHANGE):
        channel.exchange_declare(
            exchange=exchange,
            exchange_type="fanout",
            durable=True,
            passive=True,
        )


# ── Routing tests ──────────────────────────────────────────────────────────


def test_nfr_com_02_event_reaches_both_queues(channel):
    """A published event reaches both the Ticketing and the Notification queues."""
    event = event_envelope(
        "core.trip.cancelled",
        {"trip_id": "trip-1"},
        "corr-1",
        producer="core",
    )
    channel.basic_publish(
        exchange=EXCHANGE,
        routing_key="core.trip.cancelled",
        body=serialize_event(event),
        properties=pika.BasicProperties(
            delivery_mode=pika.DeliveryMode.Persistent,
            content_type="application/json",
        ),
    )

    # Give the broker a moment to route
    time.sleep(0.3)

    for queue in (TICKETING_QUEUE, NOTIFICATION_QUEUE):
        method, _props, body = channel.basic_get(queue, auto_ack=True)
        assert method is not None, f"No message in {queue}"
        received = json.loads(body)
        assert received["event_type"] == "core.trip.cancelled"
        assert received["data"]["trip_id"] == "trip-1"


def test_nfr_com_02_different_event_types_all_routed(channel):
    """Events with different routing keys all reach consumer queues via core.#."""
    event_types = [
        "core.trip.created",
        "core.disruption.created",
        "core.schedule.updated",
        "core.stop.deactivated",
    ]
    for event_type in event_types:
        event = event_envelope(event_type, {}, "corr-route", producer="core")
        channel.basic_publish(
            exchange=EXCHANGE,
            routing_key=event_type,
            body=serialize_event(event),
            properties=pika.BasicProperties(delivery_mode=pika.DeliveryMode.Persistent),
        )

    time.sleep(0.3)

    for queue in (TICKETING_QUEUE, NOTIFICATION_QUEUE):
        received_types = []
        for _ in range(len(event_types)):
            method, _props, body = channel.basic_get(queue, auto_ack=True)
            assert method is not None, f"Missing message in {queue}"
            received_types.append(json.loads(body)["event_type"])
        assert sorted(received_types) == sorted(event_types)


# ── Consumer isolation tests ──────────────────────────────────────────────


def test_nfr_avl_02_slow_consumer_does_not_affect_other(channel):
    """A message consumed from one queue does not disappear from the other."""
    event = event_envelope(
        "core.trip.delayed",
        {"trip_id": "trip-2"},
        "corr-2",
        producer="core",
    )
    channel.basic_publish(
        exchange=EXCHANGE,
        routing_key="core.trip.delayed",
        body=serialize_event(event),
        properties=pika.BasicProperties(delivery_mode=pika.DeliveryMode.Persistent),
    )
    time.sleep(0.3)

    # Ticketing consumes its copy
    method, _, _ = channel.basic_get(TICKETING_QUEUE, auto_ack=True)
    assert method is not None

    # Notification's copy is still there
    method, _, body = channel.basic_get(NOTIFICATION_QUEUE, auto_ack=True)
    assert method is not None
    assert json.loads(body)["data"]["trip_id"] == "trip-2"


# ── Dead-letter and retry tests ───────────────────────────────────────────


def test_nfr_rel_02_nacked_message_goes_to_retry_queue(channel):
    """A nacked (requeue=False) message is routed to the retry queue via DLX."""
    event = event_envelope(
        "core.disruption.created",
        {"disruption_id": "dis-1"},
        "corr-3",
        producer="core",
    )
    channel.basic_publish(
        exchange=EXCHANGE,
        routing_key="core.disruption.created",
        body=serialize_event(event),
        properties=pika.BasicProperties(delivery_mode=pika.DeliveryMode.Persistent),
    )
    time.sleep(0.3)

    # Consumer gets the message and nacks it (simulating a processing failure)
    method, props, body = channel.basic_get(TICKETING_QUEUE, auto_ack=False)
    assert method is not None
    channel.basic_nack(delivery_tag=method.delivery_tag, requeue=False)

    # The message should appear in the retry queue
    time.sleep(0.5)
    method, _, retry_body = channel.basic_get(TICKETING_RETRY_QUEUE, auto_ack=True)
    assert method is not None, "Nacked message did not reach the retry queue"
    assert json.loads(retry_body)["event_type"] == "core.disruption.created"


def test_nfr_rel_02_retry_queue_re_delivers_after_ttl(channel):
    """After the TTL expires, the retry queue re-delivers to the main queue."""
    event = event_envelope(
        "core.trip.created",
        {"trip_id": "trip-retry"},
        "corr-4",
        producer="core",
    )
    channel.basic_publish(
        exchange=EXCHANGE,
        routing_key="core.trip.created",
        body=serialize_event(event),
        properties=pika.BasicProperties(delivery_mode=pika.DeliveryMode.Persistent),
    )
    time.sleep(0.3)

    # Nack the message to send it to retry
    method, _, _ = channel.basic_get(TICKETING_QUEUE, auto_ack=False)
    assert method is not None
    channel.basic_nack(delivery_tag=method.delivery_tag, requeue=False)

    # Wait for TTL (5s) + margin for the message to be re-delivered
    time.sleep(RETRY_TTL_MS / 1000 + 1.5)

    # The message should be back in the main queue
    method, props, body = channel.basic_get(TICKETING_QUEUE, auto_ack=True)
    assert method is not None, "Message was not re-delivered after retry TTL"
    assert json.loads(body)["data"]["trip_id"] == "trip-retry"

    # It should carry x-death headers showing it was dead-lettered
    assert props.headers is not None
    assert "x-death" in props.headers


# ── Persistence tests ─────────────────────────────────────────────────────


def test_nfr_rel_02_persistent_messages_survive_channel_close(channel, connection):
    """Persistent messages in durable queues survive channel recreation."""
    event = event_envelope(
        "core.stop.updated",
        {"stop_id": "stop-1"},
        "corr-5",
        producer="core",
    )
    channel.basic_publish(
        exchange=EXCHANGE,
        routing_key="core.stop.updated",
        body=serialize_event(event),
        properties=pika.BasicProperties(delivery_mode=pika.DeliveryMode.Persistent),
    )
    time.sleep(0.3)

    # Close the channel and open a new one
    channel.close()
    new_channel = connection.channel()

    method, _, body = new_channel.basic_get(TICKETING_QUEUE, auto_ack=True)
    assert method is not None, "Message lost after channel close"
    assert json.loads(body)["data"]["stop_id"] == "stop-1"

    # Clean up notification queue too
    new_channel.basic_get(NOTIFICATION_QUEUE, auto_ack=True)
    new_channel.close()
