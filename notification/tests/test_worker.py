"""The event worker against a fake broker: acknowledgement after commit, rejection, bounded retries,
reconnection, health, signals and logs (FR-NOT-05, NFR-COM-05, NFR-COM-06, NFR-SEC-08, NFR-AVL-04,
NFR-OBS-01, NFR-OBS-03, NFR-OBS-04, NFR-COM-03; TD-002, TD-003, TD-005, TD-007 of
add-core-event-consumer)."""

import json
import logging
import os
import signal
import uuid

import pika
import pytest
from pika.exceptions import (
    AMQPConnectionError,
    ChannelClosedByBroker,
    NackError,
    ProbableAuthenticationError,
    StreamLostError,
)

from notification import worker as worker_module
from notification.events.service import Outcome, Result
from notification.worker import (
    BACKOFF_SECONDS,
    Worker,
    broker_parameters,
    handle_event,
    healthy,
    install_signal_handlers,
    main,
)
from platform_common import db
from platform_common.runtime import JsonFormatter
from testsupport.core_events import body, core_event

QUEUE = "notification.core-events.v1"
MAX_IDLE_TICKS = 200


class Method:
    def __init__(self, delivery_tag: int):
        self.delivery_tag = delivery_tag


class FakeBroker:
    """One queue with RabbitMQ's rules: unacknowledged messages return when their connection closes,
    a nack with requeue puts the message back, a reject without requeue drops it (to the DLQ).

    A confirmed publish to the retry exchange lands in `retried`; `publish_error` makes the next one
    fail as an unconfirmed publish does. `properties` holds a message's AMQP properties by body."""

    def __init__(self, *bodies: bytes):
        self.ready: list[bytes] = list(bodies)
        self.calls: list[tuple] = []
        self.next_tag = 0
        self.connections: list[FakeConnection] = []
        self.ack_error: Exception | None = None
        self.declare_error: Exception | None = None
        self.publish_error: Exception | None = None
        self.retried: list[tuple[bytes, object]] = []
        self.dead_lettered: list[bytes] = []
        self.properties: dict[bytes, object] = {}

    def connect(self) -> "FakeConnection":
        connection = FakeConnection(self)
        self.connections.append(connection)
        self.calls.append(("connect",))
        return connection


class FakeConnection:
    def __init__(self, broker: FakeBroker):
        self.broker = broker
        self.is_open = True
        self.unacked: dict[int, bytes] = {}
        self.sleeps: list[float] = []

    def channel(self) -> "FakeChannel":
        return FakeChannel(self)

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)

    def close(self) -> None:
        self.is_open = False
        self.broker.ready[:0] = list(self.unacked.values())
        self.unacked.clear()
        self.broker.calls.append(("close",))


class FakeChannel:
    def __init__(self, connection: FakeConnection):
        self.connection = connection
        self.broker = connection.broker

    def queue_declare(self, queue, passive=False, durable=False):
        if self.broker.declare_error is not None:
            raise self.broker.declare_error
        # A non-passive declare needs the configure right, which the worker's user lacks.
        self.broker.calls.append(("queue_declare", queue, "passive" if passive else "declare"))

    def basic_qos(self, prefetch_count):
        self.broker.calls.append(("basic_qos", prefetch_count))

    def confirm_delivery(self):
        self.broker.calls.append(("confirm_delivery",))

    def basic_publish(self, exchange, routing_key, body, properties, mandatory):
        self.broker.calls.append(
            ("publish", exchange, properties.headers["retry_count"], properties.expiration)
        )
        if self.broker.publish_error is not None:
            error, self.broker.publish_error = self.broker.publish_error, None
            raise error
        assert mandatory is True
        self.broker.retried.append((body, properties))

    def consume(self, queue, inactivity_timeout):
        self.broker.calls.append(("consume", queue, inactivity_timeout))
        idle_ticks = 0
        while True:
            if self.broker.ready and not self.connection.unacked:
                self.broker.next_tag += 1
                tag = self.broker.next_tag
                self.connection.unacked[tag] = self.broker.ready.pop(0)
                message = self.connection.unacked[tag]
                yield Method(tag), self.broker.properties.get(message), message
            else:
                idle_ticks += 1
                # A worker that never stops fails the test instead of hanging it.
                assert idle_ticks < MAX_IDLE_TICKS, "the worker did not stop"
                yield None, None, None

    def basic_ack(self, delivery_tag):
        if self.broker.ack_error is not None:
            error, self.broker.ack_error = self.broker.ack_error, None
            raise error
        self.connection.unacked.pop(delivery_tag)
        self.broker.calls.append(("ack", delivery_tag))

    def basic_reject(self, delivery_tag, requeue):
        message = self.connection.unacked.pop(delivery_tag)
        if not requeue:
            self.broker.dead_lettered.append(message)
        self.broker.calls.append(("reject", delivery_tag, requeue))

    def basic_nack(self, delivery_tag, requeue):
        message = self.connection.unacked.pop(delivery_tag)
        if requeue:
            self.broker.ready.insert(0, message)
        self.broker.calls.append(("nack", delivery_tag, requeue))

    def cancel(self):
        self.broker.calls.append(("cancel",))


