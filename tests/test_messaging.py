import copy
import json
from pathlib import Path

import pytest

from core.messaging import EventPublisher
from core.outbox import Outbox
from notification.events.contract import MalformedEvent, parse
from notification.events.service import Outcome, Result
from notification.worker import Worker as NotificationWorker
from platform_common.events import (
    EventContractValidator,
    EventSchemaUnavailableError,
    EventValidationError,
    serialize_event,
    validate_event,
)
from testsupport import contracts
from testsupport.core_events import body
from ticketing.consumer import EventConsumer as TicketingConsumer

EVENT_EXAMPLES = [
    (contracts.relative(path), example)
    for path in sorted((contracts.CONTRACTS / "events").glob("core.*-v*.schema.json"))
    for example in contracts.load(path).get("examples", [])
]


def _event_example(event_type: str) -> dict:
    schema_name = f"{event_type}-v1.schema.json"
    return copy.deepcopy(
        next(example for path, example in EVENT_EXAMPLES if Path(path).name == schema_name)
    )


@pytest.mark.parametrize(
    "event",
    [example for _, example in EVENT_EXAMPLES],
    ids=[f"{path}::{index}" for index, (path, _) in enumerate(EVENT_EXAMPLES)],
)
def test_nfr_com_03_event_schema_validator_accepts_catalogued_examples(event):
    validate_event(event)


def _event_schema_validator_fixture(root: Path) -> tuple[Path, dict]:
    contracts_dir = root / "contracts"
    events_dir = contracts_dir / "events"
    schemas_dir = contracts_dir / "schemas"
    envelope = {
        "type": "object",
        "required": [
            "event_id",
            "event_type",
            "event_version",
            "occurred_at",
            "producer",
            "correlation_id",
            "data",
        ],
        "properties": {
            "event_id": {"type": "string"},
            "event_type": {"type": "string"},
            "event_version": {"type": "integer", "minimum": 1},
            "occurred_at": {"type": "string"},
            "producer": {"type": "string"},
            "correlation_id": {"type": "string"},
            "data": {"type": "object"},
        },
        "additionalProperties": False,
    }
    event_schema = {
        "x-consumers": ["ticketing", "notification"],
        "allOf": [{"$ref": "core-event-v1.schema.json"}],
        "properties": {
            "event_type": {"const": "core.trip.updated"},
            "event_version": {"const": 2},
            "producer": {"const": "core"},
            "data": {"$ref": "../schemas/trip-v2.schema.json"},
        },
    }
    payload_schema = {
        "type": "object",
        "required": ["trip_id", "revision"],
        "properties": {
            "trip_id": {"type": "string"},
            "revision": {"type": "integer"},
        },
    }
    for path, schema in (
        (events_dir / "core-event-v1.schema.json", envelope),
        (events_dir / "core.trip.updated-v2.schema.json", event_schema),
        (schemas_dir / "trip-v2.schema.json", payload_schema),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(schema), encoding="utf-8")
    event = {
        "event_id": "event-2",
        "event_type": "core.trip.updated",
        "event_version": 2,
        "occurred_at": "2026-01-01T00:00:00Z",
        "producer": "core",
        "correlation_id": "correlation-1",
        "data": {"trip_id": "trip-1", "revision": 2},
    }
    return contracts_dir, event


def test_nfr_com_03_event_schema_validator_accepts_v2_contract(tmp_path):
    contracts_dir, event = _event_schema_validator_fixture(tmp_path)
    EventContractValidator(contracts_dir).validate(event)


def test_nfr_com_03_event_schema_validator_rejects_invalid_envelope():
    event = copy.deepcopy(EVENT_EXAMPLES[0][1])
    event.pop("event_id")
    with pytest.raises(EventValidationError, match="Invalid event envelope"):
        validate_event(event)


def test_nfr_com_03_event_schema_validator_rejects_invalid_payload():
    event = copy.deepcopy(
        next(
            example
            for path, example in EVENT_EXAMPLES
            if path.endswith("core.trip.cancelled-v1.schema.json")
        )
    )
    event["data"]["trip_id"] = "not-a-uuid"
    with pytest.raises(EventValidationError, match="Invalid .* event"):
        validate_event(event)


