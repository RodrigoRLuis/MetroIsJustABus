"""Helpers shared by notification's passenger API packages (subscriptions, notifications)."""

import re
import uuid
from datetime import datetime, timezone
from typing import Any

from flask import current_app, request

from platform_common.runtime import required_env

# Canonical lower-case form, as in contracts/schemas/common-v1.schema.json.
UUID_PATTERN = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
# utc_instant of common-v1.schema.json: a Z suffix and at most six fractional digits. Hours stop at
# 23, because newer Pythons would read 24:00 as midnight of the next day.
UTC_INSTANT_PATTERN = re.compile(
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9](\.[0-9]{1,6})?Z$"
)


class RequestInvalid(ValueError):
    """The request is malformed; answered with 400 VALIDATION_ERROR."""


def parse_uuid(name: str, value: Any) -> uuid.UUID:
    if not isinstance(value, str) or not UUID_PATTERN.match(value):
        raise RequestInvalid(f"{name} must be a UUID.")
    return uuid.UUID(value)


def parse_utc_instant(name: str, value: Any) -> datetime:
    """An instant in UTC with a Z suffix, kept to the microsecond. A local time or another offset
    is refused: a local time is ambiguous on the night the clocks go back (NFR-DAT-03)."""
    if isinstance(value, str) and UTC_INSTANT_PATTERN.match(value):
        try:
            return datetime.fromisoformat(value[:-1]).replace(tzinfo=timezone.utc)
        except ValueError:
            pass  # a day or month out of range, such as 2026-02-30
    raise RequestInvalid(f"{name} must be a UTC instant such as 2026-10-25T00:30:00Z.")


def json_object(fields: set[str]) -> dict[str, Any]:
    """The JSON body, which must be an object with exactly these fields."""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise RequestInvalid("The body must be a JSON object.")
    missing, unknown = sorted(fields - set(body)), sorted(set(body) - fields)
    if missing:
        raise RequestInvalid(f"{missing[0]} is required.")
    if unknown:
        raise RequestInvalid(f"{unknown[0]} is not a known field.")
    return body


def database_url() -> str:
    return current_app.config.get("NOTIFICATION_DATABASE_URL") or required_env(
        "NOTIFICATION_DATABASE_URL"
    )


def utc(value: datetime) -> str:
    """An instant in UTC with a Z suffix, as utc_instant in common-v1.schema.json requires."""
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
