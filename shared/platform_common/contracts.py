"""Event contract loading and validation utilities.

All components (Core, Ticketing, Notification) can use this module to validate
outgoing and incoming domain events against their versioned JSON Schemas in `contracts/events/`.

Requirements: NFR-COM-03, NFR-COM-08, NFR-TST-04.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

CONTRACTS_DIR = Path(__file__).parents[2] / "contracts" / "events"

# Cache loaded and compiled validators for efficiency
_VALIDATORS_CACHE: dict[str, Draft202012Validator] = {}
_ENVELOPE_VALIDATOR: Draft202012Validator | None = None


class ContractValidationError(ValueError):
    """Raised when an event does not adhere to its JSON Schema contract."""


def get_contracts_dir() -> Path:
    """Return the path to the directory containing event JSON Schemas."""
    return CONTRACTS_DIR


def get_schema_path(event_type: str, version: int = 1) -> Path:
    """Return the absolute path for a specific event type and version schema."""
    filename = f"{event_type}-v{version}.schema.json"
    return CONTRACTS_DIR / filename


def load_event_schema(event_type: str, version: int = 1) -> dict[str, Any]:
    """Load the raw JSON Schema document for a given event type and version."""
    schema_path = get_schema_path(event_type, version)
    if not schema_path.exists():
        msg = f"Event schema not found for {event_type} v{version}: {schema_path}"
        raise FileNotFoundError(msg)
    return json.loads(schema_path.read_text(encoding="utf-8"))


def load_envelope_schema(version: int = 1) -> dict[str, Any]:
    """Load the generic event envelope schema for a given version."""
    schema_path = CONTRACTS_DIR / f"core-event-v{version}.schema.json"
    if not schema_path.exists():
        raise FileNotFoundError(f"Envelope schema not found: {schema_path}")
    return json.loads(schema_path.read_text(encoding="utf-8"))


def get_validator_for_event_type(event_type: str, version: int = 1) -> Draft202012Validator:
    """Get or compile a validator for a given event type."""
    cache_key = f"{event_type}:v{version}"
    if cache_key not in _VALIDATORS_CACHE:
        schema = load_event_schema(event_type, version)
        _VALIDATORS_CACHE[cache_key] = Draft202012Validator(schema)
    return _VALIDATORS_CACHE[cache_key]


def get_envelope_validator(version: int = 1) -> Draft202012Validator:
    """Get or compile a validator for the envelope schema."""
    global _ENVELOPE_VALIDATOR
    if _ENVELOPE_VALIDATOR is None:
        schema = load_envelope_schema(version)
        _ENVELOPE_VALIDATOR = Draft202012Validator(schema)
    return _ENVELOPE_VALIDATOR


def validate_event_envelope(event: dict[str, Any]) -> None:
    """Validate that an event complies with the base envelope schema."""
    validator = get_envelope_validator(event.get("event_version", 1))
    errors = sorted(validator.iter_errors(event), key=lambda e: e.path)
    if errors:
        first = errors[0]
        field_path = ".".join(str(p) for p in first.path) or "(root)"
        raise ContractValidationError(
            f"Event envelope validation failed at {field_path}: {first.message}"
        )


def validate_event(event: dict[str, Any]) -> None:
    """Validate an event against its specific versioned event schema.

    Raises `ContractValidationError` if invalid, or `FileNotFoundError` if no schema exists.
    """
    if not isinstance(event, dict):
        raise ContractValidationError("Event must be a JSON object (dict)")

    # Validate against envelope first
    validate_event_envelope(event)

    event_type = event.get("event_type")
    event_version = event.get("event_version", 1)

    validator = get_validator_for_event_type(event_type, event_version)
    errors = sorted(validator.iter_errors(event), key=lambda e: e.path)
    if errors:
        first = errors[0]
        field_path = ".".join(str(p) for p in first.path) or "(root)"
        msg = (
            f"Event validation failed for '{event_type}' v{event_version} "
            f"at {field_path}: {first.message}"
        )
        raise ContractValidationError(msg)


def list_supported_event_types(version: int = 1) -> list[str]:
    """List all event types that have a schema defined for the given version."""
    suffix = f"-v{version}.schema.json"
    types = []
    if CONTRACTS_DIR.exists():
        for path in CONTRACTS_DIR.glob(f"*{suffix}"):
            if path.name.startswith("core-event-"):
                continue  # Skip envelope schema
            event_type = path.name[: -len(suffix)]
            types.append(event_type)
    return sorted(types)
