"""Core's publisher reaches notification's worker through the declarative broker topology
(NFR-COM-02, NFR-TST-04; TD-009 of add-core-event-consumer, TD-001 of accept-network-events-v2,
TD-001 of migrate-declarative-broker-topology, TD-001 of accept-schedule-events-v2), and the whole
delivery chain from core's outbox holds (NFR-REL-02, NFR-COM-06, NFR-REL-06;
add-event-delivery-retries)."""

import json
import logging
import threading
import uuid
from datetime import datetime, timezone
from functools import partial
from pathlib import Path

import pika
import pytest

from core.app import create_app
from core.messaging import EventPublisher
from core.outbox import Outbox
from notification.worker import Worker, broker_parameters, handle_event
from platform_common.events import event_envelope
from testsupport import core_api
from testsupport.clock import FixedClock
from testsupport.core_events import body, core_event
from testsupport.worker import outbox_relay, publish_pending

pytestmark = pytest.mark.integration
DEFINITIONS = Path(__file__).resolve().parents[2] / "infra" / "rabbitmq" / "definitions.json"
NOTIFICATION_QUEUE = "notification.core-events.v1"
NOTIFICATION_DEAD_LETTER_QUEUE = f"{NOTIFICATION_QUEUE}.dlq"


def definitions() -> dict:
    return json.loads(DEFINITIONS.read_text(encoding="utf-8"))


def bound_queues() -> set[str]:
    """Queues that RabbitMQ's declarative definitions bind to core's exchange."""
    return {
        binding["destination"]
        for binding in definitions()["bindings"]
        if binding["source"] == EventPublisher.exchange
        and binding["destination_type"] == "queue"
    }


def purge(url: str) -> None:
    """Empty every queue of the definitions, retry and dead-letter queues included. They are not
    deleted: the topology belongs to the broker's definitions, loaded before the tests, and core
    no longer declares it."""
    connection = pika.BlockingConnection(pika.URLParameters(url))
    channel = connection.channel()
    for queue in definitions()["queues"]:
        channel.queue_purge(queue=queue["name"])
    connection.close()


@pytest.fixture
def broker_url(rabbitmq_url):
    purge(rabbitmq_url)
    yield rabbitmq_url
    purge(rabbitmq_url)


def worker_for(broker_url: str, database, heartbeat) -> Worker:
    return Worker(
        lambda: pika.BlockingConnection(broker_parameters(broker_url)),
        partial(handle_event, database.app_url),
        heartbeat=heartbeat,
        idle_tick=0.2,
        stop_when_idle=True,
    )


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

    # Both sides name the same queue: notification from the contracts, the broker from its
    # declarative bindings to core's exchange.
    assert notification_worker().queue == NOTIFICATION_QUEUE
    assert NOTIFICATION_QUEUE in bound_queues()
    # Notification declares the queue the definitions already declared, which must not conflict.
    assert notification_worker().run() == 0

    # Core publishes through the declarative bindings.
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


def written_by_core(event_type: str, version: int, minute: int, **data_changes) -> dict:
    """An event as core writes it: core's envelope with the data of the contract's example."""
    data = {**core_event(event_type, version=version)["data"], **data_changes}
    at = datetime(2026, 12, 7, 8, minute, tzinfo=timezone.utc)
    data["updated_at"] = at.isoformat().replace("+00:00", "Z")
    return event_envelope(
        event_type, data, "core-written-event", "core", occurred_at=at, event_version=version
    )


