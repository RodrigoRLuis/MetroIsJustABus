"""The event worker against a real RabbitMQ and PostgreSQL: no event lost while the worker is down
or restarting, none applied twice, stale and malformed events, account deletion, and delivery under
failures (FR-NOT-03 to FR-NOT-05, FR-ACC-05, NFR-COM-06, NFR-REL-01, NFR-REL-06, NFR-SEC-08,
NFR-OBS-01, NFR-TST-06; TD-003, TD-004, TD-005 of add-core-event-consumer; TD-002, TD-004, TD-005,
TD-007 of add-notification-matching-and-delivery; TD-005, TD-006 of
add-notification-time-windows)."""

import json
import logging
import threading
import uuid
from datetime import datetime, time, timedelta, timezone
from functools import partial

import pika
import psycopg
import pytest
from pika.exceptions import StreamLostError

from notification.events.repository import EventRepository
from notification.events.service import EventService
from notification.subscriptions.windows import DAYS, LISBON, TimeWindow
from notification.worker import Worker, broker_parameters, handle_event
from platform_common import db
from platform_common.runtime import JsonFormatter
from testsupport.core_events import body, core_event
from testsupport.notifications import insert_notification

pytestmark = pytest.mark.integration

UNREACHABLE_DATABASE = "postgresql://notification_app:secret@127.0.0.1:1/notification_db"


@pytest.fixture
def notification_db(database_factory):
    return database_factory("notification")


@pytest.fixture
def broker(rabbitmq_url):
    """A queue of the test's own: tests never share messages with each other or with core."""
    queue = f"notification-test-{uuid.uuid4().hex[:12]}"
    yield Broker(rabbitmq_url, queue)
    connection = pika.BlockingConnection(pika.URLParameters(rabbitmq_url))
    connection.channel().queue_delete(queue=queue)
    connection.close()


class Broker:
    def __init__(self, url: str, queue: str):
        self.url = url
        self.queue = queue

    def connect(self) -> pika.BlockingConnection:
        return pika.BlockingConnection(broker_parameters(self.url))

    def publish(self, *bodies: bytes) -> None:
        connection = pika.BlockingConnection(pika.URLParameters(self.url))
        channel = connection.channel()
        channel.queue_declare(queue=self.queue, durable=True)
        for message in bodies:
            channel.basic_publish(
                exchange="",
                routing_key=self.queue,
                body=message,
                properties=pika.BasicProperties(content_type="application/json", delivery_mode=2),
            )
        connection.close()

    def depth(self) -> int:
        connection = pika.BlockingConnection(pika.URLParameters(self.url))
        declared = connection.channel().queue_declare(queue=self.queue, durable=True, passive=True)
        connection.close()
        return declared.method.message_count


def worker(broker: Broker, database_url: str, tmp_path, connect=None, **kwargs) -> Worker:
    return Worker(
        connect or broker.connect,
        partial(handle_event, database_url),
        queue=broker.queue,
        heartbeat=tmp_path / "alive",
        idle_tick=0.2,
        stop_when_idle=True,
        **kwargs,
    )


def processed(database) -> set[str]:
    with database.connect_owner() as connection:
        rows = connection.execute("SELECT event_id FROM processed_events").fetchall()
    return {str(row[0]) for row in rows}


def outcomes(caplog) -> list[str]:
    return [
        record.getMessage().split(": ", 1)[1]
        for record in caplog.records
        if record.name == "notification.worker" and record.levelno == logging.INFO
    ]


def test_fr_not_05_events_published_while_worker_stopped_are_processed(
    broker, notification_db, tmp_path
):
    events = [
        core_event("core.trip.delayed"),
        core_event("core.stop.updated"),
        core_event("core.disruption.registered"),
    ]
    broker.publish(*(body(event) for event in events))
    assert broker.depth() == 3

    assert worker(broker, notification_db.app_url, tmp_path).run() == 0

    assert broker.depth() == 0
    assert processed(notification_db) == {event["event_id"] for event in events}


