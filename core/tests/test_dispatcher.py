"""Core's outbox dispatcher with an in-memory outbox and broker (add-event-delivery-retries TD-002,
TD-003). No real sleep or clock: both are injected.

Requirements: NFR-REL-02, NFR-COM-05, NFR-COM-06, NFR-AVL-04.
"""

import json
import logging
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

import pytest
from pika.exceptions import (
    AMQPConnectionError,
    ConnectionBlockedTimeout,
    NackError,
    StreamLostError,
    UnroutableError,
)

from core import dispatcher as dispatcher_module
from core.database import DependencyUnavailable
from core.dispatcher import Dispatcher, main
from platform_common.runtime import JsonFormatter
from testsupport.core_events import core_event

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


class FakeOutboxDatabase:
    """outbox_events in memory, with the transaction semantics the dispatcher relies on: marks
    become visible only on commit, and a failure inside the block rolls them back."""

    def __init__(self, *events):
        self.rows = {event["event_id"]: dict(event, published_at=None) for event in events}
        self.calls: list[tuple] = []
        self.unavailable = 0
        self.fail_on_mark: Exception | None = None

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
            return FakeCursor(row)
        if self.database.fail_on_mark is not None:
            raise self.database.fail_on_mark
        at, event_id = params
        self.database.calls.append(("mark", event_id))
        self.marks.append((event_id, at))
        return FakeCursor(None)