def test_nfr_com_03_event_schema_validator_rejects_unknown_event_type():
    event = copy.deepcopy(EVENT_EXAMPLES[0][1])
    event["event_type"] = "core.unknown.created"
    with pytest.raises(EventValidationError, match="Unknown event type"):
        validate_event(event)


def test_nfr_com_03_event_schema_validator_rejects_unsupported_version():
    event = copy.deepcopy(EVENT_EXAMPLES[0][1])
    event["event_version"] = 2
    with pytest.raises(EventValidationError, match="Unsupported event version"):
        validate_event(event)


def test_nfr_com_03_event_schema_validator_rejects_format_failure():
    event = copy.deepcopy(EVENT_EXAMPLES[0][1])
    event["event_id"] = "not-a-uuid"
    with pytest.raises(EventValidationError, match="Invalid event envelope"):
        validate_event(event)


def test_nfr_com_03_event_schema_validator_fails_for_unavailable_schema(tmp_path):
    contracts_dir, event = _event_schema_validator_fixture(tmp_path)
    (contracts_dir / "schemas" / "trip-v2.schema.json").unlink()
    with pytest.raises(EventSchemaUnavailableError, match="Unable to resolve"):
        EventContractValidator(contracts_dir).validate(event)


def test_nfr_com_03_event_schema_validator_fails_without_envelope_schema(tmp_path):
    with pytest.raises(EventSchemaUnavailableError, match="Missing shared event envelope"):
        EventContractValidator(tmp_path / "missing")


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


def test_outbox_appends_event_to_same_connection():
    connection = FakeConnection()
    Outbox(connection).append(_event_example("core.trip.cancelled"))
    assert "INSERT INTO outbox_events" in connection.calls[0][0]


@pytest.mark.parametrize(
    "event",
    [example for _, example in EVENT_EXAMPLES],
    ids=[f"{path}::{index}" for index, (path, _) in enumerate(EVENT_EXAMPLES)],
)
def test_nfr_com_03_core_event_contract_serializes_and_appends_catalogued_events(event):
    assert json.loads(serialize_event(event)) == event

    connection = FakeConnection()
    Outbox(connection).append(event)
    assert len(connection.calls) == 1

    publisher_connection = PublisherConnection()
    publisher = EventPublisher(publisher_connection)
    publisher._declared = True
    publisher.publish(event)
    assert json.loads(publisher_connection.publisher_channel.published[0]["body"]) == event


def test_nfr_com_03_core_event_contract_rejects_invalid_outbox_event():
    event = _event_example("core.trip.cancelled")
    event["data"]["trip_id"] = "not-a-uuid"
    connection = FakeConnection()

    with pytest.raises(EventValidationError, match="Invalid .* event"):
        Outbox(connection).append(event)

    assert connection.calls == []


def test_consumers_ignore_duplicate_event():
    # Notification's worker records each event in processed_events, and its own tests check
    # duplicates: test_nfr_com_06_duplicate_event_has_no_effect in
    # notification/tests/test_event_service.py, and test_nfr_com_06_duplicate_event_applied_once,
    # against the database, in notification/tests/integration/test_event_worker.py (#86).
    event = _event_example("core.trip.cancelled")
    processed: list[str] = []

    def seen(event_id: str) -> bool:
        return event_id in processed

    consumer = TicketingConsumer(lambda received: processed.append(received["event_id"]))
    assert consumer.handle(event, seen)
    assert consumer.handle(event, seen)
    assert processed == [event["event_id"]]


@pytest.mark.parametrize(
    ("consumer_type", "consumer_name"),
    ((TicketingConsumer, "ticketing"),),
)
def test_nfr_com_03_consumer_event_contract_rejects_invalid_event_before_callbacks(
    consumer_type, consumer_name
):
    event = _event_example("core.trip.cancelled")
    event["data"]["trip_id"] = "not-a-uuid"
    processed = []
    checked = []

    def already_processed(event_id):
        checked.append(event_id)
        return False

    with pytest.raises(EventValidationError, match="Invalid .* event"):
        consumer_type(lambda received: processed.append(received)).handle(
            event,
            already_processed,
        )

    assert processed == []
    assert checked == []