def test_fr_not_05_worker_restart_processes_remaining_events(broker, notification_db, tmp_path):
    events = [core_event("core.trip.delayed", data=None) for _ in range(5)]
    broker.publish(*(body(event) for event in events))
    first = worker(broker, notification_db.app_url, tmp_path)
    first.stop_when_idle = False
    handled = []

    def handle_two_then_stop(event):
        result = handle_event(notification_db.app_url, event)
        handled.append(event.event_id)
        if len(handled) == 2:
            first.stop.set()  # as SIGTERM does
        return result

    first.handle = handle_two_then_stop
    assert first.run() == 0
    assert len(processed(notification_db)) == 2
    assert broker.depth() == 3

    assert worker(broker, notification_db.app_url, tmp_path).run() == 0

    assert processed(notification_db) == {event["event_id"] for event in events}
    assert broker.depth() == 0


def test_fr_not_05_database_down_event_stays_in_queue(broker, notification_db, tmp_path, caplog):
    sent = core_event("core.trip.cancelled")
    broker.publish(body(sent))
    waits: list[float] = []

    with caplog.at_level(logging.INFO, logger="notification.worker"):
        status = worker(broker, UNREACHABLE_DATABASE, tmp_path, sleep=waits.append).run()

    assert status == 1
    assert waits == [1, 2, 4, 8]
    assert broker.depth() == 1
    assert "secret" not in caplog.text

    # The restarted worker, with the database back, processes it.
    assert worker(broker, notification_db.app_url, tmp_path).run() == 0
    assert processed(notification_db) == {sent["event_id"]}
    assert broker.depth() == 0


def test_nfr_com_06_duplicate_event_applied_once(broker, notification_db, tmp_path, caplog):
    sent = core_event("core.trip.cancelled")
    broker.publish(body(sent), body(sent))

    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert worker(broker, notification_db.app_url, tmp_path).run() == 0

    assert outcomes(caplog) == ["accepted, 0 notifications", "duplicate"]
    assert processed(notification_db) == {sent["event_id"]}
    assert broker.depth() == 0


class AckLosesConnection:
    """Wraps a real connection: the first acknowledgement, after the commit, finds it gone."""

    def __init__(self, connection: pika.BlockingConnection, state: dict):
        self._connection = connection
        self._state = state

    def __getattr__(self, name):
        return getattr(self._connection, name)

    def channel(self):
        return AckLosesChannel(self._connection.channel(), self._connection, self._state)


class AckLosesChannel:
    def __init__(self, channel, connection, state):
        self._channel = channel
        self._connection = connection
        self._state = state

    def __getattr__(self, name):
        return getattr(self._channel, name)

    def basic_ack(self, delivery_tag):
        if not self._state["lost"]:
            self._state["lost"] = True
            # The broker sees the connection close with the event unacknowledged and requeues it.
            self._connection.close()
            raise StreamLostError("connection lost before the acknowledgement")
        return self._channel.basic_ack(delivery_tag=delivery_tag)


def test_nfr_com_06_connection_lost_after_commit_not_applied_twice(
    broker, notification_db, tmp_path, caplog
):
    sent = core_event("core.trip.delayed")
    broker.publish(body(sent))
    state = {"lost": False}

    def connect():
        return AckLosesConnection(broker.connect(), state)

    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert worker(broker, notification_db.app_url, tmp_path, connect=connect).run() == 0

    assert state["lost"]
    # Committed once, delivered twice: the redelivery is a duplicate, then it is acknowledged.
    assert outcomes(caplog) == ["duplicate"]
    assert processed(notification_db) == {sent["event_id"]}
    with notification_db.connect_owner() as connection:
        assert connection.execute("SELECT count(*) FROM latest_changes").fetchone()[0] == 1
    assert broker.depth() == 0


