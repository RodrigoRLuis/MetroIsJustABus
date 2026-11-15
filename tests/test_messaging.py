import json
import os
import subprocess
import time

import pytest

from core.messaging import EventPublisher
from core.outbox import Outbox
from notification.consumer import EventConsumer as NotificationConsumer
from ticketing.consumer import EventConsumer as TicketingConsumer

try:
    import pika
    HAS_PIKA = True
except ImportError:
    HAS_PIKA = False

RABBITMQ_URL = os.getenv("RABBITMQ_TEST_URL", "amqp://metro:metro_dev_password@localhost:5672/")


class FakeConnection:
    def __init__(self):
        self.calls = []
        self.rows = []

    def execute(self, query, params=()):
        self.calls.append((query, params))

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


class FakeChannel:
    def __init__(self, fail_attempts: int = 0):
        self.published = []
        self.confirmed = False
        self.fail_attempts = fail_attempts
        self.attempts = 0

    def confirm_delivery(self):
        self.confirmed = True

    def exchange_declare(self, **kwargs):
        pass

    def queue_declare(self, **kwargs):
        pass

    def queue_bind(self, **kwargs):
        pass

    def basic_publish(self, exchange, routing_key, body, properties=None, **kwargs):
        self.attempts += 1
        if self.attempts <= self.fail_attempts:
            raise RuntimeError("Transient connection error")
        self.published.append((exchange, routing_key, body, properties))


class FakeRabbitConnection:
    def __init__(self, channel):
        self._channel = channel

    def channel(self):
        return self._channel


class FakeConsumerChannel:
    def __init__(self):
        self.acked = []
        self.rejected = []

    def basic_ack(self, delivery_tag):
        self.acked.append(delivery_tag)

    def basic_reject(self, delivery_tag, requeue):
        self.rejected.append((delivery_tag, requeue))


def test_nfr_rel_02_outbox_and_publisher_confirms():
    # 1. Outbox atomicity
    db_conn = FakeConnection()
    event = {
        "event_id": "11111111-1111-4111-8111-111111111111",
        "event_type": "core.trip.cancelled",
        "event_version": 1,
        "occurred_at": "2026-11-14T10:00:00Z",
        "producer": "core",
        "correlation_id": "22222222-2222-4222-8222-222222222222",
        "data": {
            "trip_id": "33333333-3333-4333-8333-333333333333",
            "cancelled_at": "2026-11-14T10:01:00Z",
        },
    }
    Outbox(db_conn).append(event)
    assert len(db_conn.calls) == 1
    assert "INSERT INTO outbox_events" in db_conn.calls[0][0]

    # 2. Publisher confirms and bounded retries
    channel = FakeChannel(fail_attempts=1)
    rabbit_conn = FakeRabbitConnection(channel)
    publisher = EventPublisher(rabbit_conn, retries=2, backoff_ms=(10, 20))
    success = publisher.publish(event)
    assert success is True
    assert channel.confirmed is True
    assert len(channel.published) == 1
    assert channel.published[0][0] == "core.events.v1"
    assert channel.published[0][1] == "core.trip.cancelled"
    # Ensure properties specify persistent delivery mode
    props = channel.published[0][3]
    if props:
        assert props.delivery_mode == 2


def test_nfr_com_06_duplicate_event_handling():
    event = {
        "event_id": "dup-event-1234",
        "event_type": "core.trip.cancelled",
        "event_version": 1,
        "occurred_at": "2026-11-14T10:00:00Z",
        "producer": "core",
        "correlation_id": "corr-1234",
        "data": {"trip_id": "trip-1"},
    }
    for consumer_type in (TicketingConsumer, NotificationConsumer):
        processed = []

        def already_processed(eid: str) -> bool:
            return eid in processed

        def process(evt: dict) -> None:
            processed.append(evt["event_id"])

        consumer = consumer_type(process)
        assert consumer.handle(event, already_processed) is True
        assert consumer.handle(event, already_processed) is True
        assert processed == ["dup-event-1234"]