@pytest.mark.parametrize(
    ("consumer_type", "event_type"),
    ((TicketingConsumer, "core.disruption.registered"),),
)
def test_nfr_com_03_consumer_event_contract_rejects_unassigned_event(
    consumer_type, event_type
):
    event = _event_example(event_type)
    processed = []

    with pytest.raises(EventValidationError, match="not assigned"):
        consumer_type(lambda received: processed.append(received)).handle(
            event,
            lambda _event_id: False,
        )

    assert processed == []


class WorkerChannel:
    """What notification's worker answers the broker for each message."""

    def __init__(self):
        self.calls: list[tuple] = []

    def basic_ack(self, delivery_tag):
        self.calls.append(("ack", delivery_tag))

    def basic_reject(self, delivery_tag, requeue):
        self.calls.append(("reject", delivery_tag, requeue))

    def basic_nack(self, delivery_tag, requeue):
        self.calls.append(("nack", delivery_tag, requeue))


def _notification_worker(handled: list) -> NotificationWorker:
    """Notification's real consumer, with event processing replaced by a record of its calls."""

    def handle(event):
        handled.append(event)
        return Result(Outcome.ACCEPTED, delivered=0)

    return NotificationWorker(lambda: None, handle, sleep=lambda _seconds: None, heartbeat=None)


@pytest.mark.parametrize(
    ("event_type", "change", "reason"),
    (
        ("core.trip.cancelled", lambda event: event.pop("event_id"), "required event_id"),
        (
            "core.trip.cancelled",
            lambda event: event["data"].update(trip_id="not-a-uuid"),
            "data/trip_id: format uuid",
        ),
        ("core.trip.cancelled", lambda event: event.update(event_version=99), "^event_version: "),
        ("core.trip.scheduled", lambda event: None, "not a type notification consumes"),
    ),
    ids=("invalid-envelope", "invalid-payload", "unsupported-version", "unassigned-type"),
)
def test_nfr_com_03_notification_worker_rejects_invalid_event_before_processing(
    event_type, change, reason
):
    event = _event_example(event_type)
    change(event)

    with pytest.raises(MalformedEvent, match=reason):
        parse(body(event))

    handled = []
    channel = WorkerChannel()
    _notification_worker(handled).process(None, channel, 1, body(event))

    assert channel.calls == [("reject", 1, False)]
    assert handled == []


class PublisherChannel:
    is_open = True

    def __init__(self):
        self.published = []

    def exchange_declare(self, **kwargs):
        return None

    def queue_declare(self, **kwargs):
        return None

    def queue_bind(self, **kwargs):
        return None

    def confirm_delivery(self):
        return None

    def basic_publish(self, **kwargs):
        self.published.append(kwargs)


class PublisherConnection:
    def __init__(self):
        self.publisher_channel = PublisherChannel()

    def channel(self):
        return self.publisher_channel


def test_nfr_com_03_invalid_core_event_is_not_published():
    event = _event_example("core.trip.cancelled")
    event["event_id"] = "not-a-uuid"
    connection = PublisherConnection()
    publisher = EventPublisher(connection)
    with pytest.raises(EventValidationError, match="Invalid event envelope"):
        publisher.publish(event)
    assert connection.publisher_channel.published == []


@pytest.mark.parametrize(
    ("consumer_type", "consumer_name"),
    ((TicketingConsumer, "ticketing"),),
)
def test_nfr_com_03_consumer_event_contract_catalogue(consumer_type, consumer_name):
    for path in sorted((contracts.CONTRACTS / "events").glob("core.*-v*.schema.json")):
        document = contracts.load(path)
        if consumer_name not in document["x-consumers"]:
            continue
        for event in document["examples"]:
            processed = []
            consumer_type(lambda received: processed.append(received)).handle(
                event,
                lambda _event_id: False,
            )
            assert processed == [event]


def test_nfr_com_03_notification_worker_contract_catalogue():
    handled = []
    worker = _notification_worker(handled)
    examples = [
        (path.name, event)
        for path in sorted((contracts.CONTRACTS / "events").glob("core.*-v*.schema.json"))
        if "notification" in (document := contracts.load(path))["x-consumers"]
        for event in document["examples"]
    ]
    assert examples

    for tag, (name, event) in enumerate(examples, start=1):
        channel = WorkerChannel()
        worker.process(None, channel, tag, body(event))
        assert channel.calls == [("ack", tag)], name

    assert [str(event.event_id) for event in handled] == [
        event["event_id"] for _, event in examples
    ]
