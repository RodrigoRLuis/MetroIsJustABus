"""Each broker client may do only what it does (secure-broker-access TD-001, TD-002, ADR-015).

Runs against the integration broker as its administrator, provisions the client users through
the loader that the `rabbitmq-definitions` step runs, with fresh passwords, then acts as each
client.
"""

import base64
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from urllib.parse import unquote, urlsplit

import pika
import pytest
from pika.exceptions import ChannelClosedByBroker, ProbableAuthenticationError

from testsupport import broker
from testsupport.database import require_url

pytestmark = pytest.mark.integration

EXCHANGE = "core.events.v1"
TICKETING_QUEUE = "ticketing.core-events.v1"
NOTIFICATION_QUEUE = "notification.core-events.v1"
NOTIFICATION_RETRY_QUEUE = f"{NOTIFICATION_QUEUE}.retry"
NOTIFICATION_DLQ = f"{NOTIFICATION_QUEUE}.dlq"
TICKETING_DLQ = f"{TICKETING_QUEUE}.dlq"
QUEUES = (
    TICKETING_QUEUE,
    f"{TICKETING_QUEUE}.retry",
    TICKETING_DLQ,
    NOTIFICATION_QUEUE,
    NOTIFICATION_RETRY_QUEUE,
    NOTIFICATION_DLQ,
)
# The queues each user may read, and so purge (review.md 2.1).
READABLE = {
    "core": set(),
    "ticketing": {TICKETING_QUEUE},
    "notification": {NOTIFICATION_QUEUE},
    "dlq-replay": {TICKETING_DLQ, NOTIFICATION_DLQ},
}
ACCESS_REFUSED = 403


def admin_url() -> str:
    return require_url("TEST_RABBITMQ_URL")


def management_url() -> str:
    return require_url("RABBITMQ_MANAGEMENT_URL")


@pytest.fixture(scope="module")
def passwords() -> dict[str, str]:
    """Provisioned once for the module; tests that change a password restore it."""
    return broker.load_definitions(admin_url(), management_url())


def connect(user: str, password: str) -> pika.BlockingConnection:
    parameters = pika.URLParameters(broker.client_url(admin_url(), user, password))
    parameters.connection_attempts = 1
    parameters.socket_timeout = 5
    return pika.BlockingConnection(parameters)


@pytest.fixture
def admin() -> Iterator[pika.adapters.blocking_connection.BlockingChannel]:
    """The administrator's channel; every queue is emptied before and after each test."""
    connection = pika.BlockingConnection(pika.URLParameters(admin_url()))
    channel = connection.channel()
    channel.confirm_delivery()
    for queue in QUEUES:
        channel.queue_purge(queue)
    try:
        yield channel
    finally:
        for queue in QUEUES:
            channel.queue_purge(queue)
        connection.close()


def depth(channel, queue: str) -> int:
    return channel.queue_declare(queue=queue, passive=True).method.message_count


def depths(channel) -> dict[str, int]:
    return {queue: depth(channel, queue) for queue in QUEUES}


def refusal(user: str, password: str, operation: Callable) -> int | None:
    """Run the operation as the user on a fresh channel.

    Return the broker's refusal code, or None when the operation was allowed.
    """
    connection = connect(user, password)
    try:
        channel = connection.channel()
        channel.confirm_delivery()
        operation(channel)
        return None
    except ChannelClosedByBroker as error:
        return error.reply_code
    finally:
        if connection.is_open:
            connection.close()


def publish(channel, exchange: str, routing_key: str) -> None:
    channel.basic_publish(
        exchange=exchange,
        routing_key=routing_key,
        body=b"{}",
        properties=pika.BasicProperties(delivery_mode=2),
        mandatory=True,
    )


def get_and_ack(channel, queue: str) -> None:
    method, _, _ = channel.basic_get(queue=queue, auto_ack=False)
    assert method is not None, queue
    channel.basic_ack(method.delivery_tag)


def management_status(user: str, password: str) -> int:
    request = urllib.request.Request(f"{management_url()}/overview")
    credentials = base64.b64encode(f"{user}:{password}".encode()).decode()
    request.add_header("Authorization", f"Basic {credentials}")
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


def delete_user(user: str) -> None:
    admin = urlsplit(admin_url())
    request = urllib.request.Request(f"{management_url()}/users/{user}", method="DELETE")
    credentials = f"{unquote(admin.username or '')}:{unquote(admin.password or '')}"
    request.add_header("Authorization", "Basic " + base64.b64encode(credentials.encode()).decode())
    with urllib.request.urlopen(request, timeout=5):
        pass


