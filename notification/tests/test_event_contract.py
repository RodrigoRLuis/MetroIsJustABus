"""Messages from the core event queue are checked against contracts/events/ (NFR-COM-03, NFR-SEC-08,
NFR-COM-08, NFR-SEC-06; TD-002 of add-core-event-consumer)."""

import json
import uuid
from datetime import datetime, timezone

import pytest
from jsonschema import Draft202012Validator

from notification.events.contract import Contracts, MalformedEvent, load_contracts, parse
from platform_common.events import serialize_event
from testsupport.contracts import CONTRACTS, load
from testsupport.core_events import body, core_event


def routed_to_notification() -> set[str]:
    types = set()
    for path in (CONTRACTS / "events").glob("core.*-v1.schema.json"):
        document = load(path)
        if "notification" in document.get("x-consumers", []):
            types.add(document["properties"]["event_type"]["const"])
    return types


def with_changes(base_type: str, /, **changes) -> bytes:
    event = core_event(base_type)
    for key, value in changes.items():
        if value is None:
            event.pop(key)
        else:
            event[key] = value
    return body(event)


def test_nfr_com_03_consumed_event_types_and_queue_come_from_contracts():
    contracts = load_contracts()

    assert contracts.queue == "notification.core-events.v1"
    assert set(contracts.validators) == routed_to_notification()
    assert len(contracts.validators) == 19
    assert "core.account.deleted" in contracts.validators
    assert "core.trip.scheduled" not in contracts.validators


@pytest.mark.parametrize("event_type", sorted(routed_to_notification()))
def test_nfr_com_03_every_consumed_event_example_is_valid(event_type):
    sent = core_event(event_type, correlation_id="corr-1")

    event = parse(body(sent))

    assert event.event_id == uuid.UUID(sent["event_id"])
    assert event.event_type == event_type
    assert event.occurred_at == datetime.fromisoformat(sent["occurred_at"])
    assert event.occurred_at.tzinfo is not None
    assert event.correlation_id == "corr-1"
    assert event.data == sent["data"]


@pytest.mark.parametrize("event_type", sorted(routed_to_notification()))
def test_nfr_com_03_test_bodies_match_core_wire_format(event_type):
    # body() skips serialize_event's validation so tests can send broken events; for a valid event
    # it must still produce exactly the bytes core publishes.
    sent = core_event(event_type)

    assert body(sent) == serialize_event(sent)


def test_nfr_dat_03_occurred_at_with_offset_is_read_as_an_instant():
    sent = core_event("core.trip.delayed", occurred_at="2026-10-25T01:30:00+01:00")

    event = parse(body(sent))

    assert event.occurred_at == datetime(2026, 10, 25, 0, 30, tzinfo=timezone.utc)


TRIP_DATA_WITHOUT_ID = {
    key: value
    for key, value in core_event("core.trip.delayed")["data"].items()
    if key != "trip_id"
}

MALFORMED = {
    "not UTF-8": (b"\xff\xfe{}", "the body is not UTF-8"),
    "not JSON": (b"{not json", "the body is not JSON"),
    "not an object": (b"[1, 2]", "the body is not a JSON object"),
    "unknown event type": (
        with_changes("core.trip.delayed", event_type="core.trip.teleported"),
        "event_type is not a type notification consumes",
    ),
    "event type not routed to notification": (
        body(core_event("core.trip.scheduled")),
        "event_type is not a type notification consumes",
    ),
    "no event type": (
        with_changes("core.trip.delayed", event_type=None),
        "event_type is not a type notification consumes",
    ),
    "event version 2": (
        with_changes("core.trip.delayed", event_version=2),
        "event_version: const 1",
    ),
    "event id not a UUID": (
        with_changes("core.trip.delayed", event_id="not-a-uuid"),
        "event_id: format uuid",
    ),
    "occurred_at not a date-time": (
        with_changes("core.trip.delayed", occurred_at="yesterday"),
        "occurred_at: format date-time",
    ),
    "occurred_at without offset": (
        with_changes("core.trip.delayed", occurred_at="2026-12-07T10:00:00"),
        "occurred_at: format date-time",
    ),
    "occurred_at on a leap second": (
        with_changes("core.trip.delayed", occurred_at="2026-12-31T23:59:60Z"),
        "occurred_at: format date-time",
    ),
    "no correlation id": (
        with_changes("core.trip.delayed", correlation_id=None),
        "(envelope): required correlation_id",
    ),
    "data not an object": (with_changes("core.trip.delayed", data=[1]), "data: type object"),
    "data without its id": (
        with_changes("core.trip.delayed", data=TRIP_DATA_WITHOUT_ID),
        "data: required trip_id",
    ),
    "account id in upper case": (
        with_changes(
            "core.account.deleted", data={"account_id": "97DA7EE2-FFC0-4E18-B65D-16C688D4609E"}
        ),
        "data/account_id: pattern",
    ),
    "account deleted without account id": (
        with_changes("core.account.deleted", data={}),
        "data: required account_id",
    ),
}


