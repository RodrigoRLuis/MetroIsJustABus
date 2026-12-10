"""HTTP handlers for GET /api/v1/trips, GET /api/v1/trips/{trip_id} and GET
/api/v1/stops/{stop_id}/departures, which are public (FR-INF-06, FR-INF-09, TD-014), and for the
staff capacity override PUT /api/v1/admin/trips/{trip_id}/capacity (FR-OCC-01): validate input,
call the service, map results and errors."""

import base64
import binascii
import json
import logging
import re
import uuid
from datetime import date, datetime
from typing import Any

from flask import Blueprint, current_app, g, jsonify, request

from core.audit.log import AuditLog
from core.database import connect
from core.network.model import StopNotFound
from core.network.repository import NetworkRepository
from core.outbox import Outbox
from core.schedules.planner import TripPlanner
from core.schedules.repository import ScheduleRepository
from core.trips.model import Position, ProjectedPosition, TripFilter
from core.trips.repository import TripRepository
from core.trips.service import TripNotFound, TripService, TripStateInvalid
from platform_common.auth import require_auth
from platform_common.runtime import error_response, required_env

DEFAULT_LIMIT = 100
MAX_LIMIT = 500
DEPARTURES_DEFAULT_LIMIT = 10
DEPARTURES_MAX_LIMIT = 50
CURSOR_VERSION = 1
# A cursor into the projected part of the list (TD-005 of add-rolling-trip-generation).
PROJECTED_CURSOR_VERSION = 2
BOOLEANS = {"true": True, "false": False}

UUID_PATTERN = re.compile(r"^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$")
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
INSTANT_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$"
)
LIMIT_PATTERN = re.compile(r"^\d{1,4}$")
# trips.capacity is an INTEGER column: larger values are a malformed request.
CAPACITY_MAX = 2_147_483_647

blueprint = Blueprint("trips", __name__)
logger = logging.getLogger("core.trips")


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


def parse_limit(
    value: str | None, default: int = DEFAULT_LIMIT, maximum: int = MAX_LIMIT
) -> int:
    if value is None:
        return default
    if LIMIT_PATTERN.match(value) and 1 <= int(value) <= maximum:
        return int(value)
    raise RequestInvalid(f"limit must be an integer from 1 to {maximum}.")


def encode_keyset(instant: datetime, item_id: uuid.UUID) -> str:
    """The opaque cursor of every keyset page in core: an instant and an id. Shared by the trip
    list and the staff list of disruptions (TD-012 of add-disruption-management); the keys keep
    the names of the trip list's first version, so cursors already issued stay valid."""
    payload = {"v": CURSOR_VERSION, "u": instant.isoformat(), "t": str(item_id)}
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_keyset(value: str) -> tuple[datetime, uuid.UUID]:
    try:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        payload = json.loads(raw)
        if not isinstance(payload, dict) or payload.get("v") != CURSOR_VERSION:
            raise ValueError("unknown cursor version")
        instant = datetime.fromisoformat(payload["u"])
        if instant.tzinfo is None:
            raise ValueError("cursor instant without time zone")
        return instant, parse_uuid("cursor", payload["t"])
    except (binascii.Error, UnicodeDecodeError, ValueError, KeyError, TypeError) as error:
        raise RequestInvalid("cursor was not issued by core.") from error