class Handler:
    """Stands for handle_event: records each event and fails as told."""

    def __init__(self, broker: FakeBroker, failures: list[Exception] | None = None):
        self.broker = broker
        self.failures = list(failures or [])
        self.events = []

    def __call__(self, event):
        self.broker.calls.append(("handle", str(event.event_id)))
        if self.failures:
            raise self.failures.pop(0)
        self.events.append(event)
        if event.event_type == "core.account.deleted":
            return Result(
                Outcome.ACCOUNT_DATA_DELETED,
                {"subscriptions": 1, "notification_preferences": 1, "notifications": 4},
            )
        return Result(Outcome.ACCEPTED)


def make_worker(broker, handler, tmp_path, sleeps=None, **kwargs):
    recorded = sleeps if sleeps is not None else []
    return Worker(
        broker.connect,
        handler,
        sleep=recorded.append,
        heartbeat=tmp_path / "alive",
        idle_tick=0.01,
        stop_when_idle=True,
        **kwargs,
    )


def names(calls, *wanted):
    return [call for call in calls if call[0] in wanted]


def test_fr_not_05_event_acknowledged_only_after_commit(tmp_path):
    events = [core_event("core.trip.delayed"), core_event("core.stop.updated")]
    broker = FakeBroker(*(body(event) for event in events))
    handler = Handler(broker)

    status = make_worker(broker, handler, tmp_path).run()

    assert status == 0
    assert broker.calls[1:3] == [("queue_declare", QUEUE, "passive"), ("basic_qos", 1)]
    # handle_event commits before it returns; only then is the event acknowledged.
    assert names(broker.calls, "handle", "ack") == [
        ("handle", events[0]["event_id"]),
        ("ack", 1),
        ("handle", events[1]["event_id"]),
        ("ack", 2),
    ]
    assert broker.ready == [] and broker.connections[-1].unacked == {}


def test_nfr_sec_08_malformed_message_rejected_without_requeue(tmp_path, caplog):
    first, last = core_event("core.trip.delayed"), core_event("core.trip.cancelled")
    broker = FakeBroker(body(first), b"{not json", body(last))
    handler = Handler(broker)

    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert make_worker(broker, handler, tmp_path).run() == 0

    assert names(broker.calls, "handle", "ack", "reject") == [
        ("handle", first["event_id"]),
        ("ack", 1),
        ("reject", 2, False),
        ("handle", last["event_id"]),
        ("ack", 3),
    ]
    errors = [record.getMessage() for record in caplog.records if record.levelno == logging.ERROR]
    assert errors == ["Rejected a malformed message (event unknown): the body is not JSON"]


def without(fields: dict, name: str) -> dict:
    return {key: value for key, value in fields.items() if key != name}


CONTRACT_BREAKS = {
    "invalid envelope": (
        lambda event: without(event, "correlation_id"),
        "(envelope): required correlation_id",
    ),
    "invalid data": (
        lambda event: {**event, "data": without(event["data"], "trip_id")},
        "data: required trip_id",
    ),
    "unsupported version": (lambda event: {**event, "event_version": 2}, "event_version: const 1"),
}


