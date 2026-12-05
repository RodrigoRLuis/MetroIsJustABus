import json
import os
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pika
import pytest

from core.messaging import EventPublisher
from platform_common.events import event_envelope, serialize_event

ROOT = Path(__file__).parents[1]
CONSUMER_QUEUES = {
    "ticketing.core-events.v1",
    "notification.core-events.v1",
}
TICKETING_DLQ = "ticketing.core-events.v1.dlq"
NOTIFICATION_DLQ = "notification.core-events.v1.dlq"


def test_nfr_dep_03_broker_definitions_match_current_publisher():
    definitions = json.loads((ROOT / "broker" / "definitions.json").read_text(encoding="utf-8"))
    exchanges = {exchange["name"]: exchange for exchange in definitions["exchanges"]}
    queues = {queue["name"]: queue for queue in definitions["queues"]}
    core_bindings = [
        binding
        for binding in definitions["bindings"]
        if binding["source"] == EventPublisher.exchange
    ]

    assert exchanges[EventPublisher.exchange]["type"] == "topic"
    assert exchanges[EventPublisher.exchange]["durable"] is True
    assert CONSUMER_QUEUES <= queues.keys()
    assert all(queues[name]["durable"] for name in CONSUMER_QUEUES)
    assert {binding["destination"] for binding in core_bindings} == CONSUMER_QUEUES


def test_nfr_dep_03_retry_delay_is_not_fixed_in_broker_definitions():
    definitions = json.loads((ROOT / "broker" / "definitions.json").read_text(encoding="utf-8"))
    retry_queues = [
        queue for queue in definitions["queues"] if queue["name"].endswith(".retry")
    ]

    assert retry_queues
    assert all("x-message-ttl" not in queue["arguments"] for queue in retry_queues)


def test_nfr_com_02_publisher_uses_versioned_exchange_without_declaring_consumer_queues(
    monkeypatch,
):
    channel = Mock()
    connection = Mock()
    connection.channel.return_value = channel
    monkeypatch.setattr(EventPublisher, "_properties", staticmethod(lambda: None))

    EventPublisher(connection).publish({"event_type": "core.trip.changed"})

    channel.exchange_declare.assert_not_called()
    channel.queue_declare.assert_not_called()
    channel.queue_bind.assert_not_called()
    channel.basic_publish.assert_called_once()
    assert channel.basic_publish.call_args.kwargs["exchange"] == "core.events.v1"


@pytest.fixture
def broker_channel():
    url = os.getenv("RABBITMQ_TEST_URL")
    if not url:
        pytest.skip("RABBITMQ_TEST_URL must point to a dedicated RabbitMQ integration broker")

    connection = pika.BlockingConnection(pika.URLParameters(url))
    channel = connection.channel()
    definitions = json.loads((ROOT / "broker" / "definitions.json").read_text(encoding="utf-8"))
    try:
        for queue in definitions["queues"]:
            queue_name = queue["name"]
            queue_state = channel.queue_declare(queue=queue_name, passive=True).method
            assert queue_state.message_count == 0, (
                f"Queue {queue_name!r} is not empty; use a dedicated test broker"
            )
        yield channel
    finally:
        if channel.is_open:
            channel.close()
        if connection.is_open:
            connection.close()


def _new_event():
    return event_envelope(
        "core.trip.changed",
        {"trip_id": "test-trip"},
        "test-correlation",
        producer="core",
    )


def _publish(channel, event):
    channel.confirm_delivery()
    channel.basic_publish(
        exchange=EventPublisher.exchange,
        routing_key=event["event_type"],
        body=serialize_event(event),
        properties=pika.BasicProperties(
            content_type="application/json",
            delivery_mode=2,
            message_id=event["event_id"],
        ),
        mandatory=True,
    )


def _read_event(channel, queue, expected_event_id):
    method, _, body = channel.basic_get(queue=queue, auto_ack=False)
    assert method is not None, f"Expected an event in {queue!r}"
    assert json.loads(body)["event_id"] == expected_event_id
    channel.basic_ack(method.delivery_tag)


def test_nfr_com_02_core_event_fans_out_to_independent_queues(broker_channel):
    event = _new_event()
    _publish(broker_channel, event)

    _read_event(broker_channel, "ticketing.core-events.v1", event["event_id"])
    _read_event(broker_channel, "notification.core-events.v1", event["event_id"])


def test_nfr_com_02_slow_consumer_does_not_block_other_queue(broker_channel):
    event = _new_event()
    _publish(broker_channel, event)

    _read_event(broker_channel, "notification.core-events.v1", event["event_id"])
    ticketing_state = broker_channel.queue_declare(
        queue="ticketing.core-events.v1",
        passive=True,
    ).method
    assert ticketing_state.message_count == 1
    _read_event(broker_channel, "ticketing.core-events.v1", event["event_id"])


def test_nfr_rel_02_terminal_failure_uses_consumer_dead_letter_queue(broker_channel):
    event = _new_event()
    broker_channel.confirm_delivery()
    broker_channel.basic_publish(
        exchange="ticketing.dead-letter",
        routing_key="",
        body=serialize_event(event),
        properties=pika.BasicProperties(
            content_type="application/json",
            delivery_mode=2,
            message_id=event["event_id"],
        ),
        mandatory=True,
    )

    _read_event(broker_channel, TICKETING_DLQ, event["event_id"])
    notification_state = broker_channel.queue_declare(
        queue=NOTIFICATION_DLQ,
        passive=True,
    ).method
    assert notification_state.message_count == 0


def test_nfr_rel_02_persistent_event_survives_broker_restart(broker_channel):
    project = os.getenv("RABBITMQ_TEST_COMPOSE_PROJECT")
    if not project:
        pytest.skip("RABBITMQ_TEST_COMPOSE_PROJECT must name the dedicated test broker project")

    event = _new_event()
    _publish(broker_channel, event)
    broker_channel.close()
    broker_channel.connection.close()

    compose = [
        "docker",
        "compose",
        "--env-file",
        ".env.example",
        "-f",
        "docker-compose.yml",
        "-f",
        "docker-compose.integration.yml",
        "-p",
        project,
    ]
    subprocess.run(compose + ["restart", "rabbitmq"], cwd=ROOT, check=True)
    subprocess.run(
        compose + ["up", "--detach", "--wait", "--wait-timeout", "90", "rabbitmq"],
        cwd=ROOT,
        check=True,
    )

    connection = pika.BlockingConnection(
        pika.URLParameters(os.environ["RABBITMQ_TEST_URL"])
    )
    try:
        channel = connection.channel()
        _read_event(channel, "ticketing.core-events.v1", event["event_id"])
        _read_event(channel, "notification.core-events.v1", event["event_id"])
    finally:
        connection.close()
