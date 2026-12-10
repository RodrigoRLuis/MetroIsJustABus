"""Core's outbox relay with an in-memory outbox and broker (add-event-publishing TD-002; the publish
rules of add-event-delivery-retries TD-002 to TD-004). No real sleep or clock: the worker is driven
through simulated time.

Requirements: NFR-REL-02, NFR-COM-05, NFR-COM-06, NFR-AVL-02.
"""

import json
import logging
import socket
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pytest
from pika.exceptions import (
    AMQPConnectionError,
    ConnectionBlockedTimeout,
    NackError,
    ProbableAuthenticationError,
    StreamLostError,
    UnroutableError,
)

from core.database import DependencyUnavailable
from core.relay import RUN_LIMIT, OutboxRelay, PublishFailed, broker_parameters
from core.worker import UNHEALTHY_AFTER_FAILURES, Worker
from platform_common.runtime import JsonFormatter
from testsupport.core_events import core_event
from testsupport.worker import drive

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


class FakeOutboxDatabase:
    """outbox_events in memory, with the transaction semantics the relay relies on: marks become
    visible only on commit, and a failure inside the block rolls them back."""

    def __init__(self, *events):
        self.rows = {event["event_id"]: dict(event, published_at=None) for event in events}
        self.calls: list[tuple] = []
        self.unavailable = 0
        self.fail_on_mark: BaseException | None = None

    def pending(self) -> list[str]:
        rows = [row for row in self.rows.values() if row["published_at"] is None]
        return [row["event_id"] for row in sorted(rows, key=lambda row: row["occurred_at"])]

    @contextmanager
    def connect(self):
        if self.unavailable:
            self.unavailable -= 1
            raise DependencyUnavailable("The core database is unavailable.")
        transaction = FakeTransaction(self)
        yield transaction
        for event_id, at in transaction.marks:
            self.rows[event_id]["published_at"] = at
        self.calls.append(("commit",))


class FakeTransaction:
    def __init__(self, database: FakeOutboxDatabase):
        self.database = database
        self.marks: list[tuple[str, datetime]] = []

    def execute(self, sql: str, params: tuple = ()):
        if sql.lstrip().startswith("SELECT"):
            pending = self.database.pending()
            row = self.database.rows[pending[0]] if pending else None
            # The claim locks its row; the lag check reads the oldest row's identity only.
            return FakeCursor(row, claim="FOR UPDATE" in sql)
        if self.database.fail_on_mark is not None:
            raise self.database.fail_on_mark
        at, event_id = params
        self.database.calls.append(("mark", event_id))
        self.marks.append((event_id, at))
        return FakeCursor(None)


class FakeCursor:
    def __init__(self, row: dict | None, claim: bool = True):
        self.row = row
        self.claim = claim

    def fetchone(self):
        if self.row is None:
            return None
        row = self.row
        occurred_at = datetime.fromisoformat(row["occurred_at"].replace("Z", "+00:00"))
        if not self.claim:
            return (uuid.UUID(row["event_id"]), row["correlation_id"], occurred_at)
        return (
            uuid.UUID(row["event_id"]),
            row["event_type"],
            row["event_version"],
            occurred_at,
            row["producer"],
            row["correlation_id"],
            row["data"],
        )


class FakeBroker:
    """Connections whose publish answers come from a script: None confirms, an exception fails."""

    def __init__(self, calls: list[tuple], publish_errors=(), connect_errors=0):
        self.calls = calls
        self.publish_errors = list(publish_errors)
        self.connect_errors = connect_errors
        self.published: list[dict] = []
        self.properties: list = []
        self.connections: list[FakeConnection] = []

    def connect(self):
        if self.connect_errors:
            self.connect_errors -= 1
            self.calls.append(("connect-refused",))
            raise AMQPConnectionError("refused")
        connection = FakeConnection(self)
        self.connections.append(connection)
        return connection


class FakeConnection:
    def __init__(self, broker: FakeBroker):
        self.broker = broker
        self.is_open = True

    def channel(self):
        return FakeChannel(self.broker)

    def close(self):
        self.is_open = False

    def sleep(self, seconds):
        raise AssertionError("tests drive the worker through simulated time")


class FakeChannel:
    def __init__(self, broker: FakeBroker):
        self.broker = broker

    def confirm_delivery(self):
        self.broker.calls.append(("confirm_delivery",))

    def basic_publish(self, exchange, routing_key, body, properties, mandatory):
        event = json.loads(body)
        self.broker.calls.append(("publish", event["event_id"]))
        error = self.broker.publish_errors.pop(0) if self.broker.publish_errors else None
        if error is not None:
            raise error
        self.broker.published.append(event)
        self.broker.properties.append(properties)


