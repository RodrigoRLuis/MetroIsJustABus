"""Unit tests for the dead-letter replay tool, with a fake channel.

Change: add-broker-observability TD-008.

Requirements: NFR-COM-05, NFR-COM-06, NFR-REL-02.
"""

import json
from types import SimpleNamespace

import pika
import pytest
from pika.exceptions import AMQPConnectionError, ChannelClosedByBroker, NackError, UnroutableError

from platform_common import dlq_replay

DLQ = "notification.core-events.v1.dlq"


def event_body(event_id: str, event_type: str = "core.trip.cancelled") -> bytes:
    return json.dumps(
        {"event_id": event_id, "event_type": event_type, "correlation_id": f"corr-{event_id}"}
    ).encode()


def dead_lettered(event_id: str, retry_count: int | None = 4) -> tuple:
    """The worker's last retry copy as it reaches the DLQ: expiration, retry_count, x-death."""
    headers = {
        "x-death": [{"queue": "notification.core-events.v1", "reason": "rejected", "count": 1}],
        "x-first-death-reason": "rejected",
        "x-first-death-queue": "notification.core-events.v1",
        "x-last-death-reason": "rejected",
        "traceparent": "kept",
    }
    if retry_count is not None:
        headers["retry_count"] = retry_count
    properties = pika.BasicProperties(
        content_type="application/json",
        delivery_mode=2,
        message_id=event_id,
        correlation_id=f"corr-{event_id}",
        expiration="8000",
        headers=headers,
    )
    return properties, event_body(event_id)


class FakeChannel:
    def __init__(self, messages, *, queues=(DLQ,), publish_error=None):
        self.messages = list(messages)
        self.queues = queues
        self.publish_error = publish_error
        self.gets = 0
        self.confirming = False
        self.published = []
        self.acked = []

    def queue_declare(self, queue, passive):
        assert passive is True
        if queue not in self.queues:
            raise ChannelClosedByBroker(404, f"NOT_FOUND - no queue '{queue}'")
        return SimpleNamespace(method=SimpleNamespace(message_count=len(self.messages)))

    def confirm_delivery(self):
        self.confirming = True

    def basic_get(self, queue, auto_ack):
        assert auto_ack is False
        if self.gets >= len(self.messages):
            return None, None, None
        properties, body = self.messages[self.gets]
        self.gets += 1
        return SimpleNamespace(delivery_tag=self.gets), properties, body

    def basic_publish(self, exchange, routing_key, body, properties, mandatory):
        assert self.confirming, "replay must publish with confirms"
        if self.publish_error is not None:
            raise self.publish_error
        self.published.append((exchange, routing_key, body, properties, mandatory))

    def basic_ack(self, delivery_tag):
        self.acked.append(delivery_tag)


def test_nfr_com_05_replay_strips_expiration_and_retry_headers():
    channel = FakeChannel([dead_lettered("e1")])

    assert dlq_replay.run(channel, "notification", replay=True) == 1

    (_, _, body, properties, _) = channel.published[0]
    assert body == event_body("e1")
    assert properties.expiration is None
    assert properties.headers == {"traceparent": "kept"}
    assert properties.message_id == "e1"
    assert properties.correlation_id == "corr-e1"
    assert properties.content_type == "application/json"
    assert properties.delivery_mode == 2


def test_nfr_com_05_replay_uses_default_exchange_to_own_primary_queue():
    channel = FakeChannel([dead_lettered("e1")])

    dlq_replay.run(channel, "notification", replay=True)

    exchange, routing_key, _, _, mandatory = channel.published[0]
    assert (exchange, routing_key, mandatory) == ("", "notification.core-events.v1", True)
    assert channel.acked == [1]


def test_nfr_com_06_list_mode_acks_nothing():
    channel = FakeChannel([dead_lettered("e1"), dead_lettered("e2", retry_count=None)])
    printed = []

    assert dlq_replay.run(channel, "notification", replay=False, out=printed.append) == 0

    assert channel.published == [] and channel.acked == [] and not channel.confirming
    assert [json.loads(line) for line in printed] == [
        {
            "event_id": "e1",
            "event_type": "core.trip.cancelled",
            "correlation_id": "corr-e1",
            "retry_count": 4,
            "dead_letter_reason": "rejected",
        },
        {
            "event_id": "e2",
            "event_type": "core.trip.cancelled",
            "correlation_id": "corr-e2",
            "retry_count": 0,
            "dead_letter_reason": "rejected",
        },
    ]