@pytest.mark.parametrize("case", sorted(CONTRACT_BREAKS))
def test_nfr_com_03_event_that_breaks_its_contract_is_rejected_before_handling(
    case, tmp_path, caplog
):
    """The foundation requirement "Event contracts are validated at producer and consumer
    boundaries", checked on the worker: the contract error is explicit, and the event never reaches
    handle_event."""
    change, reason = CONTRACT_BREAKS[case]
    broken, last = change(core_event("core.trip.delayed")), core_event("core.trip.cancelled")
    broker = FakeBroker(body(broken), body(last))
    handler = Handler(broker)

    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert make_worker(broker, handler, tmp_path).run() == 0

    assert names(broker.calls, "handle", "ack", "reject") == [
        ("reject", 1, False),
        ("handle", last["event_id"]),
        ("ack", 2),
    ]
    errors = [record.getMessage() for record in caplog.records if record.levelno == logging.ERROR]
    assert errors == [f"Rejected a malformed message (event {broken['event_id']}): {reason}"]


def test_nfr_com_05_database_retried_with_backoff_then_requeued_and_exit(tmp_path, caplog):
    sent = core_event("core.trip.delayed")
    broker = FakeBroker(body(sent))
    handler = Handler(broker, [db.DependencyUnavailable("down")] * 5)
    sleeps: list[float] = []

    with caplog.at_level(logging.INFO, logger="notification.worker"):
        status = make_worker(broker, handler, tmp_path, sleeps).run()

    assert status == 1
    assert sleeps == list(BACKOFF_SECONDS) == [1, 2, 4, 8]
    assert names(broker.calls, "handle", "ack", "nack") == [("handle", sent["event_id"])] * 5 + [
        ("nack", 1, True)
    ]
    # The event is back in the queue for the restarted worker.
    assert broker.ready == [body(sent)]
    assert "the database is unavailable after 5 attempts" in caplog.records[-1].getMessage()


def test_nfr_com_05_database_back_within_the_retries(tmp_path):
    broker = FakeBroker(body(core_event("core.trip.delayed")))
    handler = Handler(broker, [db.DependencyUnavailable("down")] * 2)
    sleeps: list[float] = []

    assert make_worker(broker, handler, tmp_path, sleeps).run() == 0

    assert sleeps == [1, 2]
    assert names(broker.calls, "ack") == [("ack", 1)]


def test_nfr_com_05_broker_unreachable_retried_with_backoff_then_exit(tmp_path, caplog):
    attempts = []

    def unreachable():
        attempts.append(1)
        raise AMQPConnectionError("refused")

    sleeps: list[float] = []
    worker = Worker(unreachable, Handler(FakeBroker()), sleep=sleeps.append, heartbeat=None)

    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert worker.run() == 1

    assert len(attempts) == 5
    assert sleeps == [1, 2, 4, 8]
    assert caplog.records[-1].levelno == logging.ERROR


def test_nfr_avl_04_lost_connection_reconnects_and_resumes(tmp_path):
    sent = core_event("core.trip.delayed")
    broker = FakeBroker(body(sent), body(core_event("core.stop.updated")))
    # The connection drops while the first event is acknowledged, after its commit.
    broker.ack_error = StreamLostError("lost")
    handler = Handler(broker)

    assert make_worker(broker, handler, tmp_path).run() == 0

    assert len(broker.connections) == 2
    # Redelivered on the new connection; the processed record makes the second run a duplicate.
    assert [str(event.event_id) for event in handler.events][:2] == [sent["event_id"]] * 2
    assert names(broker.calls, "ack") == [("ack", 2), ("ack", 3)]
    assert broker.ready == []


def test_nfr_avl_04_connection_that_keeps_closing_exits(tmp_path, caplog):
    broker = FakeBroker()
    broker.declare_error = ChannelClosedByBroker(406, "PRECONDITION_FAILED")

    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert make_worker(broker, Handler(broker), tmp_path).run() == 1

    assert len(broker.connections) == 5
    assert all(not connection.is_open for connection in broker.connections)
    assert caplog.records[-1].getMessage() == "The broker keeps closing the connection; exiting."