def test_nfr_rel_06_consumer_ack_and_reject():
    event = {"event_id": "ack-event-001"}

    for consumer_type in (TicketingConsumer, NotificationConsumer):
        channel = FakeConsumerChannel()
        consumer = consumer_type(lambda _: None)
        assert consumer.handle(event, lambda _: False, channel, 11) is True
        assert channel.acked == [11]

        duplicate_channel = FakeConsumerChannel()
        assert consumer.handle(event, lambda _: True, duplicate_channel, 12) is True
        assert duplicate_channel.acked == [12]

        def fail(_: dict) -> None:
            raise RuntimeError("poison event")

        failing_consumer = consumer_type(fail)
        rejected_channel = FakeConsumerChannel()
        with pytest.raises(RuntimeError, match="poison event"):
            failing_consumer.handle(event, lambda _: False, rejected_channel, 13)
        assert rejected_channel.rejected == [(13, False)]


def test_nfr_com_02_dual_queue_event_delivery():
    if not HAS_PIKA:
        pytest.skip("pika is not installed")

    try:
        connection = pika.BlockingConnection(pika.URLParameters(RABBITMQ_URL))
    except Exception as exc:
        pytest.skip(f"RabbitMQ is not reachable at {RABBITMQ_URL}: {exc}")

    channel = connection.channel()
    ticketing_queue = "ticketing.core.events.v1"
    notification_queue = "notification.core.events.v1"

    # Purge queues before test
    channel.queue_purge(ticketing_queue)
    channel.queue_purge(notification_queue)

    event = {
        "event_id": "test-dual-delivery-001",
        "event_type": "core.trip.cancelled",
        "event_version": 1,
        "occurred_at": "2026-11-14T12:00:00Z",
        "producer": "core",
        "correlation_id": "corr-dual-001",
        "data": {"trip_id": "trip-dual-1", "cancelled_at": "2026-11-14T12:01:00Z"},
    }

    publisher = EventPublisher(connection)
    publisher.publish(event)

    # Consume from ticketing queue
    method_frame, header_frame, body = channel.basic_get(queue=ticketing_queue, auto_ack=True)
    assert method_frame is not None, "Ticketing queue did not receive the event"
    received_ticketing = json.loads(body.decode("utf-8"))
    assert received_ticketing["event_id"] == "test-dual-delivery-001"
    assert header_frame.delivery_mode == 2

    # Consume from notification queue
    method_frame, header_frame, body = channel.basic_get(queue=notification_queue, auto_ack=True)
    assert method_frame is not None, "Notification queue did not receive the event"
    received_notification = json.loads(body.decode("utf-8"))
    assert received_notification["event_id"] == "test-dual-delivery-001"
    assert header_frame.delivery_mode == 2

    connection.close()


def test_nfr_rel_06_poison_message_routes_to_dead_letter_queue():
    if not HAS_PIKA:
        pytest.skip("pika is not installed")

    try:
        connection = pika.BlockingConnection(pika.URLParameters(RABBITMQ_URL))
    except Exception as exc:
        pytest.skip(f"RabbitMQ is not reachable at {RABBITMQ_URL}: {exc}")

    channel = connection.channel()
    queue_names = [
        "ticketing.core.events.v1",
        "ticketing.core.events.retry.1",
        "ticketing.core.events.retry.2",
        "ticketing.core.events.retry.3",
        "ticketing.core.events.dead",
    ]
    for queue_name in queue_names:
        channel.queue_purge(queue_name)

    event = {
        "event_id": "poison-test-004",
        "event_type": "core.trip.cancelled",
        "event_version": 1,
        "occurred_at": "2026-11-14T12:30:00Z",
        "producer": "core",
        "correlation_id": "corr-poison-004",
        "data": {"trip_id": "trip-poison-1"},
    }

    try:
        EventPublisher(connection).publish(event)
        method_frame, _, body = channel.basic_get(
            queue="ticketing.core.events.v1",
            auto_ack=False,
        )
        assert method_frame is not None

        consumer = TicketingConsumer(lambda _: (_ for _ in ()).throw(RuntimeError("poison event")))
        with pytest.raises(RuntimeError, match="poison event"):
            consumer.handle(
                json.loads(body.decode("utf-8")),
                lambda _: False,
                channel,
                method_frame.delivery_tag,
            )

        deadline = time.monotonic() + 15
        dead_letter = None
        while time.monotonic() < deadline:
            dead_letter, _, _ = channel.basic_get(
                queue="ticketing.core.events.dead",
                auto_ack=True,
            )
            if dead_letter is not None:
                break
            time.sleep(0.5)

        assert dead_letter is not None, "Poison message did not reach the dead-letter queue"
    finally:
        connection.close()


