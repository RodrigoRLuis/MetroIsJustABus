import json
import uuid
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from referencing import Registry, Resource
from referencing.exceptions import Unresolvable
from referencing.jsonschema import DRAFT202012

CONTRACTS_DIR = Path(__file__).resolve().parents[2] / "contracts"
ENVELOPE_SCHEMA = "core-event-v1.schema.json"


class EventValidationError(ValueError):
    """Raised when an event does not match its contract."""


class EventSchemaUnavailableError(EventValidationError):
    """Raised when a required event schema cannot be loaded or resolved."""


def _read_schema(path: Path) -> dict[str, Any]:
    try:
        schema = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise EventSchemaUnavailableError(
            f"Unable to load event schema {path}: {error}"
        ) from error
    if not isinstance(schema, dict):
        raise EventSchemaUnavailableError(f"Event schema {path} must contain a JSON object")
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as error:
        raise EventSchemaUnavailableError(
            f"Invalid event schema {path}: {error.message}"
        ) from error
    return schema


def _validation_message(errors: list[Any]) -> str:
    errors.sort(key=lambda error: tuple(str(part) for part in error.absolute_path))
    return "; ".join(
        f"{'/'.join(str(part) for part in error.absolute_path) or '<root>'}: {error.message}"
        for error in errors
    )


class EventContractValidator:
    def __init__(self, contracts_dir: Path = CONTRACTS_DIR):
        self.contracts_dir = contracts_dir
        events_dir = contracts_dir / "events"
        schemas_dir = contracts_dir / "schemas"
        envelope_path = events_dir / ENVELOPE_SCHEMA
        event_paths = sorted(
            path
            for path in events_dir.glob("*.schema.json")
            if path.name != ENVELOPE_SCHEMA
        )
        schema_paths = sorted(schemas_dir.glob("*.schema.json"))
        if not envelope_path.is_file():
            raise EventSchemaUnavailableError(
                f"Missing shared event envelope schema: {envelope_path}"
            )
        if not event_paths:
            raise EventSchemaUnavailableError(f"No event-type schemas found in {events_dir}")

        documents: dict[Path, dict[str, Any]] = {}
        for path in [envelope_path, *event_paths, *schema_paths]:
            documents[path.resolve()] = _read_schema(path)

        resources = []
        for path, schema in documents.items():
            resource = Resource(contents=schema, specification=DRAFT202012)
            resources.append((path.as_uri(), resource))
            schema_id = schema.get("$id")
            if isinstance(schema_id, str):
                resources.append((schema_id, resource))
        registry = Registry().with_resources(resources)

        self._envelope_validator = self._make_validator(envelope_path.resolve().as_uri(), registry)
        self._event_validators: dict[tuple[str, int], Draft202012Validator] = {}
        self._event_consumers: dict[tuple[str, int], frozenset[str]] = {}
        for path in event_paths:
            schema = documents[path.resolve()]
            properties = schema.get("properties", {})
            event_type = properties.get("event_type", {}).get("const")
            version = properties.get("event_version", {}).get("const")
            if not isinstance(event_type, str) or type(version) is not int or version < 1:
                raise EventSchemaUnavailableError(
                    f"Event schema {path} must declare a string event_type and "
                    "positive integer version"
                )
            expected_name = f"{event_type}-v{version}.schema.json"
            if path.name != expected_name:
                raise EventSchemaUnavailableError(
                    f"Event schema {path} does not match its declared contract {expected_name}"
                )
            key = (event_type, version)
            if key in self._event_validators:
                raise EventSchemaUnavailableError(
                    f"Duplicate event schema for {event_type} version {version}"
                )
            consumers = schema.get("x-consumers")
            if (
                not isinstance(consumers, list)
                or not consumers
                or any(not isinstance(consumer, str) or not consumer for consumer in consumers)
            ):
                raise EventSchemaUnavailableError(
                    f"Event schema {path} must declare a non-empty x-consumers list"
                )
            self._event_validators[key] = self._make_validator(
                path.resolve().as_uri(), registry
            )
            self._event_consumers[key] = frozenset(consumers)

    @staticmethod
    def _make_validator(schema_uri: str, registry: Registry) -> Draft202012Validator:
        return Draft202012Validator(
            {"$ref": schema_uri},
            registry=registry,
            format_checker=Draft202012Validator.FORMAT_CHECKER,
        )

    def validate(self, event: Any, consumer: str | None = None) -> None:
        self._validate(self._envelope_validator, event, "event envelope")
        event_type = event["event_type"]
        version = event["event_version"]
        if event_type not in {key[0] for key in self._event_validators}:
            raise EventValidationError(f"Unknown event type: {event_type}")
        validator = self._event_validators.get((event_type, version))
        if validator is None:
            raise EventValidationError(
                f"Unsupported event version {version} for event type {event_type}"
            )
        self._validate(validator, event, f"{event_type} version {version} event")
        if consumer is not None and consumer not in self._event_consumers[(event_type, version)]:
            raise EventValidationError(
                f"Event type {event_type} version {version} is not assigned to {consumer}"
            )

    @staticmethod
    def _validate(
        validator: Draft202012Validator, event: Any, contract_name: str
    ) -> None:
        try:
            errors = list(validator.iter_errors(event))
        except Unresolvable as error:
            raise EventSchemaUnavailableError(
                f"Unable to resolve a reference while validating {contract_name}: {error}"
            ) from error
        if errors:
            raise EventValidationError(
                f"Invalid {contract_name}: {_validation_message(errors)}"
            )


@lru_cache(maxsize=1)
def _default_validator() -> EventContractValidator:
    return EventContractValidator()


def validate_event(event: Any, consumer: str | None = None) -> None:
    """Validate an event envelope and its catalogued event-type/version contract."""
    _default_validator().validate(event, consumer)


def event_envelope(
    event_type: str,
    data: dict[str, Any],
    correlation_id: str,
    producer: str,
    occurred_at: datetime | None = None,
    event_version: int = 1,
) -> dict[str, Any]:
    """Build an event in the shared envelope; occurred_at defaults to now and is given in UTC.

    event_version names the event-type schema the data follows; it only moves past 1 for event
    types that have a newer `<event_type>-v<N>.schema.json`.
    """
    instant = occurred_at or datetime.now(timezone.utc)
    return {
        "event_id": str(uuid.uuid4()),
        "event_type": event_type,
        "event_version": event_version,
        "occurred_at": instant.astimezone(timezone.utc).isoformat(),
        "producer": producer,
        "correlation_id": correlation_id,
        "data": data,
    }


def serialize_event(event: dict[str, Any]) -> bytes:
    validate_event(event)
    return json.dumps(event, separators=(",", ":"), sort_keys=True).encode("utf-8")
