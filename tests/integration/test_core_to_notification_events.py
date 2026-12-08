"""Core's publisher reaches notification's worker through core's real routing (NFR-COM-02,
NFR-TST-04; TD-009 of add-core-event-consumer)."""

from functools import partial

import pika
import pytest

from core.messaging import NOTIFICATION_QUEUE, QUEUE_BINDINGS, EventPublisher
from notification.worker import Worker, broker_parameters, handle_event
from platform_common.events import event_envelope
from testsupport.core_events import core_event

pytestmark = pytest.mark.integration


def reset(url: str) -> None:
    """No core exchange and no consumer queues, as on a broker where core has never published."""
    connection = pika.BlockingConnection(pika.URLParameters(url))
    deletions = [
        lambda channel, queue=queue: channel.queue_delete(queue=queue) for queue in QUEUE_BINDINGS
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
