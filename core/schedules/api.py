"""HTTP handlers for /api/v1/admin/schedules: check the staff token, validate input, call the
service, map results and errors. Also the public timetable read /api/v1/lines/{line_id}/timetable
(FR-INF-04, FR-INF-05, FR-INF-07), which never reads a token (FR-INF-09). Bodies follow
contracts/openapi/core-v1.yaml."""

import logging
import re
import uuid
from datetime import date
from typing import Any

from flask import Blueprint, current_app, g, jsonify, request

from core.accounts.api import RequestInvalid, body
from core.audit.log import AuditLog
from core.database import connect
from core.disruptions.repository import DisruptionRepository
from core.disruptions.service import DisruptionService
from core.network.api import parse_uuid
from core.network.model import LineNotActive, LineNotFound
from core.outbox import Outbox
from core.schedules.model import (
    InvalidSchedule,
    ScheduleConflict,
    ScheduleNotFound,
    ScheduleStateInvalid,
)
from core.schedules.planner import TripPlanner
from core.schedules.repository import ScheduleRepository
from core.schedules.service import ScheduleService
from core.trips.api import DATE_PATTERN
from platform_common.auth import require_auth
from platform_common.runtime import error_response, required_env

STAFF = "staff"
SCHEDULES = "/api/v1/admin/schedules"
NAME_MAX = 200
# INTEGER columns: larger values are a malformed request, not a database error.
INTEGER_MAX = 2_147_483_647
DEPARTURE_PATTERN = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
TRIP_KEYS = {"departure", "capacity"}

blueprint = Blueprint("schedules", __name__)
logger = logging.getLogger("core.schedules")


def database_url() -> str:
    return current_app.config.get("CORE_DATABASE_URL") or required_env("CORE_DATABASE_URL")


def service(connection: Any, actor: uuid.UUID | None = None) -> ScheduleService:
    """Staff writes pass the signed-in account as actor of their audit entry (TD-005 of
    add-history-and-audit); reads pass none."""
    repository, outbox = ScheduleRepository(connection), Outbox(connection)
    clock = current_app.extensions["core.clock"]
    notices = DisruptionService(DisruptionRepository(connection), clock)
    audit = AuditLog(connection, actor) if actor is not None else None
    return ScheduleService(
        repository, TripPlanner(repository, outbox), clock, outbox, notices, audit
    )


def log(message: str) -> None:
    logger.info(message, extra={"component": "core", "correlation_id": g.correlation_id})


def integer(name: str, value: Any, minimum: int) -> int:
    # bool is an int in Python, but true is not a number of seats.
    if not isinstance(value, int) or isinstance(value, bool):
        raise RequestInvalid(f"{name} must be an integer.")
    if not minimum <= value <= INTEGER_MAX:
        raise RequestInvalid(f"{name} must be an integer from {minimum} to {INTEGER_MAX}.")
    return value


def name_field(name: str, value: Any) -> str:
    text = value.strip() if isinstance(value, str) else ""
    if not 1 <= len(text) <= NAME_MAX:
        raise RequestInvalid(f"{name} must be a non-blank string of at most {NAME_MAX} characters.")
    return text


def days_field(name: str, value: Any) -> list[int]:
    valid = (
        isinstance(value, list)
        and 1 <= len(value) <= 7
        and all(isinstance(day, int) and not isinstance(day, bool) and 1 <= day <= 7
                for day in value)
        and len(set(value)) == len(value)
    )
    if not valid:
        raise RequestInvalid(f"{name} must list distinct ISO days of the week from 1 to 7.")
    return value


def date_field(name: str, value: Any) -> date:
    try:
        if isinstance(value, str) and DATE_PATTERN.match(value):
            return date.fromisoformat(value)
    except ValueError:
        pass
    raise RequestInvalid(f"{name} must be a date (YYYY-MM-DD).")


def departure(value: Any) -> int:
    if not isinstance(value, str) or not DEPARTURE_PATTERN.match(value):
        raise RequestInvalid("departure must be a local time from 00:00 to 23:59 (HH:MM).")
    hours, minutes = value.split(":")
    return int(hours) * 60 + int(minutes)


def trips_field(name: str, value: Any) -> list[tuple[int, int]]:
    if not isinstance(value, list) or not value:
        raise RequestInvalid(f"{name} must be a list of at least one template trip.")
    if not all(isinstance(item, dict) and set(item) == TRIP_KEYS for item in value):
        raise RequestInvalid(f"Each of {name} must have exactly departure and capacity.")
    return [
        (departure(item["departure"]), integer("capacity", item["capacity"], 1)) for item in value
    ]


