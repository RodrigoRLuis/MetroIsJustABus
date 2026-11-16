import os
import uuid

import pika
import pika.exceptions
import pytest

from notification.channels import default_channels
from notification.services import DeliveryService, EventProcessor
from notification.worker import EXCHANGE, Worker, open_channel

TRIP = "33333333-3333-4333-8333-333333333333"
QUEUE = "notification.test"


class FakeMethod:
    def __init__(self, delivery_tag):
        self.delivery_tag = delivery_tag


class FakeChannel:
    """A broker channel that hands out the given messages, then idles."""

    def __init__(self, messages=(), queue_exists=True, log=None):
        self.messages = list(messages)
        self.queue_exists = queue_exists
        self.log = log if log is not None else []
        self.declared = []
        self.idle_ticks = 0

    def queue_declare(self, queue, passive=False, durable=False):
        if passive and not self.queue_exists:
            raise pika.exceptions.ChannelClosedByBroker(404, "NOT_FOUND")
        self.declared.append(("queue", queue, passive, durable))

    def exchange_declare(self, exchange, exchange_type, durable):
        self.declared.append(("exchange", exchange, exchange_type, durable))

    def queue_bind(self, exchange, queue, routing_key):
        self.declared.append(("bind", exchange, queue, routing_key))

    def basic_qos(self, prefetch_count):
        pass

    def consume(self, queue, inactivity_timeout):
        for tag, body in enumerate(self.messages, start=1):
            yield FakeMethod(tag), None, body
        while True:
            self.idle_ticks += 1
            yield None, None, None

    def basic_ack(self, delivery_tag):
        self.log.append(("ack", delivery_tag))

    def basic_reject(self, delivery_tag, requeue):
        self.log.append(("reject", delivery_tag, requeue))

    def cancel(self):
        self.log.append(("cancel",))


class FakeConnection:
    def __init__(self, *channels):
        self.channels = list(channels)
        self.closed = False

    def channel(self):
        return self.channels.pop(0)

    def close(self):
        self.closed = True


def stop_after(ticks):
    """should_stop that turns true after it was asked `ticks` times."""
    calls = iter(range(10_000))
    return lambda: next(calls) >= ticks


def test_fr_not_05_event_is_acknowledged_only_after_commit(make_event, serialize):
    log = []
    event = make_event("core.trip.cancelled", {"trip_id": TRIP})
    channel = FakeChannel([serialize(event)], log=log)

    def process_event(received):
        log.append(("committed", received["event_id"]))
        return 1

    worker = Worker(
        lambda: FakeConnection(channel), process_event, lambda: log.append(("deliver",)), QUEUE
    )
    worker.run(stop_after(2))

    # Stored first, acknowledged second, and a delivery pass right after.
    assert log[:3] == [("committed", event["event_id"]), ("ack", 1), ("deliver",)]
    assert log[-1] == ("cancel",)


def test_fr_not_05_processing_failure_leaves_event_unacknowledged(make_event, serialize):
    log, sleeps = [], []
    body = serialize(make_event("core.trip.cancelled", {"trip_id": TRIP}))
    attempts = []

    def process_event(received):
        attempts.append(received["event_id"])
        if len(attempts) == 1:
            raise ConnectionError("database unavailable")
        return 1

    first, second = FakeChannel([body], log=log), FakeChannel([body], log=log)
    connections = [FakeConnection(first), FakeConnection(second)]
    opened = list(connections)
    worker = Worker(lambda: opened.pop(0), process_event, lambda: None, QUEUE, sleep=sleeps.append)
    worker.run(stop_after(2))

    # No ack and no reject for the failed attempt: dropping the connection returns the event
    # to the queue, and the redelivery is processed and acknowledged.
    assert log == [("ack", 1), ("cancel",)]
    assert len(attempts) == 2
    assert connections[0].closed
    assert sleeps == [1]


def test_fr_not_05_malformed_message_is_rejected_without_requeue(make_event, serialize, caplog):
    log, processed = [], []
    good = serialize(make_event("core.trip.cancelled", {"trip_id": TRIP}))
    secret = b'{"event_id": "passenger-secret"}'
    channel = FakeChannel([b"not json", secret, good], log=log)
    worker = Worker(
        lambda: FakeConnection(channel), lambda e: processed.append(e) or 0, lambda: None, QUEUE
    )
    with caplog.at_level("INFO", logger="notification"):
        worker.run(stop_after(4))

    assert log[:3] == [("reject", 1, False), ("reject", 2, False), ("ack", 3)]
    assert len(processed) == 1
    # The message body never reaches the logs.
    assert "passenger-secret" not in caplog.text
    assert "rejected malformed event" in caplog.text


