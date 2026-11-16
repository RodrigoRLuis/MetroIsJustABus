"""Pure notification rules: what an event means, with no I/O."""

import json
import re
from datetime import datetime, timezone
from typing import Any

TARGET_TYPES = ("line", "stop", "trip")
CHANNELS = ("in_app",)
CATEGORIES = ("disruption", "network_change")

# Project convention for notification delivery: 4 retries, 2 s per attempt (~25 s worst case).
BACKOFF_SECONDS = (1, 2, 4, 8)
DELIVERY_TIMEOUT_SECONDS = 2.0

_UUID = re.compile(r"^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$")
_EVENT_TYPE = re.compile(r"^[a-z]+\.[a-z_]+\.[a-z_]+$")
_ENVELOPE_FIELDS = (
    "event_id",
    "event_type",
    "event_version",
    "occurred_at",
    "producer",
    "correlation_id",
    "data",
)
_NETWORK_ENTITIES = ("line", "stop", "schedule", "trip")


class Conflict(Exception):
    """A uniqueness rule rejected the change."""


class InvalidEvent(ValueError):
    """The message can never be processed, however often it is redelivered."""


def is_uuid(value: Any) -> bool:
    return isinstance(value, str) and _UUID.match(value) is not None


def parse_event(body: bytes | str) -> dict[str, Any]:
    """Validate the envelope and return the event with `occurred_at` as a UTC datetime."""
    try:
        event = json.loads(body)
    except (ValueError, UnicodeDecodeError) as error:
        raise InvalidEvent("body is not valid JSON") from error
    if not isinstance(event, dict):
        raise InvalidEvent("event is not an object")
    for field in _ENVELOPE_FIELDS:
        if field not in event:
            raise InvalidEvent(f"missing envelope field {field}")
    if not is_uuid(event["event_id"]):
        raise InvalidEvent("event_id is not a UUID")
    if not isinstance(event["event_type"], str) or not _EVENT_TYPE.match(event["event_type"]):
        raise InvalidEvent("event_type is not <component>.<entity>.<past-verb>")
    if not isinstance(event["correlation_id"], str) or not event["correlation_id"]:
        raise InvalidEvent("correlation_id is empty")
    if not isinstance(event["data"], dict):
        raise InvalidEvent("data is not an object")
    try:
        occurred_at = datetime.fromisoformat(event["occurred_at"])
    except (TypeError, ValueError) as error:
        raise InvalidEvent("occurred_at is not an ISO 8601 instant") from error
    if occurred_at.tzinfo is None:
        raise InvalidEvent("occurred_at has no UTC offset")
    return {
        **event,
        "event_id": event["event_id"].lower(),
        "occurred_at": occurred_at.astimezone(timezone.utc),
    }


def category_of(event_type: str) -> str | None:
    """Category a passenger can opt in to, or None when the event is not a relevant change."""
    component, entity, verb = event_type.split(".")
    if component != "core":
        return None
    # A cancellation is a kind of disruption in the domain language, whatever entity carries it.
    if entity == "disruption" or (entity == "trip" and verb == "cancelled"):
        return "disruption"
    if entity in _NETWORK_ENTITIES:
        return "network_change"
    return None


def references(data: dict[str, Any]) -> set[tuple[str, str]]:
    """Every line, stop and trip the event names (ADR-004). Malformed references are ignored."""
    found: set[tuple[str, str]] = set()
    for target_type in TARGET_TYPES:
        single = data.get(f"{target_type}_id")
        several = data.get(f"{target_type}_ids")
        candidates = [single] + (several if isinstance(several, list) else [])
        found.update((target_type, value.lower()) for value in candidates if is_uuid(value))
    return found


def subject_key(event: dict[str, Any]) -> str | None:
    """Identity of the thing the event updates, used to spot stale updates."""
    entity = event["event_type"].split(".")[1]
    subject_id = event["data"].get(f"{entity}_id")
    return f"{entity}:{subject_id.lower()}" if is_uuid(subject_id) else None


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