def test_nfr_sec_05_each_client_performs_its_operations(passwords, admin):
    # core publishes an event; the topology routes a trip event to both consumers.
    assert (
        refusal("core", passwords["core"], lambda ch: publish(ch, EXCHANGE, "core.trip.cancelled"))
        is None
    )
    assert depth(admin, TICKETING_QUEUE) == 1
    assert depth(admin, NOTIFICATION_QUEUE) == 1

    # Each consumer takes the event from its own queue.
    assert (
        refusal("ticketing", passwords["ticketing"], lambda ch: get_and_ack(ch, TICKETING_QUEUE))
        is None
    )
    assert (
        refusal(
            "notification",
            passwords["notification"],
            lambda ch: get_and_ack(ch, NOTIFICATION_QUEUE),
        )
        is None
    )
    assert depth(admin, TICKETING_QUEUE) == depth(admin, NOTIFICATION_QUEUE) == 0

    # notification schedules a retry through its retry exchange.
    assert (
        refusal(
            "notification",
            passwords["notification"],
            lambda ch: publish(ch, "notification.retry", ""),
        )
        is None
    )
    assert depth(admin, NOTIFICATION_RETRY_QUEUE) == 1
    # Its 8 s expiry would move the copy back into the primary queue under the checks below.
    admin.queue_purge(NOTIFICATION_RETRY_QUEUE)

    # The replay tool moves a dead-lettered event back to its consumer's primary queue.
    publish(admin, "", NOTIFICATION_DLQ)

    def replay(channel) -> None:
        get_and_ack(channel, NOTIFICATION_DLQ)
        publish(channel, "", NOTIFICATION_QUEUE)

    assert refusal("dlq-replay", passwords["dlq-replay"], replay) is None
    assert depth(admin, NOTIFICATION_DLQ) == 0
    assert depth(admin, NOTIFICATION_QUEUE) == 1


@pytest.mark.parametrize(
    ("user", "operation"),
    [
        ("core", lambda ch: get_and_ack(ch, NOTIFICATION_QUEUE)),
        ("ticketing", lambda ch: publish(ch, EXCHANGE, "core.trip.cancelled")),
        ("notification", lambda ch: get_and_ack(ch, TICKETING_QUEUE)),
        ("dlq-replay", lambda ch: publish(ch, EXCHANGE, "core.trip.cancelled")),
    ],
    ids=[
        "core-consumes-notification",
        "ticketing-publishes-core",
        "notification-consumes-ticketing",
        "dlq-replay-publishes-core",
    ],
)
def test_nfr_sec_05_client_refused_outside_permissions(passwords, admin, user, operation):
    publish(admin, "", TICKETING_QUEUE)
    publish(admin, "", NOTIFICATION_QUEUE)
    before = depths(admin)

    assert refusal(user, passwords[user], operation) == ACCESS_REFUSED
    assert depths(admin) == before


@pytest.mark.parametrize("user", sorted(READABLE))
def test_nfr_sec_05_client_cannot_change_topology(passwords, admin, user):
    password = passwords[user]
    refused = {
        "declare queue": lambda ch: ch.queue_declare(queue=NOTIFICATION_QUEUE, durable=True),
        "declare new queue": lambda ch: ch.queue_declare(queue=f"{user}.unexpected", durable=True),
        "declare exchange": lambda ch: ch.exchange_declare(
            exchange=EXCHANGE, exchange_type="topic", durable=True
        ),
        "delete exchange": lambda ch: ch.exchange_delete(exchange="notification.retry"),
        "bind": lambda ch: ch.queue_bind(
            queue=NOTIFICATION_QUEUE, exchange=EXCHANGE, routing_key="#"
        ),
    }
    for queue in QUEUES:
        refused[f"delete {queue}"] = lambda ch, queue=queue: ch.queue_delete(queue=queue)
        if queue not in READABLE[user]:
            refused[f"purge {queue}"] = lambda ch, queue=queue: ch.queue_purge(queue=queue)
    # Not into the retry queues: their 8 s expiry would move messages while the depths are compared.
    for queue in QUEUES:
        if not queue.endswith(".retry"):
            publish(admin, "", queue)
    before = depths(admin)

    for name, operation in refused.items():
        assert refusal(user, password, operation) == ACCESS_REFUSED, name
    assert depths(admin) == before

    # Reading a queue already lets a client empty it, and RabbitMQ ties purge to that right
    # (review.md 2.1).
    for queue in READABLE[user]:
        assert refusal(user, password, lambda ch, queue=queue: ch.queue_purge(queue=queue)) is None
        assert depth(admin, queue) == 0


@pytest.mark.parametrize("user", sorted(READABLE))
def test_nfr_sec_05_client_cannot_use_management_api(passwords, user):
    assert management_status(user, passwords[user]) == 401


def test_nfr_sec_05_wrong_password_refused_then_connects_after_provisioning(passwords):
    with pytest.raises(ProbableAuthenticationError):
        connect("ticketing", "not-the-provisioned-password")

    # A client that starts before its user exists is refused, then connects once the loader has run.
    delete_user("ticketing")
    with pytest.raises(ProbableAuthenticationError):
        connect("ticketing", passwords["ticketing"])
    broker.load_definitions(admin_url(), management_url(), passwords)
    connect("ticketing", passwords["ticketing"]).close()


def test_nfr_sec_02_password_rotated_by_reprovisioning(passwords):
    rotated = broker.fresh_passwords()
    try:
        broker.load_definitions(admin_url(), management_url(), rotated)
        for user in READABLE:
            with pytest.raises(ProbableAuthenticationError):
                connect(user, passwords[user])
            connect(user, rotated[user]).close()
    finally:
        broker.load_definitions(admin_url(), management_url(), passwords)