def event_at(occurred_at: str, event_type: str = "core.trip.delayed") -> dict:
    return core_event(event_type, occurred_at=occurred_at, correlation_id=f"corr-{occurred_at}")


def make(database, broker) -> OutboxRelay:
    return OutboxRelay(
        database.connect, broker.connect, lambda: NOW, error_after=UNHEALTHY_AFTER_FAILURES
    )


def run_worker(relay: OutboxRelay, tmp_path, seconds: float) -> list[float]:
    """Run the relay in a worker for the given simulated seconds; the offsets of its runs."""
    runs: list[datetime] = []
    run_once = relay.run_once

    def recorded(now):
        runs.append(now)
        return run_once(now)

    relay.run_once = recorded
    worker = Worker([relay], lambda: NOW, heartbeat_file=tmp_path / "alive")
    drive(worker, NOW, NOW + timedelta(seconds=seconds))
    return [(run - NOW).total_seconds() for run in runs]


def attempt(relay: OutboxRelay, seconds: float = 0) -> bool | Exception:
    """A run at NOW + seconds: its answer, or the error it raised to the worker."""
    try:
        return relay.run_once(NOW + timedelta(seconds=seconds))
    except Exception as error:
        return error


def test_nfr_rel_02_event_marked_published_only_after_confirm():
    event = event_at("2026-12-08T10:00:00Z")
    database = FakeOutboxDatabase(event)
    broker = FakeBroker(database.calls)

    assert make(database, broker).run_once(NOW) is False

    calls = [call for call in database.calls if call[0] in ("publish", "mark", "commit")]
    # From the publish on: the lag check's read transaction commits before it.
    start = calls.index(("publish", event["event_id"]))
    assert calls[start:start + 3] == [
        ("publish", event["event_id"]),
        ("mark", event["event_id"]),
        ("commit",),
    ]
    assert ("confirm_delivery",) in database.calls
    assert database.rows[event["event_id"]]["published_at"] == NOW
    assert [published["event_id"] for published in broker.published] == [event["event_id"]]


def test_nfr_rel_02_broker_return_leaves_event_pending():
    event = event_at("2026-12-08T10:00:00Z")
    database = FakeOutboxDatabase(event)
    broker = FakeBroker(database.calls, publish_errors=[UnroutableError([])])

    with pytest.raises(PublishFailed):
        make(database, broker).run_once(NOW)

    assert database.pending() == [event["event_id"]]
    assert broker.published == []
    assert ("mark", event["event_id"]) not in database.calls


def test_nfr_rel_02_pass_stops_at_first_failure():
    first = event_at("2026-12-08T10:00:00Z")
    second = event_at("2026-12-08T10:05:00Z")
    database = FakeOutboxDatabase(second, first)
    broker = FakeBroker(database.calls, publish_errors=[NackError([])] * 5)
    relay = make(database, broker)

    assert all(isinstance(attempt(relay), PublishFailed) for _ in range(5))

    # Every attempt was for the oldest event; the newer one was never published before it.
    attempts = [call[1] for call in database.calls if call[0] == "publish"]
    assert attempts == [first["event_id"]] * 5
    assert database.pending() == [first["event_id"], second["event_id"]]


def test_nfr_com_06_restart_after_confirm_republishes_same_event_id():
    event = event_at("2026-12-08T10:00:00Z")
    database = FakeOutboxDatabase(event)
    broker = FakeBroker(database.calls)
    # The process dies after the confirm and before the mark commits.
    database.fail_on_mark = SystemExit(137)

    with pytest.raises(SystemExit):
        make(database, broker).run_once(NOW)
    assert database.pending() == [event["event_id"]]

    database.fail_on_mark = None
    assert make(database, broker).run_once(NOW) is False

    # Published twice with the same identity: consumers deduplicate on event_id.
    assert [published["event_id"] for published in broker.published] == [event["event_id"]] * 2
    assert database.pending() == []


def test_nfr_com_05_relay_retries_with_backoff_then_publishes(tmp_path):
    event = event_at("2026-12-08T10:00:00Z")
    database = FakeOutboxDatabase(event)
    broker = FakeBroker(database.calls, connect_errors=2)

    runs = run_worker(make(database, broker), tmp_path, seconds=3)

    # Retried after 1 and 2 s, published on the third attempt.
    assert runs == [0, 1, 3]
    assert database.pending() == []


def test_nfr_com_05_broker_connection_attempt_and_block_bounded():
    parameters = broker_parameters("amqp://core:unused@rabbitmq:5672/")

    # At most 2 s per connection attempt, and a publish blocked for 30 s fails.
    assert parameters.socket_timeout == 2
    assert parameters.blocked_connection_timeout == 30
    # One attempt per run: the retries are the worker's, with its backoff.
    assert parameters.connection_attempts == 1