def retried_message(event: dict, retries: int | None = None) -> tuple[bytes, pika.BasicProperties]:
    """A message as core publishes it, or as it comes back from the retry queue after `retries`."""
    headers = None if retries is None else {"retry_count": retries, "x-death": [{"count": 1}]}
    return body(event), pika.BasicProperties(
        content_type="application/json",
        delivery_mode=2,
        message_id=event["event_id"],
        correlation_id=event["correlation_id"],
        headers=headers,
    )


def broker_with(*messages: tuple[bytes, pika.BasicProperties]) -> FakeBroker:
    broker = FakeBroker(*(message for message, _ in messages))
    broker.properties = dict(messages)
    return broker


@pytest.mark.parametrize(
    ("retries", "expected_count", "expected_expiration"),
    [(None, 1, "1000"), (1, 2, "2000"), (2, 3, "4000"), (3, 4, "8000")],
)
def test_nfr_com_05_failed_event_retried_with_backoff_header(
    tmp_path, caplog, retries, expected_count, expected_expiration
):
    sent = core_event("core.trip.delayed", correlation_id="corr-retry")
    message, properties = retried_message(sent, retries)
    broker = broker_with((message, properties))
    handler = Handler(broker, [KeyError("bug")])

    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert make_worker(broker, handler, tmp_path).run() == 0

    # The confirmed copy first, then the acknowledgement of the original.
    assert names(broker.calls, "handle", "publish", "ack", "nack", "reject") == [
        ("handle", sent["event_id"]),
        ("publish", "notification.retry", expected_count, expected_expiration),
        ("ack", 1),
    ]
    [(copy_body, copy)] = broker.retried
    assert copy_body == message
    assert copy.delivery_mode == 2
    assert copy.message_id == sent["event_id"]
    assert copy.correlation_id == "corr-retry"
    assert copy.headers["retry_count"] == expected_count
    assert broker.ready == [] and broker.dead_lettered == []
    warning = caplog.records[-1]
    assert warning.levelno == logging.WARNING
    assert f"retry {expected_count} of 4" in warning.getMessage()
    assert warning.correlation_id == "corr-retry"


def test_nfr_com_05_event_dead_lettered_after_fourth_retry(tmp_path, caplog):
    sent = core_event("core.trip.delayed", correlation_id="corr-dlq")
    message, properties = retried_message(sent, retries=4)
    broker = broker_with((message, properties))
    handler = Handler(broker, [KeyError("bug")])

    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert make_worker(broker, handler, tmp_path).run() == 0

    assert names(broker.calls, "publish", "ack", "nack", "reject") == [("reject", 1, False)]
    assert broker.dead_lettered == [message]
    assert broker.retried == []
    line = json.loads(JsonFormatter().format(caplog.records[-1]))
    assert line["level"] == "ERROR"
    assert line["correlation_id"] == "corr-dlq"
    assert sent["event_id"] in line["message"] and "core.trip.delayed" in line["message"]
    assert "KeyError" in line["message"] and "all 5 attempts" in line["message"]


def test_nfr_avl_04_failing_event_does_not_block_queue(tmp_path):
    failing, valid = core_event("core.trip.delayed"), core_event("core.stop.updated")
    broker = broker_with(retried_message(failing), retried_message(valid))
    handler = Handler(broker, [KeyError("bug")])

    # The worker keeps consuming: the event behind the failing one is processed in the same run.
    assert make_worker(broker, handler, tmp_path).run() == 0

    assert [str(event.event_id) for event in handler.events] == [valid["event_id"]]
    assert names(broker.calls, "publish", "ack") == [
        ("publish", "notification.retry", 1, "1000"),
        ("ack", 1),
        ("ack", 2),
    ]
    assert len(broker.connections) == 1