def test_fr_net_06_core_v2_network_events_reach_notification_worker(
    broker_url, database_factory, tmp_path, caplog
):
    database = database_factory("notification")
    assert worker_for(broker_url, database, tmp_path / "alive").run() == 0

    stop_v2 = written_by_core("core.stop.updated", 2, 5)
    stop_id = stop_v2["data"]["stop_id"]
    # A v1 event of the same stop, older than the v2 one, and a v2 line change after both.
    stop_v1 = written_by_core("core.stop.updated", 1, 0, stop_id=stop_id)
    line_v2 = written_by_core("core.line.updated", 2, 10)
    broken = written_by_core("core.line.updated", 2, 12)
    broken["data"]["stops"][0].pop("travel_minutes")

    connection = pika.BlockingConnection(pika.URLParameters(broker_url))
    publisher = EventPublisher(connection)
    for event in (stop_v1, stop_v2, stop_v2):  # the v2 stop change is delivered twice
        publisher.publish(event)
    # Core's publisher refuses a broken event, so this one goes to the exchange directly.
    publisher.channel().basic_publish(
        exchange=EventPublisher.exchange, routing_key=broken["event_type"], body=body(broken)
    )
    publisher.publish(line_v2)
    connection.close()

    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert worker_for(broker_url, database, tmp_path / "alive").run() == 0

    outcomes = [
        record.getMessage() for record in caplog.records if record.getMessage().startswith("core.")
    ]
    assert outcomes == [
        f"core.stop.updated {stop_v1['event_id']}: accepted, 0 notifications",
        f"core.stop.updated {stop_v2['event_id']}: accepted, 0 notifications",
        f"core.stop.updated {stop_v2['event_id']}: duplicate",
        f"core.line.updated {line_v2['event_id']}: accepted, 0 notifications",
    ]
    with database.connect_owner() as owner:
        processed = [str(row[0]) for row in owner.execute("SELECT event_id FROM processed_events")]
        latest = {
            row[0]: (str(row[1]), row[2], str(row[3]))
            for row in owner.execute(
                "SELECT resource_type, resource_id, occurred_at, event_id FROM latest_changes"
            )
        }
    assert sorted(processed) == sorted(e["event_id"] for e in (stop_v1, stop_v2, line_v2))
    assert latest == {
        "stop": (stop_id, datetime(2026, 12, 7, 8, 5, tzinfo=timezone.utc), stop_v2["event_id"]),
        "line": (
            line_v2["data"]["line_id"],
            datetime(2026, 12, 7, 8, 10, tzinfo=timezone.utc),
            line_v2["event_id"],
        ),
    }
    # The broken event left the queue for its dead-letter queue (NFR-SEC-08), not to be retried.
    check = pika.BlockingConnection(pika.URLParameters(broker_url))
    channel = check.channel()
    waiting = channel.queue_declare(queue=NOTIFICATION_QUEUE, passive=True)
    dead = channel.queue_declare(queue=NOTIFICATION_DEAD_LETTER_QUEUE, passive=True)
    check.close()
    assert (waiting.method.message_count, dead.method.message_count) == (0, 1)


def test_fr_net_06_core_v2_schedule_events_reach_notification_worker(
    broker_url, database_factory, tmp_path, caplog
):
    database = database_factory("notification")
    assert worker_for(broker_url, database, tmp_path / "alive").run() == 0

    published = written_by_core("core.schedule.published", 2, 5)
    schedule_id = published["data"]["schedule_id"]
    # A v1 event of the same schedule, older than the v2 one, and a v2 change of another schedule.
    withdrawn_v1 = written_by_core("core.schedule.withdrawn", 1, 0, schedule_id=schedule_id)
    other = written_by_core("core.schedule.published", 2, 10, schedule_id=str(uuid.uuid4()))
    broken = written_by_core("core.schedule.published", 2, 12, schedule_id=str(uuid.uuid4()))
    broken["data"].pop("line_id")

    connection = pika.BlockingConnection(pika.URLParameters(broker_url))
    publisher = EventPublisher(connection)
    for event in (withdrawn_v1, published, published):  # the v2 publication is delivered twice
        publisher.publish(event)
    # Core's publisher refuses a broken event, so this one goes to the exchange directly.
    publisher.channel().basic_publish(
        exchange=EventPublisher.exchange, routing_key=broken["event_type"], body=body(broken)
    )
    publisher.publish(other)
    connection.close()

    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert worker_for(broker_url, database, tmp_path / "alive").run() == 0

    outcomes = [
        record.getMessage() for record in caplog.records if record.getMessage().startswith("core.")
    ]
    assert outcomes == [
        f"core.schedule.withdrawn {withdrawn_v1['event_id']}: accepted, 0 notifications",
        f"core.schedule.published {published['event_id']}: accepted, 0 notifications",
        f"core.schedule.published {published['event_id']}: duplicate",
        f"core.schedule.published {other['event_id']}: accepted, 0 notifications",
    ]
    with database.connect_owner() as owner:
        processed = [str(row[0]) for row in owner.execute("SELECT event_id FROM processed_events")]
        latest = {
            (row[0], str(row[1])): (row[2], str(row[3]))
            for row in owner.execute(
                "SELECT resource_type, resource_id, occurred_at, event_id FROM latest_changes"
            )
        }
    assert sorted(processed) == sorted(e["event_id"] for e in (withdrawn_v1, published, other))
    assert latest == {
        ("schedule", schedule_id): (
            datetime(2026, 12, 7, 8, 5, tzinfo=timezone.utc),
            published["event_id"],
        ),
        ("schedule", other["data"]["schedule_id"]): (
            datetime(2026, 12, 7, 8, 10, tzinfo=timezone.utc),
            other["event_id"],
        ),
    }
    # The broken event left the queue for its dead-letter queue (NFR-SEC-08), not to be retried.
    check = pika.BlockingConnection(pika.URLParameters(broker_url))
    channel = check.channel()
    waiting = channel.queue_declare(queue=NOTIFICATION_QUEUE, passive=True)
    dead = channel.queue_declare(queue=NOTIFICATION_DEAD_LETTER_QUEUE, passive=True)
    check.close()
    assert (waiting.method.message_count, dead.method.message_count) == (0, 1)