def test_nfr_com_05_blocked_or_lost_connection_before_confirm_retried(tmp_path):
    # What BlockingConnection raises from basic_publish while it waits for the confirm: the broker
    # kept publishing blocked past blocked_connection_timeout, or the connection dropped.
    event = event_at("2026-12-08T10:00:00Z")
    database = FakeOutboxDatabase(event)
    broker = FakeBroker(
        database.calls, publish_errors=[ConnectionBlockedTimeout(), StreamLostError("lost")]
    )

    runs = run_worker(make(database, broker), tmp_path, seconds=3)

    assert runs == [0, 1, 3]
    # Pending after each failure, then published on the third connection.
    assert [call[1] for call in database.calls if call[0] == "publish"] == [event["event_id"]] * 3
    assert len(broker.connections) == 3
    assert database.pending() == []


def test_nfr_com_05_database_unavailable_retried_with_backoff(tmp_path):
    event = event_at("2026-12-08T10:00:00Z")
    database = FakeOutboxDatabase(event)
    database.unavailable = 3

    runs = run_worker(make(database, FakeBroker(database.calls)), tmp_path, seconds=7)

    assert runs == [0, 1, 3, 7]
    assert database.pending() == []


def test_nfr_com_05_relay_keeps_retrying_with_event_pending(tmp_path, caplog):
    event = event_at("2026-12-08T10:00:00Z")
    database = FakeOutboxDatabase(event)
    broker = FakeBroker(database.calls, publish_errors=[NackError([])] * 100)

    with caplog.at_level(logging.INFO, logger="core.relay"):
        runs = run_worker(make(database, broker), tmp_path, seconds=60)

    # 1, 2, 4 and 8 s, then every 8 s, instead of exiting after the 5th attempt as #122 did.
    assert runs == [0, 1, 3, 7, 15, 23, 31, 39, 47, 55]
    assert database.pending() == [event["event_id"]]
    # Each failure reconnected: a confirm failure may leave the channel unusable.
    assert len(broker.connections) == len(runs)
    assert all(not connection.is_open for connection in broker.connections)
    lines = [
        json.loads(JsonFormatter().format(record))
        for record in caplog.records
        if record.name == "core.relay" and record.getMessage().startswith("Publishing core.")
    ]
    # Every failure names the event; a warning at first, an error from the 5th in a row.
    assert [line["level"] for line in lines] == ["WARNING"] * 4 + ["ERROR"] * 6
    for line in lines:
        assert line["component"] == "core"
        assert line["correlation_id"] == event["correlation_id"]
        assert event["event_id"] in line["message"]
        assert "core.trip.delayed" in line["message"]
        assert "NackError" in line["message"]
    assert "amqp://" not in caplog.text and "postgresql://" not in caplog.text


def test_nfr_com_05_unresolvable_broker_is_an_outage(tmp_path, caplog):
    # Found by the local stack check of task 5.3: with the broker's container stopped, its name
    # no longer resolves and pika raises socket.gaierror, an OSError, not an AMQPError.
    class UnresolvableBroker(FakeBroker):
        def connect(self):
            raise socket.gaierror(-3, "Temporary failure in name resolution")

    database = FakeOutboxDatabase(event_at("2026-12-08T10:00:00Z"))
    relay = make(database, UnresolvableBroker(database.calls))

    with caplog.at_level(logging.INFO):
        run_worker(relay, tmp_path, seconds=0)

    [failure] = [
        record for record in caplog.records if record.getMessage().startswith("Task outbox-relay")
    ]
    # Logged as an outage, a warning at first, not as a bug.
    assert failure.levelno == logging.WARNING
    assert "AMQPConnectionError" in failure.getMessage()
    assert any(
        "The broker is unreachable (gaierror)" in record.getMessage() for record in caplog.records
    )
    assert len(database.pending()) == 1


def test_nfr_com_05_relay_success_resets_failure_level():
    first = event_at("2026-12-08T10:00:00Z")
    database = FakeOutboxDatabase(first)
    broker = FakeBroker(database.calls, publish_errors=[NackError([])] * 4)
    relay = make(database, broker)

    for _ in range(4):
        attempt(relay)
    assert relay.failure_level() == logging.ERROR
    assert attempt(relay) is False

    assert relay.failures == 0
    assert relay.failure_level() == logging.WARNING