def test_nfr_com_05_unconfirmed_retry_copy_requeues_original(tmp_path, caplog):
    sent = core_event("core.trip.delayed")
    broker = broker_with(retried_message(sent))
    broker.publish_error = NackError([])
    handler = Handler(broker, [KeyError("bug")])

    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert make_worker(broker, handler, tmp_path).run() == 0

    # No copy exists, so the original went back; the worker reconnected and processed it.
    assert names(broker.calls, "handle", "publish", "nack", "close", "connect", "ack") == [
        ("connect",),
        ("handle", sent["event_id"]),
        ("publish", "notification.retry", 1, "1000"),
        ("nack", 1, True),
        ("close",),
        ("connect",),
        ("handle", sent["event_id"]),
        ("ack", 2),
        ("close",),
    ]
    assert broker.retried == [] and broker.dead_lettered == []
    assert any(
        "the retry could not be scheduled" in record.getMessage() for record in caplog.records
    )


def test_nfr_com_05_database_outage_does_not_use_retry_path(tmp_path):
    sent = core_event("core.trip.delayed")
    broker = broker_with(retried_message(sent))
    handler = Handler(broker, [db.DependencyUnavailable("down")] * len(BACKOFF_SECONDS + (0,)))

    assert make_worker(broker, handler, tmp_path).run() == 1

    # Back in the queue with its full retry budget: no copy, no header written, no DLQ.
    assert names(broker.calls, "publish", "reject", "nack") == [("nack", 1, True)]
    assert broker.ready == [body(sent)]
    assert broker.retried == [] and broker.dead_lettered == []


def test_nfr_avl_04_unexpected_worker_error_exits_with_status_1(monkeypatch):
    # Anything the worker does not handle stops the process; the container then restarts it.
    monkeypatch.setenv("RABBITMQ_URL", "amqp://unused")
    monkeypatch.setenv("NOTIFICATION_DATABASE_URL", "postgresql://unused")
    monkeypatch.setattr(worker_module, "install_signal_handlers", lambda worker: None)

    def raising_run(self):
        raise KeyError("bug")

    monkeypatch.setattr(Worker, "run", raising_run)
    assert main([]) == 1


def test_nfr_obs_03_outcome_logged_with_correlation_id_and_without_account_id(tmp_path, caplog):
    account_id = str(uuid.uuid4())
    sent = core_event(
        "core.account.deleted", data={"account_id": account_id}, correlation_id="corr-acc"
    )
    rejected = core_event("core.account.deleted", data={"account_id": "x-" + account_id})
    rejected["correlation_id"] = "corr-bad"
    broker = FakeBroker(body(sent), body(rejected))

    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert make_worker(broker, Handler(broker), tmp_path).run() == 0

    lines = [json.loads(JsonFormatter().format(record)) for record in caplog.records]
    assert lines[0] == {
        "timestamp": lines[0]["timestamp"],
        "level": "INFO",
        "component": "notification",
        "correlation_id": "corr-acc",
        "message": f"core.account.deleted {sent['event_id']}: account data deleted:"
        " 1 subscriptions, 1 notification_preferences, 4 notifications",
    }
    assert lines[1]["level"] == "ERROR" and lines[1]["correlation_id"] == "corr-bad"
    assert rejected["event_id"] in lines[1]["message"]
    assert all(account_id not in line["message"] for line in lines)


def test_nfr_obs_04_heartbeat_touched_while_consuming(tmp_path):
    heartbeat = tmp_path / "alive"
    assert not healthy(heartbeat)

    broker = FakeBroker(body(core_event("core.trip.delayed")))
    make_worker(broker, Handler(broker), tmp_path).run()

    touched = heartbeat.stat().st_mtime
    assert healthy(heartbeat, now=lambda: touched + 14)
    assert not healthy(heartbeat, now=lambda: touched + 15)


def test_nfr_obs_04_restarting_into_the_same_failure_keeps_heartbeat_stale(tmp_path):
    heartbeat = tmp_path / "alive"
    heartbeat.touch()
    last_progress = heartbeat.stat().st_mtime - 60
    os.utime(heartbeat, (last_progress, last_progress))
    broker = FakeBroker(body(core_event("core.trip.delayed")))

    # The container restarts the worker, which gets the same event first and the same database.
    for _restart in range(2):
        handler = Handler(broker, [db.DependencyUnavailable("down")] * 5)
        assert make_worker(broker, handler, tmp_path).run() == 1

    assert heartbeat.stat().st_mtime == last_progress
    assert not healthy(heartbeat)