def test_nfr_rel_06_older_event_after_newer_is_stale(broker, notification_db, tmp_path, caplog):
    trip = str(uuid.uuid4())
    cancelled = core_event("core.trip.cancelled", occurred_at="2026-12-07T10:05:00Z")
    delayed = core_event("core.trip.delayed", occurred_at="2026-12-07T10:00:00Z")
    cancelled["data"]["trip_id"] = delayed["data"]["trip_id"] = trip
    broker.publish(body(cancelled), body(delayed))

    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert worker(broker, notification_db.app_url, tmp_path).run() == 0

    assert outcomes(caplog) == ["accepted, 0 notifications", "stale"]
    with notification_db.connect_owner() as connection:
        newest = connection.execute(
            "SELECT occurred_at, event_id FROM latest_changes WHERE resource_id = %s", (trip,)
        ).fetchone()
    assert newest == (
        datetime(2026, 12, 7, 10, 5, tzinfo=timezone.utc),
        uuid.UUID(cancelled["event_id"]),
    )


class RejectsOnce:
    """Fails the test, instead of hanging it, if a rejected message ever comes back."""

    def __init__(self, connection: pika.BlockingConnection, rejected: list):
        self._connection = connection
        self._rejected = rejected

    def __getattr__(self, name):
        return getattr(self._connection, name)

    def channel(self):
        channel = self._connection.channel()
        reject = channel.basic_reject

        def basic_reject(delivery_tag, requeue):
            self._rejected.append(requeue)
            assert len(self._rejected) == 1, "a rejected message came back"
            return reject(delivery_tag=delivery_tag, requeue=requeue)

        channel.basic_reject = basic_reject
        return channel


def test_nfr_sec_08_malformed_message_does_not_block_queue(
    broker, notification_db, tmp_path, caplog
):
    first, last = core_event("core.stop.updated"), core_event("core.line.updated")
    broker.publish(body(first), b"{not json", body(last))
    rejected: list[bool] = []

    def connect():
        return RejectsOnce(broker.connect(), rejected)

    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert worker(broker, notification_db.app_url, tmp_path, connect=connect).run() == 0

    assert rejected == [False]
    assert processed(notification_db) == {first["event_id"], last["event_id"]}
    assert broker.depth() == 0
    errors = [record.getMessage() for record in caplog.records if record.levelno == logging.ERROR]
    assert errors == ["Rejected a malformed message (event unknown): the body is not JSON"]


def test_fr_acc_05_account_deletion_through_the_queue(broker, notification_db, tmp_path, caplog):
    ana, rui = uuid.uuid4(), uuid.uuid4()
    with notification_db.connect_app(autocommit=True) as connection:
        for account in (ana, rui):
            connection.execute(
                "INSERT INTO subscriptions (account_id, target_type, target_id)"
                " VALUES (%s, 'trip', %s)",
                (account, uuid.uuid4()),
            )
            connection.execute(
                "INSERT INTO notification_preferences (account_id, event_types)"
                " VALUES (%s, ARRAY['cancellation'])",
                (account,),
            )
            connection.execute(
                "INSERT INTO notification_time_windows"
                " (account_id, position, days, start_time, end_time)"
                " VALUES (%s, 0, ARRAY['mon'], '07:00', '09:30')",
                (account,),
            )
            insert_notification(connection, account, datetime(2026, 12, 7, tzinfo=timezone.utc))
    deleted = core_event("core.account.deleted", data={"account_id": str(ana)})
    broker.publish(body(deleted))

    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert worker(broker, notification_db.app_url, tmp_path).run() == 0

    with notification_db.connect_owner() as connection:
        remaining = connection.execute(
            "SELECT account_id FROM subscriptions UNION ALL"
            " SELECT account_id FROM notification_preferences UNION ALL"
            " SELECT account_id FROM notification_time_windows UNION ALL"
            " SELECT account_id FROM notifications"
        ).fetchall()
    assert [row[0] for row in remaining] == [rui, rui, rui, rui]
    assert outcomes(caplog) == [
        "account data deleted: 1 subscriptions, 1 notification_preferences,"
        " 1 notification_time_windows, 1 notifications"
    ]
    assert str(ana) not in caplog.text


def subscribe(database, account: uuid.UUID, target_type: str, target_id: str) -> None:
    with database.connect_app(autocommit=True) as connection:
        connection.execute(
            "INSERT INTO subscriptions (account_id, target_type, target_id) VALUES (%s, %s, %s)",
            (account, target_type, target_id),
        )


