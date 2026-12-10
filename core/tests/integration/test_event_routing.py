"""Per-consumer routing against a declarative RabbitMQ broker (NFR-COM-02, NFR-COM-03)."""

import base64
import json
import os
import subprocess
import urllib.request
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pika
import pytest

from core.messaging import EventPublisher
from platform_common.events import event_envelope, serialize_event
from testsupport import broker as broker_support
from testsupport import contracts
from testsupport.database import require_url

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[3]
TICKETING_QUEUE = "ticketing.core-events.v1"
NOTIFICATION_QUEUE = "notification.core-events.v1"
PRIMARY_QUEUES = (TICKETING_QUEUE, NOTIFICATION_QUEUE)
ALL_QUEUES = tuple(
    primary + suffix for primary in PRIMARY_QUEUES for suffix in ("", ".retry", ".dlq")
)


def example_data(event_type: str) -> dict:
    document = contracts.load(contracts.CONTRACTS / "events" / f"{event_type}-v1.schema.json")
    return document["examples"][0]["data"]


def event(event_type: str) -> dict:
    return event_envelope(event_type, example_data(event_type), "routing-test", producer="core")


def management_url() -> str:
    return require_url("RABBITMQ_MANAGEMENT_URL")


def load_definitions(broker_url: str) -> None:
    """Load the definitions with the same script the rabbitmq-definitions step and CI run."""
    broker_support.load_definitions(broker_url, management_url())


def notification_routing_keys(broker_url: str) -> list[str]:
    """Routing keys binding core's exchange to the notification queue, from the Management API."""
    broker = urlsplit(broker_url)
    request = urllib.request.Request(
        f"{management_url()}/exchanges/%2F/{EventPublisher.exchange}/bindings/source"
    )
    credentials = f"{unquote(broker.username or '')}:{unquote(broker.password or '')}"
    request.add_header("Authorization", "Basic " + base64.b64encode(credentials.encode()).decode())
    with urllib.request.urlopen(request, timeout=5) as response:
        bindings = json.load(response)
    return sorted(
        binding["routing_key"]
        for binding in bindings
        if binding["destination"] == NOTIFICATION_QUEUE
    )


@pytest.fixture
def broker_url(rabbitmq_url):
    """Purge declarative queues before and after each test."""

    def purge_all() -> None:
        connection = pika.BlockingConnection(pika.URLParameters(rabbitmq_url))
        channel = connection.channel()
        for queue in ALL_QUEUES:
            channel.queue_purge(queue=queue)
        channel.close()
        connection.close()

    purge_all()
    yield rabbitmq_url
    purge_all()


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
    for queue in PRIMARY_QUEUES:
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


def test_nfr_com_06_published_message_carries_event_id_and_correlation_id(connections):
    published = event("core.disruption.registered")
    EventPublisher(connections()).publish(published)

    channel = connections().channel()
    method, properties, body = channel.basic_get(queue=NOTIFICATION_QUEUE, auto_ack=True)
    assert method is not None
    assert properties.delivery_mode == 2
    assert properties.message_id == published["event_id"]
    assert properties.correlation_id == published["correlation_id"]
    assert properties.type == "core.disruption.registered"
    assert json.loads(body)["event_id"] == published["event_id"]


def test_nfr_com_04_unroutable_mandatory_publish_fails(connections):
    # Every contract event type is bound, so make one unroutable: core.trip.scheduled has only
    # the ticketing binding (TD-002).
    channel = connections().channel()
    channel.queue_unbind(
        queue=TICKETING_QUEUE, exchange=EventPublisher.exchange, routing_key="core.trip.scheduled"
    )
    try:
        with pytest.raises(pika.exceptions.UnroutableError):
            EventPublisher(connections()).publish(event("core.trip.scheduled"))
    finally:
        channel.queue_bind(
            queue=TICKETING_QUEUE,
            exchange=EventPublisher.exchange,
            routing_key="core.trip.scheduled",
        )
    assert channel.queue_declare(queue=TICKETING_QUEUE, passive=True).method.message_count == 0


