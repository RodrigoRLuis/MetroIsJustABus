import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError
from referencing import Registry, Resource


def get_event_validator(schema_path: Path) -> Draft202012Validator:
    envelope_text = Path("contracts/events/envelope.schema.json").read_text(encoding="utf-8")
    envelope_doc = json.loads(envelope_text)
    target_doc = json.loads(schema_path.read_text(encoding="utf-8"))
    registry = Registry().with_resource(envelope_doc["$id"], Resource.from_contents(envelope_doc))
    return Draft202012Validator(target_doc, registry=registry)


def test_event_contract_is_valid_json_schema_document():
    path = Path("contracts/events/core-event-v1.schema.json")
    if path.exists():
        document = json.loads(path.read_text(encoding="utf-8"))
        assert document["$id"].endswith("core-event-v1.schema.json")
        assert "event_id" in document["required"]

    envelope_path = Path("contracts/events/envelope.schema.json")
    envelope_doc = json.loads(envelope_path.read_text(encoding="utf-8"))
    assert envelope_doc["$id"].endswith("envelope.v1.schema.json")
    assert "event_id" in envelope_doc["required"]
    assert "correlation_id" in envelope_doc["required"]


def test_nfr_com_03_event_contract_validation():
    trip_path = Path("contracts/events/core.trip.cancelled.v1.schema.json")
    disruption_path = Path("contracts/events/core.disruption.changed.v1.schema.json")
    trip_validator = get_event_validator(trip_path)
    disruption_validator = get_event_validator(disruption_path)

    valid_trip = {
        "event_id": "11111111-1111-4111-8111-111111111111",
        "event_type": "core.trip.cancelled",
        "event_version": 1,
        "occurred_at": "2026-11-13T10:00:00Z",
        "producer": "core",
        "correlation_id": "22222222-2222-4222-8222-222222222222",
        "data": {
            "trip_id": "33333333-3333-4333-8333-333333333333",
            "cancelled_at": "2026-11-13T10:01:00Z",
            "reason": "Vehicle unavailable",
        },
    }
    trip_validator.validate(valid_trip)

    valid_disruption = {
        "event_id": "44444444-4444-4444-8444-444444444444",
        "event_type": "core.disruption.changed",
        "event_version": 1,
        "occurred_at": "2026-11-13T11:00:00Z",
        "producer": "core",
        "correlation_id": "55555555-5555-4555-8555-555555555555",
        "data": {
            "disruption_id": "66666666-6666-4666-8666-666666666666",
            "status": "active",
            "description": "Stop temporarily closed",
            "stop_ids": ["77777777-7777-4777-8777-777777777777"],
        },
    }
    disruption_validator.validate(valid_disruption)

    # Invalid: missing required envelope field (event_id)
    invalid_envelope = dict(valid_trip)
    del invalid_envelope["event_id"]
    with pytest.raises(ValidationError):
        trip_validator.validate(invalid_envelope)

    # Invalid: invalid domain status enum
    invalid_disruption = dict(valid_disruption)
    invalid_disruption["data"] = {
        "disruption_id": "66666666-6666-4666-8666-666666666666",
        "status": "not_a_valid_status",
        "description": "Invalid status",
    }
    with pytest.raises(ValidationError):
        disruption_validator.validate(invalid_disruption)