def notified(database) -> list[tuple[uuid.UUID, str, str]]:
    """Every stored notification: (account, change type, event id)."""
    with database.connect_owner() as connection:
        rows = connection.execute(
            "SELECT account_id, change_type, event_id FROM notifications"
        ).fetchall()
    return sorted((account, change_type, str(event_id)) for account, change_type, event_id in rows)


def uncaused_trip_event(event_type: str, **kwargs) -> dict:
    """A trip event of a trip of its own, changed by staff rather than by a disruption."""
    sent = core_event(event_type, **kwargs)
    sent["data"].pop("cause_disruption_id", None)
    sent["data"]["trip_id"] = str(uuid.uuid4())
    return sent


class DeliveryLosesConnection(EventRepository):
    def deliver(self, *args):
        raise psycopg.OperationalError("connection lost")


def test_fr_not_04_database_down_change_delivered_once_after_recovery(
    broker, notification_db, tmp_path
):
    ana = uuid.uuid4()
    sent = uncaused_trip_event("core.trip.cancelled")
    subscribe(notification_db, ana, "trip", sent["data"]["trip_id"])
    broker.publish(body(sent))
    waits: list[float] = []

    def handle_while_database_drops(event):
        # The database goes away during the delivery statement, after the processed record and
        # the stale check of the same transaction.
        with db.connect(notification_db.app_url, "notification") as connection:
            return EventService(DeliveryLosesConnection(connection)).handle(event)

    failing = worker(broker, notification_db.app_url, tmp_path, sleep=waits.append)
    failing.handle = handle_while_database_drops
    assert failing.run() == 1

    # Every attempt rolled back whole: nothing is recorded, and the change waits in the queue.
    assert waits == [1, 2, 4, 8]
    assert broker.depth() == 1
    assert processed(notification_db) == set()
    assert notified(notification_db) == []

    assert worker(broker, notification_db.app_url, tmp_path).run() == 0
    assert worker(broker, notification_db.app_url, tmp_path).run() == 0

    assert notified(notification_db) == [(ana, "core.trip.cancelled", sent["event_id"])]
    assert broker.depth() == 0


class StoresThenLosesConnection(EventRepository):
    """Reads the matched passengers and stores their notifications, then fails before the commit."""

    def deliver(self, *args):
        super().deliver(*args)
        raise psycopg.OperationalError("connection lost")


def test_nfr_rel_01_database_fails_before_commit_held_notification_stored_once(
    broker, notification_db, tmp_path
):
    ana, rui = uuid.uuid4(), uuid.uuid4()
    sent = uncaused_trip_event("core.trip.cancelled")
    for account in (ana, rui):
        subscribe(notification_db, account, "trip", sent["data"]["trip_id"])
    with notification_db.connect_app(autocommit=True) as connection:
        window = TimeWindow(("tue",), time(7, 0), time(9, 30))
        connection.execute(
            "INSERT INTO notification_time_windows"
            " (account_id, position, days, start_time, end_time) VALUES (%s, 0, %s, %s, %s)",
            (ana, list(window.days), window.start, window.end),
        )
    broker.publish(body(sent))
    # Tuesday 2036-12-02 at 06:30 in Lisbon (UTC+0), after the database's clock: Ana's window
    # opens at 07:00, and Rui has none.
    moment = datetime(2036, 12, 2, 6, 30, tzinfo=timezone.utc)
    waits: list[float] = []

    def handle_with(repository):
        def handle(event):
            with db.connect(notification_db.app_url, "notification") as connection:
                return EventService(repository(connection), clock=lambda: moment).handle(event)

        return handle

    failing = worker(broker, notification_db.app_url, tmp_path, sleep=waits.append)
    failing.handle = handle_with(StoresThenLosesConnection)
    assert failing.run() == 1

    # The stored notifications rolled back with the processed record; the change waits in the queue.
    assert waits == [1, 2, 4, 8]
    assert broker.depth() == 1
    assert processed(notification_db) == set()
    assert notified(notification_db) == []

    for _ in range(2):
        recovered = worker(broker, notification_db.app_url, tmp_path)
        recovered.handle = handle_with(EventRepository)
        assert recovered.run() == 0

    with notification_db.connect_owner() as connection:
        stored = dict(
            connection.execute("SELECT account_id, delivered_at FROM notifications").fetchall()
        )
    assert sorted(stored) == sorted([ana, rui])
    assert stored[ana] == datetime(2036, 12, 2, 7, 0, tzinfo=timezone.utc)
    assert stored[rui] < moment
    assert broker.depth() == 0


