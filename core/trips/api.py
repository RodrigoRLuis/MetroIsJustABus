"""HTTP handlers for GET /api/v1/trips and GET /api/v1/trips/{trip_id}: validate input, call the
service, map results and errors. Both endpoints are public (FR-INF-09, TD-014)."""

import base64
import binascii
import json
import re
import uuid
from datetime import date, datetime
from typing import Any

from flask import Blueprint, current_app, jsonify, request

from core.database import connect
from core.trips.model import Position, TripFilter
from core.trips.repository import TripRepository
from core.trips.service import TripNotFound, TripService
from platform_common.runtime import error_response, required_env

DEFAULT_LIMIT = 100
MAX_LIMIT = 500
CURSOR_VERSION = 1

UUID_PATTERN = re.compile(r"^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$")
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
INSTANT_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$"
)
LIMIT_PATTERN = re.compile(r"^\d{1,4}$")

blueprint = Blueprint("trips", __name__)


class RequestInvalid(ValueError):
    """The request is malformed; answered with 400 VALIDATION_ERROR."""


def parse_uuid(name: str, value: str) -> uuid.UUID:
    if not UUID_PATTERN.match(value):
        raise RequestInvalid(f"{name} must be a UUID.")
    return uuid.UUID(value)


def parse_date(name: str, value: str) -> date:
    try:
        if DATE_PATTERN.match(value):
            return date.fromisoformat(value)
    except ValueError:
        pass
    raise RequestInvalid(f"{name} must be a date (YYYY-MM-DD).")


def parse_instant(name: str, value: str) -> datetime:
    try:
        if INSTANT_PATTERN.match(value):
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        pass
    raise RequestInvalid(f"{name} must be a date-time with a time zone, for example ...Z.")


def parse_limit(value: str | None) -> int:
    if value is None:
        return DEFAULT_LIMIT
    if LIMIT_PATTERN.match(value) and 1 <= int(value) <= MAX_LIMIT:
        return int(value)
    raise RequestInvalid(f"limit must be an integer from 1 to {MAX_LIMIT}.")


def encode_cursor(position: Position) -> str:
    payload = {
        "v": CURSOR_VERSION,
        "u": position.updated_at.isoformat(),
        "t": str(position.trip_id),
    }
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_cursor(value: str) -> Position:
    try:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        payload = json.loads(raw)
        if not isinstance(payload, dict) or payload.get("v") != CURSOR_VERSION:
            raise ValueError("unknown cursor version")
        updated_at = datetime.fromisoformat(payload["u"])
        if updated_at.tzinfo is None:
            raise ValueError("cursor instant without time zone")
        return Position(updated_at, parse_uuid("cursor", payload["t"]))
    except (binascii.Error, UnicodeDecodeError, ValueError, KeyError, TypeError) as error:
        raise RequestInvalid("cursor was not issued by core.") from error


def optional(name: str, parse: Any) -> Any:
    value = request.args.get(name)
    return None if value is None else parse(name, value)


def service(connection: Any) -> TripService:
    return TripService(TripRepository(connection))


def database_url() -> str:
    return current_app.config.get("CORE_DATABASE_URL") or required_env("CORE_DATABASE_URL")


@blueprint.get("/api/v1/trips/<trip_id>")
def get_trip(trip_id: str) -> Any:
    trip_uuid = parse_uuid("trip_id", trip_id)
    with connect(database_url()) as connection:
        trip = service(connection).get_trip(trip_uuid)
    return jsonify(trip)


@blueprint.get("/api/v1/trips")
def list_trips() -> Any:
    filters = TripFilter(
        line_id=optional("line_id", parse_uuid),
        service_day_from=optional("service_day_from", parse_date),
        service_day_to=optional("service_day_to", parse_date),
        updated_since=optional("updated_since", parse_instant),
    )
    if filters.service_day_from and filters.service_day_to:
        if filters.service_day_from > filters.service_day_to:
            raise RequestInvalid("service_day_from must not be after service_day_to.")
    cursor = request.args.get("cursor")
    after = decode_cursor(cursor) if cursor is not None else None
    limit = parse_limit(request.args.get("limit"))

    with connect(database_url()) as connection:
        items, next_position = service(connection).list_trips(filters, after, limit)
    next_cursor = encode_cursor(next_position) if next_position else None
    return jsonify({"items": items, "next_cursor": next_cursor})


@blueprint.errorhandler(RequestInvalid)
def request_invalid(error: RequestInvalid) -> Any:
    return error_response("VALIDATION_ERROR", str(error), 400)


@blueprint.errorhandler(TripNotFound)
def trip_not_found(error: TripNotFound) -> Any:
    return error_response("TRIP_NOT_FOUND", "No trip with this id exists.", 404)