def test_nfr_com_02_stale_catchall_binding_is_removed(broker_url, connections):
    channel = connections().channel()
    # A queue as an earlier release left it: bound to every event with the catch-all key.
    channel.queue_bind(queue=NOTIFICATION_QUEUE, exchange=EventPublisher.exchange, routing_key="#")
    try:
        # The import is additive: it does not remove the stale binding by itself.
        load_definitions(broker_url)
        assert "#" in notification_routing_keys(broker_url)
    finally:
        # The documented cleanup step (docs/broker-topology.md).
        channel.queue_unbind(
            queue=NOTIFICATION_QUEUE, exchange=EventPublisher.exchange, routing_key="#"
        )
    load_definitions(broker_url)
    routing_keys = notification_routing_keys(broker_url)
    assert "#" not in routing_keys

    published = event("core.trip.scheduled")
    EventPublisher(connections()).publish(published)
    consumer = connections()
    assert received(consumer, NOTIFICATION_QUEUE) == []
    assert [message["event_id"] for message in received(consumer, TICKETING_QUEUE)] == [
        published["event_id"]
    ]

    # Reloading the declarative definitions changes nothing.
    load_definitions(broker_url)
    assert notification_routing_keys(broker_url) == routing_keys


def test_nfr_dep_03_incompatible_existing_queue_is_left_untouched(broker_url, connections):
    queue = f"{NOTIFICATION_QUEUE}.retry"
    channel = connections().channel()
    # The queue exists with an argument the definitions do not declare, and holds a message.
    channel.queue_delete(queue=queue)
    try:
        channel.queue_declare(queue=queue, durable=True, arguments={"x-max-length": 10})
        channel.basic_publish(
            exchange="",
            routing_key=queue,
            body=b"kept",
            properties=pika.BasicProperties(delivery_mode=2),
        )

        load_definitions(broker_url)

        # Same arguments, or the broker would close the channel (PRECONDITION_FAILED).
        kept = channel.queue_declare(queue=queue, durable=True, arguments={"x-max-length": 10})
        assert kept.method.message_count == 1
    finally:
        # Restore the declarative queue and its retry binding for the other tests.
        connections().channel().queue_delete(queue=queue)
        load_definitions(broker_url)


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


def restart_project(broker_url: str) -> str:
    """The opt-in Compose project whose broker a test may restart; skip unless it is named."""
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
    return project