def test_nfr_rel_01_redelivery_after_commit_delivers_no_second_notification(
    broker, notification_db, tmp_path, caplog
):
    ana = uuid.uuid4()
    sent = uncaused_trip_event("core.trip.delayed")
    subscribe(notification_db, ana, "line", sent["data"]["line_id"])
    broker.publish(body(sent))
    state = {"lost": False}

    def connect():
        return AckLosesConnection(broker.connect(), state)

    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert worker(broker, notification_db.app_url, tmp_path, connect=connect).run() == 0

    # Delivered and committed once; the redelivery after the lost acknowledgement is a duplicate.
    assert state["lost"]
    assert outcomes(caplog) == ["duplicate"]
    assert notified(notification_db) == [(ana, "core.trip.delayed", sent["event_id"])]
    assert broker.depth() == 0


def test_fr_not_05_restart_mid_queue_delivers_each_change_once(broker, notification_db, tmp_path):
    ana = uuid.uuid4()
    events = [uncaused_trip_event("core.trip.delayed") for _ in range(5)]
    subscribe(notification_db, ana, "line", events[0]["data"]["line_id"])
    broker.publish(*(body(event) for event in events))
    first = worker(broker, notification_db.app_url, tmp_path)
    first.stop_when_idle = False
    handled = []

    def handle_two_then_stop(event):
        result = handle_event(notification_db.app_url, event)
        handled.append(event.event_id)
        if len(handled) == 2:
            first.stop.set()  # as SIGTERM does
        return result

    first.handle = handle_two_then_stop
    assert first.run() == 0
    assert len(notified(notification_db)) == 2
    assert broker.depth() == 3

    assert worker(broker, notification_db.app_url, tmp_path).run() == 0

    assert notified(notification_db) == sorted(
        (ana, "core.trip.delayed", event["event_id"]) for event in events
    )
    assert broker.depth() == 0


def test_fr_not_03_trip_event_caused_by_disruption_adds_no_notification(
    broker, notification_db, tmp_path, caplog
):
    ana = uuid.uuid4()
    disruption = core_event("core.disruption.registered")
    # The example's trip event carries the disruption as its cause; the disruption names the trip.
    cancelled = core_event("core.trip.cancelled")
    cancelled["data"]["cause_disruption_id"] = disruption["data"]["disruption_id"]
    trip_id = cancelled["data"]["trip_id"]
    disruption["data"]["trip_ids"] = [trip_id]
    subscribe(notification_db, ana, "trip", trip_id)
    subscribe(notification_db, ana, "line", cancelled["data"]["line_id"])
    # The trip event arrives first: the order does not matter (TD-002).
    broker.publish(body(cancelled), body(disruption))

    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert worker(broker, notification_db.app_url, tmp_path).run() == 0

    assert outcomes(caplog) == ["accepted, 0 notifications", "accepted, 1 notification"]
    assert notified(notification_db) == [
        (ana, "core.disruption.registered", disruption["event_id"])
    ]


def test_nfr_obs_01_accepted_change_logged_with_count_without_account_ids(
    broker, notification_db, tmp_path, caplog
):
    ana, rui = uuid.uuid4(), uuid.uuid4()
    sent = uncaused_trip_event("core.trip.delayed", correlation_id="corr-delivery")
    subscribe(notification_db, ana, "trip", sent["data"]["trip_id"])
    subscribe(notification_db, rui, "stop", sent["data"]["stops"][0]["stop_id"])
    broker.publish(body(sent))

    with caplog.at_level(logging.DEBUG):
        assert worker(broker, notification_db.app_url, tmp_path).run() == 0

    lines = [
        json.loads(JsonFormatter().format(record))
        for record in caplog.records
        if record.name == "notification.worker"
    ]
    assert lines == [
        {
            "timestamp": lines[0]["timestamp"],
            "level": "INFO",
            "component": "notification",
            "correlation_id": "corr-delivery",
            "message": f"core.trip.delayed {sent['event_id']}: accepted, 2 notifications",
        }
    ]
    for account in (ana, rui):
        assert str(account) not in caplog.text