@pytest.mark.parametrize("case", sorted(MALFORMED))
def test_nfr_sec_08_malformed_messages_are_rejected(case):
    message, reason = MALFORMED[case]

    with pytest.raises(MalformedEvent) as raised:
        parse(message)

    assert raised.value.reason == reason


@pytest.mark.parametrize("occurred_at", ["2026-12-07 10:00:00", "yesterday"])
def test_nfr_sec_08_occurred_at_python_cannot_read_is_rejected(occurred_at):
    # A validator that accepts anything stands for a format check that disagrees with Python.
    permissive = Contracts(queue="test", validators={"core.trip.delayed": Draft202012Validator({})})

    with pytest.raises(MalformedEvent) as raised:
        parse(with_changes("core.trip.delayed", occurred_at=occurred_at), permissive)

    assert raised.value.reason == "occurred_at: format date-time"


def test_nfr_sec_08_rejection_keeps_event_and_correlation_ids_for_the_log():
    event = core_event("core.trip.delayed", correlation_id="c" * 300)
    event["event_version"] = 2

    with pytest.raises(MalformedEvent) as raised:
        parse(body(event))

    assert raised.value.event_id == event["event_id"]
    assert raised.value.correlation_id == "c" * 100

    for not_loggable in ("not-a-uuid", 42):
        event["event_id"] = not_loggable
        with pytest.raises(MalformedEvent) as raised:
            parse(body(event))
        assert raised.value.event_id is None


def test_nfr_com_08_unknown_fields_are_ignored():
    sent = core_event("core.trip.delayed")
    sent["trace_parent"] = "00-unknown-envelope-field"
    sent["data"]["platform"] = "2"

    event = parse(body(sent))

    assert event.event_id == uuid.UUID(sent["event_id"])
    # Data is kept as core sent it, unknown fields included: it becomes the snapshot (#44).
    assert event.data["platform"] == "2"


def test_nfr_sec_06_rejection_reason_holds_no_values():
    secret = "Ana-Silva-97da7ee2"
    cases = [
        with_changes("core.account.deleted", data={"account_id": secret}),
        with_changes("core.account.deleted", event_id=secret),
        with_changes("core.account.deleted", occurred_at=secret),
        with_changes("core.account.deleted", producer=secret),
    ]
    for message in cases:
        with pytest.raises(MalformedEvent) as raised:
            parse(message)
        assert secret not in raised.value.reason
        assert secret not in str(raised.value)
        assert raised.value.event_id != secret


def test_nfr_com_03_contracts_load_from_another_directory(tmp_path):
    # Only contracts/events and contracts/schemas are needed, wherever they sit.
    for folder in ("events", "schemas"):
        (tmp_path / folder).mkdir()
        for path in (CONTRACTS / folder).glob("*.schema.json"):
            (tmp_path / folder / path.name).write_text(path.read_text(encoding="utf-8"))

    contracts = load_contracts(tmp_path)

    assert set(contracts.validators) == routed_to_notification()
    message = json.loads(body(core_event("core.stop.updated")))
    assert parse(json.dumps(message).encode(), contracts).event_type == "core.stop.updated"


def contracts_with_a_v2(directory, event_type: str):
    """contracts/ with a v2 of one event type next to its v1, as contracts/README.md asks for a
    breaking change."""
    for folder in ("events", "schemas"):
        (directory / folder).mkdir()
        for path in (CONTRACTS / folder).glob("*.schema.json"):
            (directory / folder / path.name).write_text(path.read_text(encoding="utf-8"))
    v2 = load(CONTRACTS / "events" / f"{event_type}-v1.schema.json")
    v2["properties"]["event_version"]["const"] = 2
    v2.pop("$id", None)
    v2["examples"] = []
    (directory / "events" / f"{event_type}-v2.schema.json").write_text(json.dumps(v2))
    return directory


def test_nfr_com_08_a_new_event_version_does_not_replace_v1(tmp_path):
    contracts = load_contracts(contracts_with_a_v2(tmp_path, "core.line.updated"))

    assert set(contracts.validators) == routed_to_notification()
    assert parse(body(core_event("core.line.updated")), contracts).event_type == "core.line.updated"


def test_nfr_com_08_an_event_version_notification_does_not_handle_is_rejected(tmp_path):
    contracts = load_contracts(contracts_with_a_v2(tmp_path, "core.line.updated"))
    sent = core_event("core.line.updated")
    sent["event_version"] = 2

    with pytest.raises(MalformedEvent) as raised:
        parse(body(sent), contracts)

    assert raised.value.reason == "event_version: const 1"
    assert raised.value.event_id == sent["event_id"]


def test_nfr_com_03_contracts_without_a_notification_queue_fail_at_start(tmp_path):
    (tmp_path / "events").mkdir()
    (tmp_path / "schemas").mkdir()
    scheduled = CONTRACTS / "events" / "core.trip.scheduled-v1.schema.json"
    (tmp_path / "events" / scheduled.name).write_text(scheduled.read_text(encoding="utf-8"))

    with pytest.raises(RuntimeError, match="Expected one notification queue"):
        load_contracts(tmp_path)