def test_nfr_avl_02_relay_run_publishes_at_most_100():
    events = [event_at(f"2026-12-08T10:{minute:02d}:{second:02d}Z")
              for minute in range(3) for second in range(50)]
    database = FakeOutboxDatabase(*events)
    broker = FakeBroker(database.calls)
    relay = make(database, broker)

    # A full run says more is waiting, so the worker runs it again without waiting.
    assert relay.run_once(NOW) is True
    assert len(broker.published) == RUN_LIMIT == 100
    assert relay.run_once(NOW) is False
    assert [published["event_id"] for published in broker.published] == [
        event["event_id"] for event in events
    ]
    assert database.pending() == []


def lag_warnings(caplog) -> list[dict]:
    return [
        json.loads(JsonFormatter().format(record))
        for record in caplog.records
        if record.getMessage().startswith("Publishing lags")
    ]


def test_nfr_obs_01_lag_warning_after_60_s_once_a_minute(caplog):
    event = event_at((NOW - timedelta(seconds=61)).isoformat())
    database = FakeOutboxDatabase(event)
    relay = make(database, FakeBroker(database.calls, connect_errors=100))

    with caplog.at_level(logging.INFO, logger="core.relay"):
        # The check runs before the publish, which then fails: an outage is when lag matters.
        assert isinstance(attempt(relay), AMQPConnectionError)
        [warning] = lag_warnings(caplog)
        assert warning["level"] == "WARNING"
        assert warning["correlation_id"] == event["correlation_id"]
        assert event["event_id"] in warning["message"]
        assert "61 s" in warning["message"]

        # Not repeated within the minute, then again, with the new age.
        for seconds in (1, 3, 30, 59):
            attempt(relay, seconds)
        assert len(lag_warnings(caplog)) == 1
        attempt(relay, 60)

    later = lag_warnings(caplog)
    assert len(later) == 2
    assert "121 s" in later[1]["message"]
    assert database.pending() == [event["event_id"]]


def test_nfr_obs_01_no_lag_warning_under_60_s(caplog):
    event = event_at((NOW - timedelta(seconds=59)).isoformat())
    database = FakeOutboxDatabase(event)
    broker = FakeBroker(database.calls)

    with caplog.at_level(logging.INFO, logger="core.relay"):
        assert make(database, broker).run_once(NOW) is False

    assert lag_warnings(caplog) == []
    assert database.pending() == []


def test_nfr_obs_01_publish_log_has_no_event_data(caplog):
    event = core_event(
        "core.account.deleted",
        occurred_at=(NOW - timedelta(minutes=5)).isoformat(),
        correlation_id="corr-account",
    )
    account_id = event["data"]["account_id"]
    database = FakeOutboxDatabase(event)
    # The lag warning, a failed publish, then the published line: every line naming an event.
    broker = FakeBroker(database.calls, publish_errors=[NackError([])])
    relay = make(database, broker)

    with caplog.at_level(logging.INFO):
        assert isinstance(attempt(relay), PublishFailed)
        assert attempt(relay, 1) is False

    lines = [json.loads(JsonFormatter().format(record)) for record in caplog.records]
    event_lines = [line for line in lines if event["event_id"] in line["message"]]
    assert len(event_lines) == 3
    for line in event_lines:
        assert set(line) == {"timestamp", "level", "component", "correlation_id", "message"}
        assert line["correlation_id"] == "corr-account"
    assert event_lines[-1]["message"] == f"core.account.deleted {event['event_id']}: published."
    assert account_id not in caplog.text


def test_nfr_sec_05_relay_retries_on_broker_auth_refusal(tmp_path, caplog):
    """secure-broker-access: a refused login (a wrong password, or a user not provisioned yet) is an
    outage: retried on the relay's backoff, logged without the URL, and published once accepted."""

    class RefusingBroker(FakeBroker):
        refusals = 2

        def connect(self):
            if self.refusals:
                self.refusals -= 1
                raise ProbableAuthenticationError("amqp://core:secret-password@rabbitmq:5672/")
            return super().connect()

    database = FakeOutboxDatabase(event_at("2026-12-08T10:00:00Z"))
    broker = RefusingBroker(database.calls)
    relay = make(database, broker)

    with caplog.at_level(logging.INFO):
        runs = run_worker(relay, tmp_path, seconds=3)

    # Refused at 0 s and 1 s, then published on the backoff's next run at 3 s.
    assert runs[:3] == [0, 1, 3]
    assert len(broker.published) == 1
    assert database.pending() == []
    failures = [
        record for record in caplog.records if record.getMessage().startswith("Task outbox-relay")
    ]
    assert [record.levelno for record in failures[:2]] == [logging.WARNING] * 2
    assert "ProbableAuthenticationError" in failures[0].getMessage()
    assert "secret-password" not in caplog.text and "amqp://" not in caplog.text
