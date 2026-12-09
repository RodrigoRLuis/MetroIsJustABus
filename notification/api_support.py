"""Helpers shared by notification's passenger API packages (subscriptions, notifications)."""

import re
import uuid
from datetime import datetime, timezone
from typing import Any

from flask import current_app

from platform_common.runtime import required_env

# Canonical lower-case form, as in contracts/schemas/common-v1.schema.json.
UUID_PATTERN = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


class RequestInvalid(ValueError):
    """The request is malformed; answered with 400 VALIDATION_ERROR."""


def parse_uuid(name: str, value: Any) -> uuid.UUID:
    if not isinstance(value, str) or not UUID_PATTERN.match(value):
        raise RequestInvalid(f"{name} must be a UUID.")
    return uuid.UUID(value)


def database_url() -> str:
    return current_app.config.get("NOTIFICATION_DATABASE_URL") or required_env(
        "NOTIFICATION_DATABASE_URL"
    )


def utc(value: datetime) -> str:
    """An instant in UTC with a Z suffix, as utc_instant in common-v1.schema.json requires."""
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