# --- The whole delivery chain (add-event-delivery-retries, add-event-publishing) ------------
# Outbox row committed by core -> core-worker's relay (confirm, then mark) -> broker ->
# notification worker (commit, then ack). NFR-REL-02, NFR-COM-06, NFR-REL-06.

PUBLISHED_AT = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
GUARD_SECONDS = 20


def commit_to_outbox(core_db, *events) -> None:
    with core_db.connect_app() as connection:
        outbox = Outbox(connection)
        for event in events:
            outbox.append(event)


def publish(core_db, broker_url: str) -> None:
    """Core's relay publishes every pending row, as core-worker does."""
    publish_pending(outbox_relay(core_db.app_url, broker_url, lambda: PUBLISHED_AT), PUBLISHED_AT)


def processed_ids(database) -> list[str]:
    with database.connect_owner() as owner:
        return [str(row[0]) for row in owner.execute("SELECT event_id FROM processed_events")]


def outcomes_of(caplog) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.name == "notification.worker"
        and record.levelno == logging.INFO
        and record.getMessage().startswith("core.")
    ]


def notification_depths(broker_url: str) -> tuple[int, int, int]:
    connection = pika.BlockingConnection(pika.URLParameters(broker_url))
    channel = connection.channel()
    depths = tuple(
        channel.queue_declare(queue=queue, passive=True).method.message_count
        for queue in (
            NOTIFICATION_QUEUE,
            f"{NOTIFICATION_QUEUE}.retry",
            NOTIFICATION_DEAD_LETTER_QUEUE,
        )
    )
    connection.close()
    return depths


def test_nfr_rel_02_committed_event_reaches_notification_through_relay(
    broker_url, database_factory, tmp_path, caplog
):
    core_db, notification_db = database_factory("core"), database_factory("notification")
    cancelled = core_event("core.trip.cancelled", correlation_id="corr-chain")
    commit_to_outbox(core_db, cancelled)

    publish(core_db, broker_url)
    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert worker_for(broker_url, notification_db, tmp_path / "alive").run() == 0

    assert outcomes_of(caplog) == [
        f"core.trip.cancelled {cancelled['event_id']}: accepted, 0 notifications"
    ]
    # The worker's own last line: pika's records may follow it once a module raised the root
    # logger to INFO (core.app does at import), as in a full run.
    last = [record for record in caplog.records if record.name == "notification.worker"][-1]
    assert last.correlation_id == "corr-chain"
    assert processed_ids(notification_db) == [cancelled["event_id"]]
    with core_db.connect_owner() as owner:
        assert owner.execute("SELECT published_at FROM outbox_events").fetchall() == [
            (PUBLISHED_AT,)
        ]
    # Confirmed, consumed, committed and acknowledged: nothing left on notification's side.
    assert notification_depths(broker_url) == (0, 0, 0)