def encode_payload(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def encode_cursor(position: Position | ProjectedPosition) -> str:
    if isinstance(position, Position):
        return encode_keyset(position.updated_at, position.trip_id)
    return encode_payload({
        "v": PROJECTED_CURSOR_VERSION,
        "d": position.service_day.isoformat(),
        "m": position.departure_minutes,
        "l": str(position.line_id),
        "s": str(position.schedule_trip_id),
    })


def decode_cursor(value: str) -> Position | ProjectedPosition:
    """Version 1 is a position among stored trips, version 2 one among projected trips."""
    try:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        payload = json.loads(raw)
    except (binascii.Error, UnicodeDecodeError, ValueError) as error:
        raise RequestInvalid("cursor was not issued by core.") from error
    if not isinstance(payload, dict) or payload.get("v") != PROJECTED_CURSOR_VERSION:
        return Position(*decode_keyset(value))
    try:
        minutes = payload["m"]
        if not isinstance(minutes, int) or isinstance(minutes, bool) or minutes < -1:
            raise ValueError("departure minutes")
        return ProjectedPosition(
            parse_date("cursor", payload["d"]), minutes, parse_uuid("cursor", payload["l"]),
            parse_uuid("cursor", payload["s"]),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise RequestInvalid("cursor was not issued by core.") from error


def parse_boolean(name: str, value: str) -> bool:
    if value not in BOOLEANS:
        raise RequestInvalid(f"{name} must be true or false.")
    return BOOLEANS[value]


def optional(name: str, parse: Any) -> Any:
    value = request.args.get(name)
    return None if value is None else parse(name, value)


def service(connection: Any, actor: uuid.UUID | None = None) -> TripService:
    """The capacity override passes the signed-in account as actor of its audit entry (TD-005
    of add-history-and-audit); reads pass none. The planner projects the trips the window has not
    stored yet (TD-004 of add-rolling-trip-generation)."""
    outbox = Outbox(connection)
    return TripService(
        TripRepository(connection),
        current_app.extensions["core.clock"],
        outbox,
        NetworkRepository(connection),
        AuditLog(connection, actor) if actor is not None else None,
        TripPlanner(ScheduleRepository(connection), outbox),
    )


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
        stop_id=optional("stop_id", parse_uuid),
        include_projected=optional("include_projected", parse_boolean) or False,
    )
    if filters.service_day_from and filters.service_day_to:
        if filters.service_day_from > filters.service_day_to:
            raise RequestInvalid("service_day_from must not be after service_day_to.")
    if filters.include_projected and filters.service_day_to is None:
        raise RequestInvalid("include_projected requires service_day_to.")
    if filters.include_projected and filters.updated_since is not None:
        raise RequestInvalid("include_projected cannot be combined with updated_since.")
    cursor = request.args.get("cursor")
    after = decode_cursor(cursor) if cursor is not None else None
    if isinstance(after, ProjectedPosition) and not filters.include_projected:
        raise RequestInvalid("cursor was not issued by core.")
    limit = parse_limit(request.args.get("limit"))

    with connect(database_url()) as connection:
        items, next_position = service(connection).list_trips(filters, after, limit)
    next_cursor = encode_cursor(next_position) if next_position else None
    return jsonify({"items": items, "next_cursor": next_cursor})


@blueprint.get("/api/v1/stops/<stop_id>/departures")
def list_stop_departures(stop_id: str) -> Any:
    stop_uuid = parse_uuid("stop_id", stop_id)
    start = optional("from", parse_instant)
    limit = parse_limit(
        request.args.get("limit"), DEPARTURES_DEFAULT_LIMIT, DEPARTURES_MAX_LIMIT
    )
    with connect(database_url()) as connection:
        items = service(connection).departures(stop_uuid, start, limit)
    return jsonify({"stop_id": str(stop_uuid), "items": items})


def capacity_body() -> int:
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or set(payload) != {"capacity"}:
        raise RequestInvalid("The body must be a JSON object with exactly capacity.")
    capacity = payload["capacity"]
    # bool is an int in Python, but true is not a number of seats.
    valid = isinstance(capacity, int) and not isinstance(capacity, bool)
    if not valid or not 1 <= capacity <= CAPACITY_MAX:
        raise RequestInvalid(f"capacity must be an integer from 1 to {CAPACITY_MAX}.")
    return capacity


@blueprint.put("/api/v1/admin/trips/<trip_id>/capacity")
@require_auth(role="staff")
def override_trip_capacity(trip_id: str) -> Any:
    trip_uuid = parse_uuid("trip_id", trip_id)
    capacity = capacity_body()
    with connect(database_url()) as connection:
        staff = service(connection, g.principal.account_id)
        trip = staff.override_capacity(trip_uuid, capacity, g.correlation_id)
    logger.info(
        f"Trip capacity override handled trip_id={trip['trip_id']}",
        extra={"component": "core", "correlation_id": g.correlation_id},
    )
    return jsonify(trip)


@blueprint.errorhandler(TripStateInvalid)
def trip_state_invalid(error: TripStateInvalid) -> Any:
    return error_response(
        "TRIP_STATE_INVALID", "Only a scheduled trip that has not started can be changed.", 422
    )


@blueprint.errorhandler(RequestInvalid)
def request_invalid(error: RequestInvalid) -> Any:
    return error_response("VALIDATION_ERROR", str(error), 400)


@blueprint.errorhandler(TripNotFound)
def trip_not_found(error: TripNotFound) -> Any:
    return error_response("TRIP_NOT_FOUND", "No trip with this id exists.", 404)


@blueprint.errorhandler(StopNotFound)
def stop_not_found(error: StopNotFound) -> Any:
    return error_response("STOP_NOT_FOUND", "No stop with this id exists.", 404)