def test_nfr_com_06_single_event_replay_acks_only_that_event():
    channel = FakeChannel([dead_lettered("e1"), dead_lettered("e2"), dead_lettered("e3")])

    assert dlq_replay.run(channel, "notification", replay=True, event_id="e2") == 1

    assert [published[2] for published in channel.published] == [event_body("e2")]
    assert channel.acked == [2]


@pytest.mark.parametrize(
    "error",
    [NackError([]), UnroutableError([]), AMQPConnectionError("lost before the confirm")],
)
def test_nfr_rel_02_unconfirmed_replay_keeps_dlq_message_and_exits_1(error):
    channel = FakeChannel([dead_lettered("e1")], publish_error=error)

    with pytest.raises(dlq_replay.ReplayError) as raised:
        dlq_replay.run(channel, "notification", replay=True)

    assert raised.value.event_id == "e1"
    assert channel.acked == []


def test_nfr_rel_02_unconfirmed_replay_exit_code_names_event(monkeypatch, capsys):
    monkeypatch.setenv("RABBITMQ_URL", "amqp://user:secret-password@broker:5672/")
    channel = FakeChannel([dead_lettered("e1")], publish_error=NackError([]))
    connection = SimpleNamespace(channel=lambda: channel, close=lambda: None)

    code = dlq_replay.main(["--consumer", "notification", "--replay"], connect=lambda _: connection)

    assert code == 1
    assert "replay of event e1 was not confirmed" in capsys.readouterr().err
    assert channel.acked == []


def test_nfr_rel_02_broker_unreachable_exits_1(monkeypatch, capsys):
    monkeypatch.setenv("RABBITMQ_URL", "amqp://user:secret-password@broker:5672/")

    def unreachable(_url):
        raise AMQPConnectionError("connection refused")

    code = dlq_replay.main(["--consumer", "notification", "--replay"], connect=unreachable)

    assert code == 1
    errors = capsys.readouterr().err
    assert "broker unreachable" in errors
    assert "secret-password" not in errors


@pytest.mark.parametrize("consumer", ["billing", "Notification", "../x"])
def test_nfr_com_05_unknown_consumer_rejected(consumer, monkeypatch):
    monkeypatch.setenv("RABBITMQ_URL", "amqp://broker/")
    channel = FakeChannel([dead_lettered("e1")])
    connection = SimpleNamespace(channel=lambda: channel, close=lambda: None)

    code = dlq_replay.main(["--consumer", consumer, "--replay"], connect=lambda _: connection)

    assert code == 2
    assert channel.published == [] and channel.acked == []


def test_nfr_com_05_reads_at_most_initial_message_count():
    channel = FakeChannel([dead_lettered("e1"), dead_lettered("e2")])
    declare = channel.queue_declare

    def declare_then_grow(queue, passive):
        declared = declare(queue, passive)
        # Messages that arrive while the tool runs are left for the next run.
        channel.messages.append(dead_lettered("late"))
        return declared

    channel.queue_declare = declare_then_grow

    assert dlq_replay.run(channel, "notification", replay=True) == 2
    assert channel.gets == 2


def test_nfr_com_05_event_id_needs_replay():
    with pytest.raises(SystemExit):
        dlq_replay.parse_args(["--consumer", "notification", "--event-id", "e1"])


def test_nfr_com_05_single_event_not_found_exits_1(monkeypatch):
    monkeypatch.setenv("RABBITMQ_URL", "amqp://broker/")
    channel = FakeChannel([dead_lettered("e1")])
    connection = SimpleNamespace(channel=lambda: channel, close=lambda: None)

    code = dlq_replay.main(
        ["--consumer", "notification", "--replay", "--event-id", "missing"],
        connect=lambda _: connection,
    )

    assert code == 1
    assert channel.acked == []


def test_nfr_sec_05_dlq_replay_runs_with_its_own_user():
    """secure-broker-access TD-005: the operator tool connects as `dlq-replay`, not as core,
    and `up` never starts it."""
    from pathlib import Path

    import yaml

    services = yaml.safe_load(
        (Path(__file__).resolve().parents[1] / "docker-compose.yml").read_text(encoding="utf-8")
    )["services"]
    tool = services["dlq-replay"]

    assert tool["entrypoint"] == ["python", "-m", "platform_common.dlq_replay"]
    assert tool["image"] == services["core-worker"]["image"]
    assert tool["profiles"] == ["tools"]
    assert tool["restart"] == "no"
    assert "ports" not in tool
    assert tool["environment"]["RABBITMQ_URL"].startswith("amqp://dlq-replay:${")
    assert services["core-worker"]["environment"]["RABBITMQ_URL"].startswith("amqp://core:${")