def test_fr_not_05_worker_reconnects_with_backoff_and_keeps_delivering(make_event, serialize):
    sleeps, deliveries, log = [], [], []
    channel = FakeChannel(
        [serialize(make_event("core.trip.cancelled", {"trip_id": TRIP}))], log=log
    )
    outcomes = [ConnectionError("broker down")] * 6 + [FakeConnection(channel)]

    def connect():
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    worker = Worker(connect, lambda e: 1, lambda: deliveries.append(1), QUEUE, sleep=sleeps.append)
    worker.run(stop_after(8))

    # Backoff grows to its cap, and pending notifications are delivered while the broker is down.
    assert sleeps == [1, 2, 4, 8, 8, 8]
    assert len(deliveries) >= 6
    assert ("ack", 1) in log
    # Back to the shortest wait once the connection works again.
    assert worker.failures == 0


def test_fr_not_05_delivery_failure_does_not_stop_event_consumption(make_event, serialize):
    log = []
    channel = FakeChannel(
        [serialize(make_event("core.trip.cancelled", {"trip_id": TRIP})) for _ in range(2)],
        log=log,
    )

    def deliver_due():
        raise ConnectionError("database unavailable")

    Worker(lambda: FakeConnection(channel), lambda e: 1, deliver_due, QUEUE).run(stop_after(3))
    assert log[:2] == [("ack", 1), ("ack", 2)]


def test_fr_not_05_worker_adopts_existing_queue():
    existing = FakeChannel(queue_exists=True)
    assert open_channel(FakeConnection(existing), QUEUE) is existing
    # Passive check only: a queue declared elsewhere with other arguments is left alone.
    assert existing.declared == [("queue", QUEUE, True, False)]

    missing, fresh = FakeChannel(queue_exists=False), FakeChannel()
    assert open_channel(FakeConnection(missing, fresh), QUEUE) is fresh
    assert fresh.declared == [
        ("exchange", EXCHANGE, "topic", True),
        ("queue", QUEUE, False, True),
        ("bind", EXCHANGE, QUEUE, "core.#"),
    ]


def test_fr_not_05_events_published_while_worker_down_are_notified(
    database_url, clock, make_event, serialize, new_id
):
    """Real broker and real database: nothing published while the worker is down is lost."""
    broker_url = os.getenv("RABBITMQ_TEST_URL")
    if not broker_url:
        pytest.skip("RABBITMQ_TEST_URL is not set")
    from notification.repository import open_repository

    queue = f"notification.test.{uuid.uuid4()}"
    account = new_id()
    with open_repository(database_url) as repository, repository.transaction():
        repository.add_subscription(new_id(), account, "trip", TRIP, clock())

    def connect():
        return pika.BlockingConnection(pika.URLParameters(broker_url))

    # The queue exists (as after a first start) but no worker is running.
    setup = connect()
    open_channel(setup, queue)
    setup.close()

    events = [make_event("core.trip.cancelled", {"trip_id": TRIP}) for _ in range(3)]
    publisher = connect()
    channel = publisher.channel()
    channel.confirm_delivery()
    channel.basic_publish(EXCHANGE, "core.trip.cancelled", b"not json")
    for event in [*events, events[0]]:  # the first one is published twice
        channel.basic_publish(
            EXCHANGE,
            event["event_type"],
            serialize(event),
            pika.BasicProperties(delivery_mode=2, content_type="application/json"),
        )
    publisher.close()

    processed = []

    def process_event(event):
        with open_repository(database_url) as repository:
            created = EventProcessor(repository, clock).process(event)
        processed.append(event["event_id"])
        return created

    def deliver_due():
        with open_repository(database_url) as repository:
            return DeliveryService(repository, default_channels(), clock).deliver_due()

    try:
        # The worker starts now and stops once it has seen the four valid messages.
        Worker(connect, process_event, deliver_due, queue).run(lambda: len(processed) >= 4)

        with open_repository(database_url) as repository:
            stored = repository.list_notifications(account, 100, 0)
        assert sorted(row["event_id"] for row in stored) == sorted(e["event_id"] for e in events)
        assert {row["status"] for row in stored} == {"delivered"}

        # Everything was acknowledged or rejected: the queue is empty.
        check = connect()
        assert check.channel().queue_declare(queue, passive=True).method.message_count == 0
        check.close()
    finally:
        cleanup = connect()
        cleanup.channel().queue_delete(queue)
        cleanup.close()
