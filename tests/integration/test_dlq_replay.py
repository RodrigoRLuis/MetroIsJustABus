"""The dead-letter replay tool against a real broker with the declarative topology.

Change: add-broker-observability TD-008. Requirements: NFR-COM-05, NFR-COM-06, NFR-TST-02.
Dead-lettered messages are made as the worker makes them: published to the consumer's primary
queue as its last retry copy (`expiration`, `retry_count` 4) and rejected without requeue, so
the broker's dead-letter policy, not the test, routes them into the DLQ.
"""

import json
import time
from collections.abc import Iterator

import pika
import pytest

from platform_common import dlq_replay

pytestmark = pytest.mark.integration
PRIMARY = "notification.core-events.v1"
DLQ = f"{PRIMARY}.dlq"
ALL_QUEUES = tuple(
    f"{consumer}.core-events.v1{suffix}"
    for consumer in ("ticketing", "notification")
    for suffix in ("", ".retry", ".dlq")
)


def body(event_id: str) -> bytes:
    return json.dumps(
        {
            "event_id": event_id,
            "event_type": "core.trip.cancelled",
            "correlation_id": f"c-{event_id}",
        }
    ).encode()


@pytest.fixture
def channel(rabbitmq_url: str) -> Iterator[pika.adapters.blocking_connection.BlockingChannel]:
    connection = pika.BlockingConnection(pika.URLParameters(rabbitmq_url))
    channel = connection.channel()
    for queue in ALL_QUEUES:
        channel.queue_purge(queue=queue)
    yield channel
    for queue in ALL_QUEUES:
        channel.queue_purge(queue=queue)
    connection.close()


def depth(channel, queue: str) -> int:
    return channel.queue_declare(queue=queue, passive=True).method.message_count


def wait_for_depth(channel, queue: str, expected: int, deadline_seconds: float = 5.0) -> None:
    """Dead-lettering is asynchronous; wait for the queue, bounded, without a fixed sleep."""
    end = time.monotonic() + deadline_seconds
    while depth(channel, queue) != expected:
        assert time.monotonic() < end, f"{queue} did not reach {expected} messages"
        time.sleep(0.05)


def dead_letter(rabbitmq_url: str, *event_ids: str) -> None:
    """Put events in notification's DLQ the way the worker does after its fourth retry."""
    connection = pika.BlockingConnection(pika.URLParameters(rabbitmq_url))
    channel = connection.channel()
    channel.confirm_delivery()
    for event_id in event_ids:
        channel.basic_publish(
            exchange="",
            routing_key=PRIMARY,
            body=body(event_id),
            properties=pika.BasicProperties(
                content_type="application/json",
                delivery_mode=2,
                message_id=event_id,
                correlation_id=f"c-{event_id}",
                expiration="8000",
                headers={"retry_count": 4},
            ),
            mandatory=True,
        )
    for _ in event_ids:
        method, _, _ = channel.basic_get(queue=PRIMARY, auto_ack=False)
        channel.basic_reject(delivery_tag=method.delivery_tag, requeue=False)
    wait_for_depth(channel, DLQ, len(event_ids))
    connection.close()


def run_tool(rabbitmq_url: str, **options) -> int:
    """Run the tool on its own connection and close it, as the command does."""
    connection = pika.BlockingConnection(pika.URLParameters(rabbitmq_url))
    try:
        return dlq_replay.run(connection.channel(), "notification", **options)
    finally:
        connection.close()


def drain(channel, queue: str) -> list[tuple]:
    messages = []
    while True:
        method, properties, payload = channel.basic_get(queue=queue, auto_ack=True)
        if method is None:
            return messages
        messages.append((properties, payload))


def test_nfr_com_05_replay_reaches_own_consumer_only(rabbitmq_url, channel):
    dead_letter(rabbitmq_url, "e1")

    assert run_tool(rabbitmq_url, replay=True) == 1

    wait_for_depth(channel, PRIMARY, 1)
    assert depth(channel, DLQ) == 0
    others = [queue for queue in ALL_QUEUES if queue != PRIMARY]
    assert {queue: depth(channel, queue) for queue in others} == dict.fromkeys(others, 0)
    [(properties, payload)] = drain(channel, PRIMARY)
    assert payload == body("e1")
    assert properties.message_id == "e1"
    assert properties.correlation_id == "c-e1"
    assert properties.delivery_mode == 2


def test_nfr_com_05_replayed_event_carries_no_retry_count(rabbitmq_url, channel):
    dead_letter(rabbitmq_url, "e1")
    # What the broker itself keeps on a dead-lettered retry copy (review.md 6.1).
    _, before, _ = channel.basic_get(queue=DLQ, auto_ack=False)
    assert before.headers["retry_count"] == 4 and before.expiration is None
    channel.basic_recover(requeue=True)
    wait_for_depth(channel, DLQ, 1)

    run_tool(rabbitmq_url, replay=True)

    wait_for_depth(channel, PRIMARY, 1)
    [(properties, _)] = drain(channel, PRIMARY)
    assert properties.expiration is None
    headers = properties.headers or {}
    assert "retry_count" not in headers
    assert not [name for name in headers if name.startswith(("x-death", "x-first-", "x-last-"))]


def test_nfr_com_06_list_keeps_dlq_order(rabbitmq_url, channel):
    dead_letter(rabbitmq_url, "e1", "e2", "e3")
    printed = []

    connection = pika.BlockingConnection(pika.URLParameters(rabbitmq_url))
    dlq_replay.run(connection.channel(), "notification", replay=False, out=printed.append)
    connection.close()

    assert [json.loads(line)["event_id"] for line in printed] == ["e1", "e2", "e3"]
    assert [json.loads(line)["dead_letter_reason"] for line in printed] == ["rejected"] * 3
    wait_for_depth(channel, DLQ, 3)
    assert [payload for _, payload in drain(channel, DLQ)] == [body(e) for e in ("e1", "e2", "e3")]


def test_nfr_com_06_single_event_replay_keeps_others_in_order(rabbitmq_url, channel):
    dead_letter(rabbitmq_url, "e1", "e2", "e3")

    assert run_tool(rabbitmq_url, replay=True, event_id="e2") == 1

    wait_for_depth(channel, PRIMARY, 1)
    assert [payload for _, payload in drain(channel, PRIMARY)] == [body("e2")]
    wait_for_depth(channel, DLQ, 2)
    assert [payload for _, payload in drain(channel, DLQ)] == [body("e1"), body("e3")]
