"""Core events as notification consumes them, checked against contracts/events/
(add-core-event-consumer, TD-002).

The event types and the queue come from the contracts' x-consumers and x-queues, the same source
core binds the queue from. Validation is a tolerant reader: top-level keys outside the envelope are
dropped first, and the data schemas allow fields they do not define (contracts/README.md).
"""

import json
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any
from uuid import UUID

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError, best_match
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

CONSUMER = "notification"
# In the image the contracts sit next to the package (/app/contracts), as they do in the repository.
CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"
ENVELOPE_FIELDS = (
    "event_id",
    "event_type",
    "event_version",
    "occurred_at",
    "producer",
    "correlation_id",
    "data",
)
# A correlation id is any string a client sent; only a bounded prefix goes into the logs.
MAX_LOGGED_CORRELATION_ID = 100
# The event version whose data the service handles (TD-002). After a breaking change, core adds a
# <event_type>-v2.schema.json next to v1 (contracts/README.md). That file must neither replace the
# v1 contract nor make v2 events acceptable before notification handles them.
HANDLED_EVENT_VERSION = 1


class MalformedEvent(ValueError):
    """A message that is not a valid event of a type notification consumes.

    The reason names the failing field and schema rule, never the value, so that a rejected message
    cannot put personal data into the logs.
    """

    def __init__(self, reason: str, event_id: str | None = None, correlation_id: str = ""):
        super().__init__(reason)
        self.reason = reason
        self.event_id = event_id
        self.correlation_id = correlation_id


@dataclass(frozen=True)
class Event:
    event_id: UUID
    event_type: str
    occurred_at: datetime
    correlation_id: str
    data: dict[str, Any]


@dataclass(frozen=True)
class Contracts:
    queue: str
    validators: dict[str, Draft202012Validator]


@lru_cache(maxsize=4)
def load_contracts(directory: Path = CONTRACTS) -> Contracts:
    registry: Registry = Registry()
    event_documents: dict[str, dict[str, Any]] = {}
    for folder in ("events", "schemas"):
        for path in sorted((directory / folder).glob("*.schema.json")):
            document = json.loads(path.read_text(encoding="utf-8"))
            resource = Resource.from_contents(document, default_specification=DRAFT202012)
            uri = path.resolve().as_uri()
            registry = registry.with_resource(uri, resource)
            if "$id" in document:
                registry = registry.with_resource(document["$id"], resource)
            if folder == "events":
                event_documents[uri] = document

    validators: dict[str, Draft202012Validator] = {}
    queues: set[str] = set()
    for uri, document in event_documents.items():
        consumers = document.get("x-consumers", [])
        if CONSUMER not in consumers:
            continue
        if document["properties"]["event_version"].get("const") != HANDLED_EVENT_VERSION:
            continue
        queues.add(document["x-queues"][consumers.index(CONSUMER)])
        event_type = document["properties"]["event_type"]["const"]
        # A reference to the file's URI, so the schema's relative $refs resolve as written.
        validators[event_type] = Draft202012Validator(
            {"$ref": uri},
            registry=registry,
            format_checker=Draft202012Validator.FORMAT_CHECKER,
        )
    if len(queues) != 1:
        raise RuntimeError(
            f"Expected one {CONSUMER} queue in the event contracts, found {sorted(queues)}"
        )
    return Contracts(queue=queues.pop(), validators=validators)


def parse(body: bytes, contracts: Contracts | None = None) -> Event:
    known = contracts or load_contracts()
    try:
        message = json.loads(body.decode("utf-8"))
    except UnicodeDecodeError:
        raise MalformedEvent("the body is not UTF-8") from None
    except json.JSONDecodeError:
        raise MalformedEvent("the body is not JSON") from None
    if not isinstance(message, dict):
        raise MalformedEvent("the body is not a JSON object")

    event_id = _loggable_event_id(message.get("event_id"))
    correlation_id = message.get("correlation_id")
    if not isinstance(correlation_id, str):
        correlation_id = ""
    correlation_id = correlation_id[:MAX_LOGGED_CORRELATION_ID]
    envelope = {key: message[key] for key in ENVELOPE_FIELDS if key in message}
    event_type = envelope.get("event_type")
    validator = known.validators.get(event_type) if isinstance(event_type, str) else None
    if validator is None:
        raise MalformedEvent(
            "event_type is not a type notification consumes", event_id, correlation_id
        )
    error = best_match(validator.iter_errors(envelope))
    if error is not None:
        raise MalformedEvent(_describe(error), event_id, correlation_id)

    try:
        occurred_at = datetime.fromisoformat(envelope["occurred_at"])
    except ValueError:
        occurred_at = None
    if occurred_at is None or occurred_at.tzinfo is None:
        # The format check should have caught this. If the RFC 3339 check and Python ever disagree,
        # the event is rejected instead of crashing the worker on every redelivery.
        raise MalformedEvent("occurred_at: format date-time", event_id, correlation_id)
    return Event(
        event_id=UUID(envelope["event_id"]),
        event_type=event_type,
        occurred_at=occurred_at,
        correlation_id=envelope["correlation_id"],
        data=envelope["data"],
    )


def _loggable_event_id(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        return str(UUID(value))
    except ValueError:
        return None


def _describe(error: ValidationError) -> str:
    """The failing field and schema rule, with schema values only (never the instance's values)."""
    path = "/".join(str(part) for part in error.absolute_path) or "(envelope)"
    if error.validator == "required" and isinstance(error.instance, dict):
        missing = [name for name in error.validator_value if name not in error.instance]
        return f"{path}: required {', '.join(missing)}"
    if error.validator in ("format", "type", "const"):
        return f"{path}: {error.validator} {error.validator_value}"
    return f"{path}: {error.validator}"