def test_nfr_com_06_republished_outbox_event_applied_once(
    broker_url, database_factory, tmp_path, caplog
):
    core_db, notification_db = database_factory("core"), database_factory("notification")
    delayed = core_event("core.trip.delayed")
    commit_to_outbox(core_db, delayed)
    publish(core_db, broker_url)
    # The relay stopped after the confirm and before its mark committed: the row is pending
    # again and the next run publishes the same event a second time.
    with core_db.connect_owner(autocommit=True) as owner:
        owner.execute("UPDATE outbox_events SET published_at = NULL")
    publish(core_db, broker_url)

    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert worker_for(broker_url, notification_db, tmp_path / "alive").run() == 0

    assert outcomes_of(caplog) == [
        f"core.trip.delayed {delayed['event_id']}: accepted, 0 notifications",
        f"core.trip.delayed {delayed['event_id']}: duplicate",
    ]
    assert processed_ids(notification_db) == [delayed["event_id"]]
    assert notification_depths(broker_url) == (0, 0, 0)


def test_nfr_rel_06_retried_event_behind_newer_change_recorded_stale(
    broker_url, database_factory, tmp_path, caplog
):
    core_db, notification_db = database_factory("core"), database_factory("notification")
    trip = str(uuid.uuid4())
    delayed = core_event("core.trip.delayed", occurred_at="2026-12-08T10:00:00Z")
    cancelled = core_event("core.trip.cancelled", occurred_at="2026-12-08T10:05:00Z")
    delayed["data"]["trip_id"] = cancelled["data"]["trip_id"] = trip
    commit_to_outbox(core_db, delayed, cancelled)
    # Published in occurred_at order: delayed first.
    publish(core_db, broker_url)

    attempts = []

    def delayed_fails_once(event):
        attempts.append(str(event.event_id))
        if attempts == [delayed["event_id"]]:
            raise RuntimeError("bug on the first attempt")
        result = handle_event(notification_db.app_url, event)
        if len(attempts) == 3:
            consuming.stop.set()
        return result

    consuming = Worker(
        lambda: pika.BlockingConnection(broker_parameters(broker_url)),
        delayed_fails_once,
        heartbeat=tmp_path / "alive",
        idle_tick=0.05,
        retry_delays=(0.05, 0.05, 0.05, 0.05),
    )
    guard = threading.Timer(GUARD_SECONDS, consuming.stop.set)
    guard.start()
    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert consuming.run() == 0
    assert guard.is_alive(), "the worker only stopped at the guard"
    guard.cancel()

    # The retry put the older change behind the newer one; the stale guard kept the newer one.
    assert attempts == [delayed["event_id"], cancelled["event_id"], delayed["event_id"]]
    assert outcomes_of(caplog) == [
        f"core.trip.cancelled {cancelled['event_id']}: accepted, 0 notifications",
        f"core.trip.delayed {delayed['event_id']}: stale",
    ]
    with notification_db.connect_owner() as owner:
        newest = owner.execute(
            "SELECT occurred_at, event_id FROM latest_changes WHERE resource_id = %s", (trip,)
        ).fetchone()
    assert newest == (
        datetime(2026, 12, 8, 10, 5, tzinfo=timezone.utc),
        uuid.UUID(cancelled["event_id"]),
    )
    assert notification_depths(broker_url) == (0, 0, 0)


# --- A schedule's events from core's own outbox (accept-schedule-events-v2/7.2) ---------------
# Core's API writes the events in the same transaction as the schedule (#98), and core-worker's
# relay publishes them (add-event-publishing). No event is built by the test. FR-NET-06,
# NFR-COM-08, NFR-TST-04.


