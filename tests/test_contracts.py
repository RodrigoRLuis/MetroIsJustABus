"""Contract tests for domain events crossing the message broker.

Verifies acceptance criteria for Issue #64:
- Every event type has a versioned JSON Schema document.
- Producer and consumers validate against the exact same schemas.
- Invalid payloads (missing fields, wrong types) are rejected.
- Non-breaking evolution (optional fields) vs breaking changes (new version required).

Requirements: NFR-COM-03, NFR-COM-08, NFR-TST-04.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from platform_common.contracts import (
    ContractValidationError,
    get_contracts_dir,
    list_supported_event_types,
    validate_event,
)
from platform_common.events import event_envelope

EXPECTED_EVENT_TYPES = [
    "core.disruption.created",
    "core.disruption.resolved",
    "core.disruption.updated",
    "core.disruption.withdrawn",
    "core.line.created",
    "core.line.deactivated",
    "core.line.updated",
    "core.schedule.updated",
    "core.stop.created",
    "core.stop.deactivated",
    "core.stop.updated",
    "core.trip.cancelled",
    "core.trip.created",
    "core.trip.delayed",
    "core.trip.updated",
]


SAMPLE_VALID_DATA: dict[str, dict[str, Any]] = {
    "core.trip.created": {
        "trip_id": "trip-001",
        "line_id": "line-yellow",
        "service_date": "2026-11-27",
        "capacity": 80,
        "stops": [
            {
                "stop_id": "stop-1",
                "stop_sequence": 1,
                "scheduled_departure": "08:00:00",
                "scheduled_arrival": "08:00:00",
            },
            {
                "stop_id": "stop-2",
                "stop_sequence": 2,
                "scheduled_departure": "08:15:00",
                "scheduled_arrival": "08:14:00",
            },
        ],
    },
    "core.trip.updated": {
        "trip_id": "trip-001",
        "line_id": "line-yellow",
        "capacity": 90,
    },
    "core.trip.cancelled": {
        "trip_id": "trip-001",
        "line_id": "line-yellow",
        "reason": "Severe technical fault on bus vehicle",
        "affected_stops": ["stop-1", "stop-2"],
    },
    "core.trip.delayed": {
        "trip_id": "trip-001",
        "line_id": "line-yellow",
        "delay_seconds": 600,
        "affected_stops": ["stop-1", "stop-2"],
    },
    "core.disruption.created": {
        "disruption_id": "dis-001",
        "type": "cancellation",
        "title": "Avenida Central Roadworks",
        "description": "Buses cannot pass through Avenida Central due to urgent repairs.",
        "start_time": "2026-11-27T08:00:00Z",
        "end_time": "2026-11-27T18:00:00Z",
        "affected_lines": ["line-yellow", "line-blue"],
        "affected_stops": ["stop-1", "stop-2"],
        "affected_trips": ["trip-001"],
    },
    "core.disruption.updated": {
        "disruption_id": "dis-001",
        "title": "Avenida Central Roadworks Extended",
    },
    "core.disruption.resolved": {
        "disruption_id": "dis-001",
        "resolved_at": "2026-11-27T17:30:00Z",
        "resolution_note": "Repairs finished ahead of schedule.",
        "affected_lines": ["line-yellow"],
        "affected_stops": ["stop-1"],
    },
    "core.disruption.withdrawn": {
        "disruption_id": "dis-001",
        "withdrawn_at": "2026-11-27T07:45:00Z",
        "reason": "Registered by mistake.",
    },
    "core.stop.created": {
        "stop_id": "stop-001",
        "name": "Praca do Comercio",
        "latitude": 38.7075,
        "longitude": -9.1364,
        "active": True,
    },
    "core.stop.updated": {
        "stop_id": "stop-001",
        "name": "Praca do Comercio (Sul)",
    },
    "core.stop.deactivated": {
        "stop_id": "stop-001",
        "reason": "Permanently closed for pedestrian zone expansion.",
    },
    "core.line.created": {
        "line_id": "line-yellow",
        "name": "Linha Amarela Express",
        "stops": ["stop-1", "stop-2", "stop-3"],
        "active": True,
    },
    "core.line.updated": {
        "line_id": "line-yellow",
        "name": "Linha Amarela",
    },
    "core.line.deactivated": {
        "line_id": "line-yellow",
        "reason": "Merged into Linha Verde.",
    },
    "core.schedule.updated": {
        "line_id": "line-yellow",
        "schedule_id": "sched-2026-winter",
        "valid_from": "2026-12-01",
        "valid_to": "2027-03-31",
        "affected_stops": ["stop-1", "stop-2"],
    },
}


def test_nfr_com_03_all_expected_schemas_exist():
    """Verify that every expected event type has a schema file on disk."""
    supported = list_supported_event_types(version=1)
    for expected in EXPECTED_EVENT_TYPES:
        assert expected in supported, f"Schema missing for event type: {expected}"


def test_nfr_com_03_every_schema_is_valid_json_schema_draft_2020_12():
    """Verify each schema file in contracts/events is a valid Draft 2020-12 schema."""
    contracts_dir = get_contracts_dir()
    schema_files = list(contracts_dir.glob("*.schema.json"))
    assert len(schema_files) >= 16  # 1 envelope + 15 specific events

    for schema_file in schema_files:
        content = json.loads(schema_file.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(content)
        assert content.get("$schema") == "https://json-schema.org/draft/2020-12/schema"
        assert content.get("title")


@pytest.mark.parametrize("event_type", EXPECTED_EVENT_TYPES)
def test_nfr_tst_04_sample_events_pass_validation(event_type: str):
    """Verify that a properly constructed event passes validation against its schema."""
    data = SAMPLE_VALID_DATA[event_type]
    event = event_envelope(
        event_type=event_type,
        data=data,
        correlation_id="corr-test-123",
        producer="core",
    )
    # Must not raise ContractValidationError
    validate_event(event)


def test_nfr_com_03_rejects_missing_envelope_fields():
    """Verify that omitting required envelope properties raises ContractValidationError."""
    event = {
        "event_type": "core.trip.cancelled",
        "data": SAMPLE_VALID_DATA["core.trip.cancelled"],
        # Missing event_id, event_version, occurred_at, producer, correlation_id
    }
    with pytest.raises(ContractValidationError) as exc:
        validate_event(event)
    assert "envelope validation failed" in str(exc.value)


def test_nfr_com_03_rejects_invalid_event_version():
    """Verify that event_version mismatch fails contract validation."""
    event = event_envelope(
        "core.trip.cancelled",
        SAMPLE_VALID_DATA["core.trip.cancelled"],
        correlation_id="corr-v2",
        producer="core",
    )
    event["event_version"] = 2  # Not accepted by v1 schema
    with pytest.raises(ContractValidationError):
        validate_event(event)


def test_nfr_com_03_rejects_missing_required_payload_fields():
    """Verify that missing required domain data fields causes validation to fail."""
    # core.trip.cancelled requires trip_id, line_id, affected_stops
    incomplete_data = {
        "trip_id": "trip-1",
        # Missing line_id and affected_stops
    }
    event = event_envelope(
        "core.trip.cancelled",
        incomplete_data,
        correlation_id="corr-inc",
        producer="core",
    )
    with pytest.raises(ContractValidationError) as exc:
        validate_event(event)
    assert "data" in str(exc.value)


def test_nfr_com_03_rejects_unknown_payload_fields_when_closed():
    """Verify strict validation against unexpected/unversioned properties."""
    data = dict(SAMPLE_VALID_DATA["core.trip.cancelled"])
    data["unexpected_unversioned_field"] = "bad"

    event = event_envelope(
        "core.trip.cancelled",
        data,
        correlation_id="corr-extra",
        producer="core",
    )
    with pytest.raises(ContractValidationError) as exc:
        validate_event(event)
    assert "unexpected_unversioned_field" in str(exc.value)


def test_nfr_com_08_breaking_change_requires_new_version():
    """Demonstrate that changing field types or removing required properties requires v2.

    If a producer sends delay_seconds as a string instead of integer, v1 rejects it.
    """
    bad_data = {
        "trip_id": "trip-001",
        "line_id": "line-yellow",
        "delay_seconds": "ten minutes",  # string instead of integer
        "affected_stops": ["stop-1"],
    }
    event = event_envelope(
        "core.trip.delayed",
        bad_data,
        correlation_id="corr-break",
        producer="core",
    )
    with pytest.raises(ContractValidationError):
        validate_event(event)