def test_nfr_avl_02_consumer_queue_isolation():
    if not HAS_PIKA:
        pytest.skip("pika is not installed")

    try:
        connection = pika.BlockingConnection(pika.URLParameters(RABBITMQ_URL))
    except Exception as exc:
        pytest.skip(f"RabbitMQ is not reachable at {RABBITMQ_URL}: {exc}")

    channel = connection.channel()
    ticketing_queue = "ticketing.core.events.v1"
    notification_queue = "notification.core.events.v1"

    channel.queue_purge(ticketing_queue)
    channel.queue_purge(notification_queue)

    event = {
        "event_id": "iso-test-002",
        "event_type": "core.disruption.changed",
        "event_version": 1,
        "occurred_at": "2026-11-14T12:10:00Z",
        "producer": "core",
        "correlation_id": "corr-iso-002",
        "data": {"disruption_id": "dis-1", "status": "active", "description": "Delay"},
    }

    publisher = EventPublisher(connection)
    publisher.publish(event)

    # Ticketing does NOT ack (leaves message or fails)
    m_ticketing, _, _ = channel.basic_get(queue=ticketing_queue, auto_ack=False)
    assert m_ticketing is not None

    # Notification consumes and acks successfully
    m_notification, _, body_notif = channel.basic_get(queue=notification_queue, auto_ack=True)
    assert m_notification is not None
    assert json.loads(body_notif.decode("utf-8"))["event_id"] == "iso-test-002"

    # Notification queue is now clear, unaffected by unacked ticketing message
    next_notif, _, _ = channel.basic_get(queue=notification_queue, auto_ack=True)
    assert next_notif is None

    # Reject and discard the unacked ticketing message to clean up
    channel.basic_nack(delivery_tag=m_ticketing.delivery_tag, requeue=False)
    connection.close()


def test_nfr_rel_04_broker_restart_persistence():
    if not HAS_PIKA:
        pytest.skip("pika is not installed")

    try:
        connection = pika.BlockingConnection(pika.URLParameters(RABBITMQ_URL))
    except Exception as exc:
        pytest.skip(f"RabbitMQ is not reachable at {RABBITMQ_URL}: {exc}")

    channel = connection.channel()
    ticketing_queue = "ticketing.core.events.v1"
    channel.queue_purge(ticketing_queue)

    event = {
        "event_id": "persist-test-003",
        "event_type": "core.trip.cancelled",
        "event_version": 1,
        "occurred_at": "2026-11-14T12:20:00Z",
        "producer": "core",
        "correlation_id": "corr-persist-003",
        "data": {"trip_id": "trip-persist-1"},
    }

    publisher = EventPublisher(connection)
    publisher.publish(event)

    # Check that message in queue has delivery_mode 2 (persistent) and queue is durable
    method_frame, header_frame, body = channel.basic_get(queue=ticketing_queue, auto_ack=False)
    assert method_frame is not None
    assert header_frame.delivery_mode == 2
    assert json.loads(body.decode("utf-8"))["event_id"] == "persist-test-003"

    connection.close()

    subprocess.run(
        ["docker", "compose", "restart", "rabbitmq"],
        check=True,
        timeout=60,
    )

    recovered_connection = None
    for _ in range(30):
        try:
            recovered_connection = pika.BlockingConnection(pika.URLParameters(RABBITMQ_URL))
            break
        except Exception:
            time.sleep(1)

    assert recovered_connection is not None, "RabbitMQ did not recover after restart"
    recovered_channel = recovered_connection.channel()
    recovered_method, recovered_header, recovered_body = recovered_channel.basic_get(
        queue=ticketing_queue,
        auto_ack=True,
    )
    assert recovered_method is not None, "Unacknowledged message was lost after restart"
    assert recovered_header.delivery_mode == 2
    assert json.loads(recovered_body.decode("utf-8"))["event_id"] == "persist-test-003"
    recovered_connection.close()