def test_fr_net_06_core_schedule_events_reach_notification_through_relay(
    broker_url, database_factory, tmp_path, caplog, monkeypatch
):
    core_db, notification_db = database_factory("core"), database_factory("notification")
    clock = FixedClock(datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc))
    # create_app would configure the process's logging and clear the root handlers, caplog's
    # included. The test keeps pytest's logging, and monkeypatch restores the function after it.
    monkeypatch.setattr("platform_common.runtime.configure_logging", lambda component: None)
    app = create_app(database_url=core_db.app_url, clock=clock)
    client = app.test_client()
    token = app.extensions["core.token_issuer"].issue(uuid.uuid4(), "staff", clock())
    staff = {"Authorization": f"Bearer {token}", "X-Correlation-Id": core_api.CORRELATION_ID}
    stop_ids = core_api.new_stops(client, staff, 2)
    line_id = core_api.new_line(client, staff, stop_ids, minutes=[0, 30])
    created = client.post(
        "/api/v1/admin/schedules",
        json={
            "line_id": line_id,
            "name": "Line 15E weekdays",
            "days_of_week": [1, 2, 3, 4, 5],
            "valid_from": "2026-12-07",
            "valid_to": "2026-12-18",
            "priority": 0,
            "trips": [{"departure": "18:15", "capacity": 80}],
        },
        headers=staff,
    )
    assert created.status_code == 201, created.json
    schedule = f"/api/v1/admin/schedules/{created.json['schedule_id']}"
    # A minute between the changes, so that the withdrawal is the schedule's newest change.
    clock.advance(60)
    assert client.post(f"{schedule}/publication", headers=staff).status_code == 200
    clock.advance(60)
    assert client.post(f"{schedule}/withdrawal", headers=staff).status_code == 200

    with core_db.connect_owner() as owner:
        written = core_api.events(owner)
    assert [
        (event["event_type"], event["event_version"])
        for event in written
        if event["event_type"].startswith("core.schedule.")
    ] == [("core.schedule.published", 2), ("core.schedule.withdrawn", 2)]
    bound = {
        binding["routing_key"]
        for binding in definitions()["bindings"]
        if binding["destination"] == NOTIFICATION_QUEUE
    }
    delivered = [event for event in written if event["event_type"] in bound]

    publish(core_db, broker_url)
    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert worker_for(broker_url, notification_db, tmp_path / "alive").run() == 0

    # Every event core wrote for notification is accepted once: none is dead-lettered.
    assert sorted(outcomes_of(caplog)) == sorted(
        f"{event['event_type']} {event['event_id']}: accepted, 0 notifications"
        for event in delivered
    )
    assert sorted(processed_ids(notification_db)) == sorted(e["event_id"] for e in delivered)
    with notification_db.connect_owner() as owner:
        newest = owner.execute(
            "SELECT event_id FROM latest_changes WHERE resource_type = 'schedule'"
        ).fetchall()
    withdrawn = [e["event_id"] for e in written if e["event_type"] == "core.schedule.withdrawn"]
    assert [str(row[0]) for row in newest] == withdrawn
    assert notification_depths(broker_url) == (0, 0, 0)


def test_nfr_com_06_replayed_event_applied_once(broker_url, database_factory, tmp_path, caplog):
    """add-broker-observability TD-008: the replay tool stopped after the broker confirmed a replay
    and before it removed the DLQ copy, so an event notification already applied is still in its
    DLQ and is replayed again. The worker's event_id deduplication absorbs it."""
    from platform_common import dlq_replay

    core_db, notification_db = database_factory("core"), database_factory("notification")
    cancelled = core_event("core.trip.cancelled", correlation_id="corr-replay")
    commit_to_outbox(core_db, cancelled)
    publish(core_db, broker_url)
    assert worker_for(broker_url, notification_db, tmp_path / "alive").run() == 0
    assert processed_ids(notification_db) == [cancelled["event_id"]]

    # The same event left in the DLQ, as the broker dead-letters the worker's last retry copy.
    connection = pika.BlockingConnection(pika.URLParameters(broker_url))
    channel = connection.channel()
    channel.confirm_delivery()
    channel.basic_publish(
        exchange="",
        routing_key=NOTIFICATION_QUEUE,
        body=body(cancelled),
        properties=pika.BasicProperties(
            content_type="application/json",
            delivery_mode=2,
            message_id=cancelled["event_id"],
            correlation_id="corr-replay",
            expiration="8000",
            headers={"retry_count": 4},
        ),
        mandatory=True,
    )
    method, _, _ = channel.basic_get(queue=NOTIFICATION_QUEUE, auto_ack=False)
    channel.basic_reject(delivery_tag=method.delivery_tag, requeue=False)
    connection.close()
    deadline = datetime.now(timezone.utc).timestamp() + 5
    while notification_depths(broker_url) != (0, 0, 1):
        assert datetime.now(timezone.utc).timestamp() < deadline, notification_depths(broker_url)

    replay_connection = pika.BlockingConnection(pika.URLParameters(broker_url))
    assert dlq_replay.run(replay_connection.channel(), "notification", replay=True) == 1
    replay_connection.close()
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="notification.worker"):
        assert worker_for(broker_url, notification_db, tmp_path / "alive").run() == 0

    assert outcomes_of(caplog) == [f"core.trip.cancelled {cancelled['event_id']}: duplicate"]
    assert processed_ids(notification_db) == [cancelled["event_id"]]
    assert notification_depths(broker_url) == (0, 0, 0)
