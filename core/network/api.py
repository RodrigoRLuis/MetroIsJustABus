"""HTTP handlers for /api/v1/admin/stops and /api/v1/admin/lines: check the staff token, validate
input, call the service, map results and errors. Also the public reads /api/v1/lines and
/api/v1/stops (FR-INF-01..03), which never read a token: an Authorization header is ignored
(FR-INF-09). Bodies follow contracts/openapi/core-v1.yaml."""

import logging
import uuid
from collections.abc import Callable
from typing import Any

from flask import Blueprint, current_app, g, jsonify, request

from core.accounts.api import RequestInvalid, body
from core.audit.log import AuditLog
from core.database import connect
from core.network.model import (
    ACTIVE,
    DEACTIVATED,
    ConcurrentChange,
    InvalidNetworkData,
    LineCodeTaken,
    LineInUse,
    LineNotActive,
    LineNotFound,
    StopInUse,
    StopNotActive,
    StopNotFound,
)
from core.network.repository import NetworkRepository
from core.network.service import NetworkService
from core.outbox import Outbox
from core.schedules.planner import TripPlanner
from core.schedules.repository import ScheduleRepository
from core.trips.api import UUID_PATTERN
from platform_common.auth import require_auth
from platform_common.runtime import error_response, required_env

STAFF = "staff"
STOPS = "/api/v1/admin/stops"
LINES = "/api/v1/admin/lines"
PUBLIC_STOPS = "/api/v1/stops"
PUBLIC_LINES = "/api/v1/lines"
SEARCH_MAX = 200

blueprint = Blueprint("network", __name__)
logger = logging.getLogger("core.network")


def database_url() -> str:
    return current_app.config.get("CORE_DATABASE_URL") or required_env("CORE_DATABASE_URL")


def service(connection: Any, actor: uuid.UUID | None = None) -> NetworkService:
    """Staff writes pass the signed-in account as actor of their audit entry (TD-005 of
    add-history-and-audit); reads pass none."""
    outbox = Outbox(connection)
    planner = TripPlanner(ScheduleRepository(connection), outbox)
    audit = AuditLog(connection, actor) if actor is not None else None
    return NetworkService(
        NetworkRepository(connection), current_app.extensions["core.clock"], outbox, planner, audit
    )


def log(message: str) -> None:
    logger.info(message, extra={"component": "core", "correlation_id": g.correlation_id})


def parse_uuid(name: str, value: Any) -> uuid.UUID:
    if not isinstance(value, str) or not UUID_PATTERN.match(value):
        raise RequestInvalid(f"{name} must be a UUID.")
    return uuid.UUID(value)


def string(name: str, value: Any) -> str:
    # Blank and length are checked by the service after trimming.
    if not isinstance(value, str):
        raise RequestInvalid(f"{name} must be a string.")
    return value


def number(minimum: float, maximum: float) -> Callable[[str, Any], float]:
    def check(name: str, value: Any) -> float:
        # bool is an int in Python, but true is not a coordinate.
        valid = isinstance(value, (int, float)) and not isinstance(value, bool)
        if not valid or not minimum <= value <= maximum:
            raise RequestInvalid(f"{name} must be a number from {minimum} to {maximum}.")
        return value

    return check


LINE_STOP_KEYS = {"stop_id", "travel_minutes"}


def line_stops(name: str, value: Any) -> list[tuple[uuid.UUID, Any]]:
    # The travel time rules (integer, 0 first, never decreasing) are checked by the service.
    if not isinstance(value, list) or len(value) < 2:
        raise RequestInvalid(f"{name} must be a list of at least two stops.")
    if not all(isinstance(item, dict) and set(item) == LINE_STOP_KEYS for item in value):
        raise RequestInvalid(f"Each of {name} must have exactly stop_id and travel_minutes.")
    return [(parse_uuid("stop_id", item["stop_id"]), item["travel_minutes"]) for item in value]


def status_filter() -> str | None:
    status = request.args.get("status")
    if status not in (None, ACTIVE, DEACTIVATED):
        raise RequestInvalid(f"status must be {ACTIVE} or {DEACTIVATED}.")
    return status


STOP_FIELDS = {"name": string, "latitude": number(-90, 90), "longitude": number(-180, 180)}
LINE_FIELDS = {"code": string, "name": string, "stops": line_stops}
# A line's code is fixed at creation, so an update naming it is an unknown field (TD-011).
LINE_UPDATE_FIELDS = {"name": string, "stops": line_stops}


@blueprint.get(STOPS)
@require_auth(role=STAFF)
def list_admin_stops() -> Any:
    status = status_filter()
    with connect(database_url()) as connection:
        stops = service(connection).list_stops(status)
    return jsonify({"items": [stop.snapshot() for stop in stops]})


@blueprint.post(STOPS)
@require_auth(role=STAFF)
def create_stop() -> Any:
    fields = body(STOP_FIELDS, required=set(STOP_FIELDS))
    with connect(database_url()) as connection:
        staff = service(connection, g.principal.account_id)
        stop = staff.create_stop(**fields, correlation_id=g.correlation_id)
    log(f"Stop created stop_id={stop.stop_id}")
    return jsonify(stop.snapshot()), 201


@blueprint.patch(f"{STOPS}/<stop_id>")
@require_auth(role=STAFF)
def update_stop(stop_id: str) -> Any:
    stop_uuid = parse_uuid("stop_id", stop_id)
    fields = body(STOP_FIELDS, required=set())
    with connect(database_url()) as connection:
        staff = service(connection, g.principal.account_id)
        stop = staff.update_stop(stop_uuid, fields, g.correlation_id)
    log(f"Stop update handled stop_id={stop.stop_id}")
    return jsonify(stop.snapshot())