def test_nfr_avl_04_sigterm_stops_after_current_event(tmp_path):
    events = [core_event("core.trip.delayed"), core_event("core.trip.cancelled")]
    broker = FakeBroker(*(body(event) for event in events))
    handler = Handler(broker)
    worker = make_worker(broker, handler, tmp_path)
    worker.stop_when_idle = False
    original = handler.__call__

    def handle_then_sigterm(event):
        result = original(event)
        signal.raise_signal(signal.SIGTERM)
        return result

    previous = {signum: signal.getsignal(signum) for signum in (signal.SIGTERM, signal.SIGINT)}
    try:
        install_signal_handlers(worker)
        worker.handle = handle_then_sigterm
        assert worker.run() == 0
    finally:
        for signum, handler_before in previous.items():
            signal.signal(signum, handler_before)

    # The first event is finished and acknowledged; the second stays in the queue.
    assert names(broker.calls, "handle", "ack") == [("handle", events[0]["event_id"]), ("ack", 1)]
    assert broker.ready == [body(events[1])]
    assert ("cancel",) in broker.calls and not broker.connections[-1].is_open


def test_nfr_com_05_broker_connection_has_timeouts():
    parameters = broker_parameters("amqp://metro:secret@rabbitmq:5672/")

    assert parameters.socket_timeout == 2
    assert parameters.connection_attempts == 1
    assert parameters.blocked_connection_timeout == 30


def test_nfr_com_05_event_transaction_uses_delivery_budget(monkeypatch):
    captured = {}

    def refuse(url, component, statement_timeout_ms):
        captured.update(component=component, statement_timeout_ms=statement_timeout_ms)
        raise db.DependencyUnavailable("down")

    monkeypatch.setattr(worker_module.db, "connect", refuse)
    with pytest.raises(db.DependencyUnavailable):
        handle_event("postgresql://unused", object())

    assert captured == {"component": "notification", "statement_timeout_ms": 2000}


def test_nfr_obs_04_healthcheck_entry_point(tmp_path, monkeypatch):
    heartbeat = tmp_path / "alive"
    monkeypatch.setattr(worker_module, "HEARTBEAT_FILE", heartbeat)

    assert main(["--healthcheck"]) == 1
    heartbeat.touch()
    assert main(["--healthcheck"]) == 0


def test_nfr_com_05_missing_configuration_exits_without_connecting(monkeypatch, caplog):
    monkeypatch.delenv("RABBITMQ_URL", raising=False)
    monkeypatch.setenv("NOTIFICATION_DATABASE_URL", "postgresql://unused")
    monkeypatch.setattr(worker_module, "configure_logging", lambda component: None)

    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert main([]) == 1

    assert caplog.records[-1].getMessage() == (
        "Required environment variable RABBITMQ_URL is missing"
    )


def test_nfr_avl_04_closing_a_lost_connection_is_not_an_error():
    class Lost:
        is_open = True

        def close(self):
            raise StreamLostError("lost")

    worker_module.close(Lost())


def test_nfr_sec_05_worker_checks_queue_passively(tmp_path):
    """secure-broker-access TD-004: the worker only checks that its queue exists, so its broker user
    needs no configure right, which would also let it delete the queue."""
    broker = FakeBroker()

    make_worker(broker, Handler(broker), tmp_path).run()

    assert names(broker.calls, "queue_declare") == [("queue_declare", QUEUE, "passive")]


def test_nfr_sec_05_worker_exits_and_restarts_on_broker_auth_refusal(tmp_path, caplog):
    """secure-broker-access: a refused login is handled like an unreachable broker: retried with
    backoff, then the worker exits for its restart policy, logging neither URL nor password."""
    attempts = []

    def refused():
        attempts.append(1)
        raise ProbableAuthenticationError("amqp://notification:secret-password@rabbitmq:5672/")

    sleeps: list[float] = []
    worker = Worker(refused, Handler(FakeBroker()), sleep=sleeps.append, heartbeat=None)

    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert worker.run() == 1

    assert len(attempts) == 5
    assert sleeps == [1, 2, 4, 8]
    assert caplog.records[-1].levelno == logging.ERROR
    assert "secret-password" not in caplog.text and "amqp://" not in caplog.text