def test_nfr_obs_01_held_count_logged_without_account_ids(
    broker, notification_db, tmp_path, caplog
):
    ana, rui, eva = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    sent = uncaused_trip_event("core.trip.delayed", correlation_id="corr-held")
    for account in (ana, rui, eva):
        subscribe(notification_db, account, "trip", sent["data"]["trip_id"])
    # Ana's only window is two days from today in Lisbon, so the worker's own clock finds her
    # outside it: the production wiring, with no injected clock.
    later = DAYS[(datetime.now(LISBON).weekday() + 2) % 7]
    with notification_db.connect_app(autocommit=True) as connection:
        connection.execute(
            "INSERT INTO notification_time_windows"
            " (account_id, position, days, start_time, end_time)"
            " VALUES (%s, 0, %s, '12:00', '12:30')",
            (ana, [later]),
        )
    broker.publish(body(sent))

    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert worker(broker, notification_db.app_url, tmp_path).run() == 0

    assert outcomes(caplog) == ["accepted, 3 notifications, 1 held"]
    for account in (ana, rui, eva):
        assert str(account) not in caplog.text
    with notification_db.connect_owner() as connection:
        held = connection.execute(
            "SELECT delivered_at - now() FROM notifications WHERE account_id = %s", (ana,)
        ).fetchone()[0]
    assert timedelta(days=1) < held < timedelta(days=3)


# --- Bounded retry through the real topology (add-event-delivery-retries TD-005, TD-006) ------
# These tests use the declarative queues themselves: the retry policy returns an expired copy to
# notification.core-events.v1 by name, so a private queue cannot stand in for it.

TOPOLOGY_QUEUES = tuple(
    f"{consumer}.core-events.v1{suffix}"
    for consumer in ("ticketing", "notification")
    for suffix in ("", ".retry", ".dlq")
)
NOTIFICATION_QUEUE = "notification.core-events.v1"
# Milliseconds instead of 1, 2, 4 and 8 s: the cycle is the same, the test does not wait.
FAST_RETRIES = (0.02, 0.02, 0.02, 0.02)
# A worker that never reaches its stop condition fails the test instead of hanging it.
GUARD_SECONDS = 20


class Topology:
    def __init__(self, url: str):
        self.url = url

    def connect(self) -> pika.BlockingConnection:
        return pika.BlockingConnection(broker_parameters(self.url))

    def purge(self) -> None:
        connection = pika.BlockingConnection(pika.URLParameters(self.url))
        channel = connection.channel()
        for queue in TOPOLOGY_QUEUES:
            channel.queue_purge(queue=queue)
        connection.close()

    def publish(self, message: bytes) -> None:
        connection = pika.BlockingConnection(pika.URLParameters(self.url))
        connection.channel().basic_publish(
            exchange="",
            routing_key=NOTIFICATION_QUEUE,
            body=message,
            properties=pika.BasicProperties(content_type="application/json", delivery_mode=2),
        )
        connection.close()

    def depths(self) -> dict[str, int]:
        connection = pika.BlockingConnection(pika.URLParameters(self.url))
        channel = connection.channel()
        depths = {
            queue: channel.queue_declare(queue=queue, passive=True).method.message_count
            for queue in TOPOLOGY_QUEUES
        }
        connection.close()
        return depths

    def dead_lettered(self) -> list[tuple]:
        connection = pika.BlockingConnection(pika.URLParameters(self.url))
        channel = connection.channel()
        messages = []
        while True:
            method, properties, message = channel.basic_get(
                queue=f"{NOTIFICATION_QUEUE}.dlq", auto_ack=True
            )
            if method is None:
                break
            messages.append((properties, message))
        connection.close()
        return messages