SCHEDULE_FIELDS = {
    "line_id": parse_uuid,
    "name": name_field,
    "days_of_week": days_field,
    "valid_from": date_field,
    "valid_to": date_field,
    "priority": lambda name, value: integer(name, value, 0),
    "trips": trips_field,
}


@blueprint.get(SCHEDULES)
@require_auth(role=STAFF)
def list_schedules() -> Any:
    line_id = request.args.get("line_id")
    line_uuid = parse_uuid("line_id", line_id) if line_id is not None else None
    with connect(database_url()) as connection:
        schedules = service(connection).list_schedules(line_uuid)
    return jsonify({"items": [schedule.summary() for schedule in schedules]})


@blueprint.post(SCHEDULES)
@require_auth(role=STAFF)
def create_schedule() -> Any:
    fields = body(SCHEDULE_FIELDS, required=set(SCHEDULE_FIELDS))
    with connect(database_url()) as connection:
        staff = service(connection, g.principal.account_id)
        schedule = staff.create(**fields, correlation_id=g.correlation_id)
    log(f"Schedule created schedule_id={schedule['schedule_id']}")
    return jsonify(schedule), 201


@blueprint.get(f"{SCHEDULES}/<schedule_id>")
@require_auth(role=STAFF)
def get_schedule(schedule_id: str) -> Any:
    schedule_uuid = parse_uuid("schedule_id", schedule_id)
    with connect(database_url()) as connection:
        schedule = service(connection).get(schedule_uuid)
    return jsonify(schedule)


@blueprint.post(f"{SCHEDULES}/<schedule_id>/publication")
@require_auth(role=STAFF)
def publish_schedule(schedule_id: str) -> Any:
    schedule_uuid = parse_uuid("schedule_id", schedule_id)
    with connect(database_url()) as connection:
        staff = service(connection, g.principal.account_id)
        schedule = staff.publish(schedule_uuid, g.correlation_id)
    log(f"Schedule publication handled schedule_id={schedule.schedule_id}")
    return jsonify(schedule.summary())


@blueprint.post(f"{SCHEDULES}/<schedule_id>/withdrawal")
@require_auth(role=STAFF)
def withdraw_schedule(schedule_id: str) -> Any:
    schedule_uuid = parse_uuid("schedule_id", schedule_id)
    with connect(database_url()) as connection:
        staff = service(connection, g.principal.account_id)
        schedule = staff.withdraw(schedule_uuid, g.correlation_id)
    log(f"Schedule withdrawal handled schedule_id={schedule.schedule_id}")
    return jsonify(schedule.summary())


@blueprint.get("/api/v1/lines/<line_id>/timetable")
def get_line_timetable(line_id: str) -> Any:
    line_uuid = parse_uuid("line_id", line_id)
    day = date_field("date", request.args.get("date"))
    with connect(database_url()) as connection:
        timetable = service(connection).timetable(line_uuid, day)
    return jsonify(timetable)


ERRORS: dict[type[Exception], tuple[str, str, int]] = {
    ScheduleNotFound: ("SCHEDULE_NOT_FOUND", "No schedule with this id exists.", 404),
    LineNotFound: ("LINE_NOT_FOUND", "No line with this id exists.", 404),
    ScheduleConflict: (
        "SCHEDULE_CONFLICT",
        "A published schedule with the same priority shares a day.",
        409,
    ),
    LineNotActive: ("LINE_NOT_ACTIVE", "The line is deactivated.", 422),
}


@blueprint.errorhandler(RequestInvalid)
def request_invalid(error: RequestInvalid) -> Any:
    return error_response("VALIDATION_ERROR", str(error), 400)


@blueprint.errorhandler(InvalidSchedule)
def invalid_schedule(error: InvalidSchedule) -> Any:
    return error_response("INVALID_SCHEDULE", str(error), 422)


@blueprint.errorhandler(ScheduleStateInvalid)
def schedule_state_invalid(error: ScheduleStateInvalid) -> Any:
    return error_response("SCHEDULE_STATE_INVALID", str(error), 422)


def mapped(error: Exception) -> Any:
    return error_response(*ERRORS[type(error)])


for error_type in ERRORS:
    blueprint.register_error_handler(error_type, mapped)