def restart_broker(project: str) -> None:
    """Restart the project's broker, keeping its volume.

    The project runs from the local `.env`, which `make dev-keys` fills: `.env.example` holds
    placeholders only (secure-broker-access TD-007).
    """
    compose = [
        "docker",
        "compose",
        "--env-file",
        str(ROOT / ".env"),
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


def test_nfr_rel_02_persistent_event_survives_broker_restart(broker_url, connections):
    project = restart_project(broker_url)

    published = event("core.trip.cancelled")
    publisher_connection = connections()
    EventPublisher(publisher_connection).publish(published)
    publisher_connection.close()
    # A copy waiting in notification's retry queue, as the worker leaves it (add-event-delivery-
    # retries TD-005): no expiration of its own, so the policy's 8 s ceiling returns it.
    retried = event("core.disruption.registered")
    retry_connection = connections()
    to_retry_queue(retry_connection, retried)
    # Closed before the restart, like the publisher's: a connection the restart kills would fail
    # the fixture's teardown.
    retry_connection.close()

    restart_broker(project)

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
    for queue in ALL_QUEUES:
        channel.queue_declare(queue=queue, durable=True, passive=True)

    assert [message["event_id"] for message in received(consumer, TICKETING_QUEUE)] == [
        published["event_id"]
    ]
    in_notification = {message["event_id"] for message in received(consumer, NOTIFICATION_QUEUE)}
    if retried["event_id"] not in in_notification:
        returned = first_message(
            connections(), NOTIFICATION_QUEUE, within=10, event_id=retried["event_id"]
        )
        assert returned is not None, "the retry copy did not survive the restart"
        in_notification.add(returned[1]["event_id"])
    assert in_notification == {published["event_id"], retried["event_id"]}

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
    for queue in PRIMARY_QUEUES:
        assert [message["event_id"] for message in received(consumer, queue)] == [
            routed_after_restart["event_id"]
        ]


def test_nfr_sec_05_users_survive_broker_restart(broker_url):
    """secure-broker-access TD-002: users and permissions live in the broker's volume."""
    project = restart_project(broker_url)
    passwords = broker_support.load_definitions(broker_url, management_url())
    expected = {
        entry["user"]: {key: entry[key] for key in ("configure", "write", "read")}
        for entry in json.loads(broker_support.DEFINITIONS.read_text(encoding="utf-8"))[
            "permissions"
        ]
    }

    restart_broker(project)

    broker = urlsplit(broker_url)
    request = urllib.request.Request(f"{management_url()}/permissions")
    credentials = f"{unquote(broker.username or '')}:{unquote(broker.password or '')}"
    request.add_header("Authorization", "Basic " + base64.b64encode(credentials.encode()).decode())
    with urllib.request.urlopen(request, timeout=5) as response:
        granted = {
            entry["user"]: {key: entry[key] for key in ("configure", "write", "read")}
            for entry in json.load(response)
            if entry["user"] in expected and entry["vhost"] == "/"
        }
    assert granted == expected
    for user, password in passwords.items():
        pika.BlockingConnection(
            pika.URLParameters(broker_support.client_url(broker_url, user, password))
        ).close()


def first_message(connection: pika.BlockingConnection, queue: str, within: float, event_id: str):
    """Consume the message for `event_id` from the queue, or None after `within` seconds idle.

    The broker's own TTL drives these tests, so they wait on the broker with a deadline instead
    of sleeping; nothing in the code under test reads a clock.

    Other events are acknowledged and skipped: the fixture purges the queues, but anything else
    publishing to the same broker during the wait (another test run, a running core) can still
    reach the queue first (issue #128).
    """
    channel = connection.channel()
    for method, properties, body in channel.consume(queue, inactivity_timeout=within):
        if method is None:
            break
        channel.basic_ack(method.delivery_tag)
        message = json.loads(body)
        if message.get("event_id") == event_id:
            channel.cancel()
            return properties, message
    channel.cancel()
    return None


def to_retry_queue(connection: pika.BlockingConnection, published: dict, **properties) -> None:
    """Put a copy in notification's retry queue the way the worker does (TD-005)."""
    channel = connection.channel()
    channel.confirm_delivery()
    channel.basic_publish(
        exchange="notification.retry",
        routing_key="",
        body=serialize_event(published),
        properties=pika.BasicProperties(delivery_mode=2, headers={"retry_count": 1}, **properties),
        mandatory=True,
    )


def test_nfr_com_05_expired_retry_returns_to_own_queue_only(connections):
    # core.trip.cancelled is bound to both consumers: dead-lettering back through core.events.v1
    # would give ticketing a second copy.
    published = event("core.trip.cancelled")
    to_retry_queue(connections(), published, expiration="50")

    delivered = first_message(
        connections(), NOTIFICATION_QUEUE, within=5, event_id=published["event_id"]
    )

    assert delivered is not None
    properties, message = delivered
    assert message["event_id"] == published["event_id"]
    assert properties.headers["retry_count"] == 1
    consumer = connections()
    assert received(consumer, TICKETING_QUEUE) == []
    assert received(consumer, f"{NOTIFICATION_QUEUE}.retry") == []


def test_nfr_com_05_retry_without_expiration_returns_within_ceiling(connections):
    published = event("core.disruption.registered")
    to_retry_queue(connections(), published)

    # The policy's message-ttl of 8 s is the ceiling; the margin covers the broker's timer.
    delivered = first_message(
        connections(), NOTIFICATION_QUEUE, within=10, event_id=published["event_id"]
    )

    assert delivered is not None
    assert delivered[1]["event_id"] == published["event_id"]
    assert received(connections(), TICKETING_QUEUE) == []