class FakeCursor:
    def __init__(self, row: dict | None):
        self.row = row

    def fetchone(self):
        if self.row is None:
            return None
        row = self.row
        return (
            uuid.UUID(row["event_id"]),
            row["event_type"],
            row["event_version"],
            datetime.fromisoformat(row["occurred_at"].replace("Z", "+00:00")),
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
        raise AssertionError("tests inject sleep")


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


def event_at(occurred_at: str, event_type: str = "core.trip.delayed") -> dict:
    return core_event(event_type, occurred_at=occurred_at, correlation_id=f"corr-{occurred_at}")


def make(database, broker, sleeps: list, tmp_path) -> Dispatcher:
    return Dispatcher(
        database.connect,
        broker.connect,
        lambda: NOW,
        sleep=sleeps.append,
        heartbeat_file=tmp_path / "alive",
        stop_when_idle=True,
    )


def test_nfr_rel_02_event_marked_published_only_after_confirm(tmp_path):
    event = event_at("2026-12-08T10:00:00Z")
    database = FakeOutboxDatabase(event)
    broker = FakeBroker(database.calls)

    assert make(database, broker, [], tmp_path).run() == 0

    assert [call for call in database.calls if call[0] in ("publish", "mark", "commit")][:3] == [
        ("publish", event["event_id"]),
        ("mark", event["event_id"]),
        ("commit",),
    ]
    assert ("confirm_delivery",) in database.calls
    assert database.rows[event["event_id"]]["published_at"] == NOW
    assert [published["event_id"] for published in broker.published] == [event["event_id"]]


def test_nfr_rel_02_broker_return_leaves_event_pending(tmp_path):
    event = event_at("2026-12-08T10:00:00Z")
    database = FakeOutboxDatabase(event)
    broker = FakeBroker(database.calls, publish_errors=[UnroutableError([])] * 5)

    assert make(database, broker, [], tmp_path).run() == 1

    assert database.pending() == [event["event_id"]]
    assert broker.published == []
    assert ("mark", event["event_id"]) not in database.calls


def test_nfr_rel_02_pass_stops_at_first_failure(tmp_path):
    first = event_at("2026-12-08T10:00:00Z")
    second = event_at("2026-12-08T10:05:00Z")
    database = FakeOutboxDatabase(second, first)
    broker = FakeBroker(database.calls, publish_errors=[NackError([])] * 5)

    assert make(database, broker, [], tmp_path).run() == 1

    # Every attempt was for the oldest event; the newer one was never published before it.
    attempts = [call[1] for call in database.calls if call[0] == "publish"]
    assert attempts == [first["event_id"]] * 5
    assert database.pending() == [first["event_id"], second["event_id"]]


def test_nfr_com_06_restart_after_confirm_republishes_same_event_id(tmp_path):
    event = event_at("2026-12-08T10:00:00Z")
    database = FakeOutboxDatabase(event)
    broker = FakeBroker(database.calls)
    # The process dies after the confirm and before the mark commits.
    database.fail_on_mark = SystemExit(137)

    with pytest.raises(SystemExit):
        make(database, broker, [], tmp_path).run()
    assert database.pending() == [event["event_id"]]

    database.fail_on_mark = None
    assert make(database, broker, [], tmp_path).run() == 0

    # Published twice with the same identity: consumers deduplicate on event_id.
    assert [published["event_id"] for published in broker.published] == [event["event_id"]] * 2
    assert database.pending() == []


def test_nfr_com_05_dispatcher_retries_with_backoff_then_publishes(tmp_path):
    event = event_at("2026-12-08T10:00:00Z")
    database = FakeOutboxDatabase(event)
    broker = FakeBroker(database.calls, connect_errors=2)
    sleeps: list[float] = []

    assert make(database, broker, sleeps, tmp_path).run() == 0

    assert sleeps == [1, 2]
    assert database.pending() == []


def test_nfr_com_05_blocked_or_lost_connection_before_confirm_retried(tmp_path):
    # What BlockingConnection raises from basic_publish while it waits for the confirm: the broker
    # kept publishing blocked past blocked_connection_timeout, or the connection dropped.
    event = event_at("2026-12-08T10:00:00Z")
    database = FakeOutboxDatabase(event)
    broker = FakeBroker(
        database.calls, publish_errors=[ConnectionBlockedTimeout(), StreamLostError("lost")]
    )
    sleeps: list[float] = []

    assert make(database, broker, sleeps, tmp_path).run() == 0

    assert sleeps == [1, 2]
    # Pending after each failure, then published on the third connection.
    assert [call[1] for call in database.calls if call[0] == "publish"] == [event["event_id"]] * 3
    assert len(broker.connections) == 3
    assert database.pending() == []


def test_nfr_com_05_database_unavailable_retried_with_backoff(tmp_path):
    event = event_at("2026-12-08T10:00:00Z")
    database = FakeOutboxDatabase(event)
    database.unavailable = 3
    sleeps: list[float] = []

    assert make(database, FakeBroker(database.calls), sleeps, tmp_path).run() == 0

    assert sleeps == [1, 2, 4]
    assert database.pending() == []


def test_nfr_com_05_dispatcher_exits_after_last_attempt_with_event_pending(tmp_path, caplog):
    event = event_at("2026-12-08T10:00:00Z")
    database = FakeOutboxDatabase(event)
    broker = FakeBroker(database.calls, publish_errors=[NackError([])] * 5)
    sleeps: list[float] = []

    with caplog.at_level(logging.INFO, logger="core.dispatcher"):
        assert make(database, broker, sleeps, tmp_path).run() == 1

    assert sleeps == [1, 2, 4, 8]
    assert database.pending() == [event["event_id"]]
    # Each failure reconnected: a confirm failure may leave the channel unusable.
    assert len(broker.connections) == 5
    assert all(not connection.is_open for connection in broker.connections)
    last = json.loads(JsonFormatter().format(caplog.records[-1]))
    assert last["level"] == "ERROR"
    assert last["component"] == "core"
    assert last["correlation_id"] == event["correlation_id"]
    assert event["event_id"] in last["message"]
    assert "core.trip.delayed" in last["message"]
    assert "NackError" in last["message"]
    assert "amqp://" not in caplog.text and "postgresql://" not in caplog.text


def test_nfr_com_05_dispatcher_exits_when_broker_stays_unreachable(tmp_path):
    database = FakeOutboxDatabase(event_at("2026-12-08T10:00:00Z"))
    broker = FakeBroker(database.calls, connect_errors=5)
    sleeps: list[float] = []

    assert make(database, broker, sleeps, tmp_path).run() == 1

    assert sleeps == [1, 2, 4, 8]
    assert len(database.pending()) == 1


def test_nfr_avl_04_dispatcher_healthcheck_reports_stale_heartbeat(tmp_path, monkeypatch):
    heartbeat = tmp_path / "alive"
    monkeypatch.setattr(dispatcher_module, "HEARTBEAT_FILE", heartbeat)
    assert main(["--healthcheck"]) == 1

    database = FakeOutboxDatabase()
    dispatcher = make(database, FakeBroker(database.calls), [], tmp_path)
    assert dispatcher.run() == 0
    # An idle poll is progress: the heartbeat changed.
    assert main(["--healthcheck"]) == 0
    touched = heartbeat.stat().st_mtime
    assert dispatcher_module.healthy(heartbeat, now=lambda: touched + 14)
    assert not dispatcher_module.healthy(heartbeat, now=lambda: touched + 15)


def test_nfr_avl_04_dispatcher_needs_its_configuration(monkeypatch, caplog):
    monkeypatch.delenv("CORE_DATABASE_URL", raising=False)
    monkeypatch.setenv("RABBITMQ_URL", "amqp://unused")

    assert main([]) == 1