@blueprint.post(f"{STOPS}/<stop_id>/deactivation")
@require_auth(role=STAFF)
def deactivate_stop(stop_id: str) -> Any:
    stop_uuid = parse_uuid("stop_id", stop_id)
    with connect(database_url()) as connection:
        staff = service(connection, g.principal.account_id)
        stop = staff.deactivate_stop(stop_uuid, g.correlation_id)
    log(f"Stop deactivation handled stop_id={stop.stop_id}")
    return jsonify(stop.snapshot())


@blueprint.get(LINES)
@require_auth(role=STAFF)
def list_admin_lines() -> Any:
    status = status_filter()
    with connect(database_url()) as connection:
        lines = service(connection).list_lines(status)
    return jsonify({"items": [line.snapshot() for line in lines]})


@blueprint.post(LINES)
@require_auth(role=STAFF)
def create_line() -> Any:
    fields = body(LINE_FIELDS, required=set(LINE_FIELDS))
    with connect(database_url()) as connection:
        staff = service(connection, g.principal.account_id)
        line = staff.create_line(**fields, correlation_id=g.correlation_id)
    log(f"Line created line_id={line.line_id}")
    return jsonify(line.snapshot()), 201


@blueprint.patch(f"{LINES}/<line_id>")
@require_auth(role=STAFF)
def update_line(line_id: str) -> Any:
    line_uuid = parse_uuid("line_id", line_id)
    fields = body(LINE_UPDATE_FIELDS, required=set())
    with connect(database_url()) as connection:
        staff = service(connection, g.principal.account_id)
        line = staff.update_line(line_uuid, fields, g.correlation_id)
    log(f"Line update handled line_id={line.line_id}")
    return jsonify(line.snapshot())


@blueprint.post(f"{LINES}/<line_id>/deactivation")
@require_auth(role=STAFF)
def deactivate_line(line_id: str) -> Any:
    line_uuid = parse_uuid("line_id", line_id)
    with connect(database_url()) as connection:
        staff = service(connection, g.principal.account_id)
        line = staff.deactivate_line(line_uuid, g.correlation_id)
    log(f"Line deactivation handled line_id={line.line_id}")
    return jsonify(line.snapshot())


# Public reads (TD-001, TD-002 of add-passenger-consultation) -------------------------------------


def search_text() -> str | None:
    # Taken as sent, not trimmed: the repository matches it literally.
    name = request.args.get("name")
    if name is not None and not 1 <= len(name) <= SEARCH_MAX:
        raise RequestInvalid(f"name must be 1 to {SEARCH_MAX} characters.")
    return name


@blueprint.get(PUBLIC_LINES)
def list_lines() -> Any:
    with connect(database_url()) as connection:
        lines = service(connection).public_lines()
    return jsonify({"items": [line.snapshot() for line in lines]})


@blueprint.get(f"{PUBLIC_LINES}/<line_id>")
def get_line(line_id: str) -> Any:
    line_uuid = parse_uuid("line_id", line_id)
    with connect(database_url()) as connection:
        line = service(connection).public_line(line_uuid)
    return jsonify(line.snapshot())


@blueprint.get(PUBLIC_STOPS)
def list_stops() -> Any:
    name = search_text()
    with connect(database_url()) as connection:
        stops = service(connection).public_stops(name)
    return jsonify({"items": [stop.snapshot() for stop in stops]})


@blueprint.get(f"{PUBLIC_STOPS}/<stop_id>")
def get_stop(stop_id: str) -> Any:
    stop_uuid = parse_uuid("stop_id", stop_id)
    with connect(database_url()) as connection:
        stop, line_ids = service(connection).public_stop(stop_uuid)
    return jsonify({**stop.snapshot(), "line_ids": [str(line_id) for line_id in line_ids]})


ERRORS: dict[type[Exception], tuple[str, str, int]] = {
    StopNotFound: ("STOP_NOT_FOUND", "No stop with this id exists.", 404),
    LineNotFound: ("LINE_NOT_FOUND", "No line with this id exists.", 404),
    LineCodeTaken: ("LINE_CODE_TAKEN", "Another line uses this code.", 409),
    StopInUse: (
        "STOP_IN_USE",
        "An active line, a trip still to run or an open disruption uses this stop.",
        422,
    ),
    LineInUse: (
        "LINE_IN_USE",
        "Trips of this line are still to run; withdraw its schedules first.",
        422,
    ),
    LineNotActive: ("LINE_NOT_ACTIVE", "A deactivated line cannot be changed.", 422),
    ConcurrentChange: (
        "CONCURRENT_CHANGE",
        "Another change of the same data is in progress; try again.",
        409,
    ),
}


@blueprint.errorhandler(RequestInvalid)
@blueprint.errorhandler(InvalidNetworkData)
def request_invalid(error: Exception) -> Any:
    return error_response("VALIDATION_ERROR", str(error), 400)


@blueprint.errorhandler(StopNotActive)
def stop_not_active(error: StopNotActive) -> Any:
    # One code, two situations: the stop being edited, or a stop named in a line's sequence.
    message = (
        "A deactivated stop cannot be changed."
        if request.path.startswith(STOPS)
        else "Every stop of a line must exist and be active."
    )
    return error_response("STOP_NOT_ACTIVE", message, 422)


def mapped(error: Exception) -> Any:
    return error_response(*ERRORS[type(error)])


for error_type in ERRORS:
    blueprint.register_error_handler(error_type, mapped)