@pytest.fixture
def topology(rabbitmq_url):
    topology = Topology(rabbitmq_url)
    topology.purge()
    yield topology
    topology.purge()


def retrying_worker(topology: Topology, handle, tmp_path, connect=None) -> Worker:
    """A worker on notification's real queue that stops when the test says so, or at the guard."""
    retrying = Worker(
        connect or topology.connect,
        handle,
        heartbeat=tmp_path / "alive",
        idle_tick=0.05,
        retry_delays=FAST_RETRIES,
    )
    guard = threading.Timer(GUARD_SECONDS, retrying.stop.set)
    guard.daemon = True
    guard.start()
    retrying.guard = guard
    return retrying


def run_until_stopped(retrying: Worker) -> int:
    status = retrying.run()
    assert retrying.guard.is_alive(), "the worker only stopped at the guard"
    retrying.guard.cancel()
    return status


def test_nfr_com_05_event_fails_once_then_processed_once(
    topology, notification_db, tmp_path, caplog
):
    sent = core_event("core.trip.delayed")
    topology.publish(body(sent))
    calls = []

    def fails_once(event):
        calls.append(event.event_id)
        if len(calls) == 1:
            raise RuntimeError("bug on the first attempt")
        result = handle_event(notification_db.app_url, event)
        retrying.stop.set()
        return result

    retrying = retrying_worker(topology, fails_once, tmp_path)
    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert run_until_stopped(retrying) == 0

    # Back from the retry queue with its count: the second attempt applied it, once.
    assert len(calls) == 2
    assert outcomes(caplog) == ["accepted, 0 notifications"]
    assert processed(notification_db) == {sent["event_id"]}
    assert set(topology.depths().values()) == {0}


def test_nfr_com_05_failing_event_reaches_notification_dlq_only(
    topology, notification_db, tmp_path, caplog
):
    sent = core_event("core.trip.cancelled")
    topology.publish(body(sent))
    attempts = []

    def always_fails(event):
        attempts.append(event.event_id)
        if len(attempts) == 1 + len(FAST_RETRIES):
            # The last attempt: the worker rejects the event, then sees the stop.
            retrying.stop.set()
        raise RuntimeError("bug")

    retrying = retrying_worker(topology, always_fails, tmp_path)
    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert run_until_stopped(retrying) == 0

    assert len(attempts) == 5
    [(properties, message)] = topology.dead_lettered()
    assert message == body(sent)
    assert properties.headers["retry_count"] == 4
    # Only notification's DLQ: ticketing's queues never saw a copy of the retries.
    assert set(topology.depths().values()) == {0}
    assert processed(notification_db) == set()
    # The worker's lines only: pika logs at ERROR on its own when a connection drops.
    errors = [
        record
        for record in caplog.records
        if record.name == "notification.worker" and record.levelno == logging.ERROR
    ]
    assert len(errors) == 1 and "all 5 attempts" in errors[0].getMessage()


def test_nfr_com_06_stop_after_retry_copy_applies_once(
    topology, notification_db, tmp_path, caplog
):
    sent = core_event("core.trip.delayed")
    topology.publish(body(sent))
    state = {"lost": False}
    calls = []

    def fails_once(event):
        calls.append(event.event_id)
        if len(calls) == 1:
            raise RuntimeError("bug on the first attempt")
        result = handle_event(notification_db.app_url, event)
        if len(calls) == 3:
            retrying.stop.set()
        return result

    def connect():
        # The acknowledgement after the confirmed copy finds the connection gone.
        return AckLosesConnection(topology.connect(), state)

    retrying = retrying_worker(topology, fails_once, tmp_path, connect=connect)
    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert run_until_stopped(retrying) == 0

    assert state["lost"]
    # The requeued original and the returned copy were both delivered; one effect.
    assert len(calls) == 3
    assert outcomes(caplog) == ["accepted, 0 notifications", "duplicate"]
    assert processed(notification_db) == {sent["event_id"]}
    assert set(topology.depths().values()) == {0}
