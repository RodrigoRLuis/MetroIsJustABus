"""HTTP handlers for GET /api/v1/disruptions, which is public (FR-INF-08, FR-INF-09), and for the
staff list, read and writes under /api/v1/admin/disruptions (FR-DIS-01 to FR-DIS-07, FR-HIS-02,
NFR-SEC-01): validate input, call the service, map results and errors. Bodies follow
contracts/openapi/core-v1.yaml."""

import hashlib
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from flask import Blueprint, current_app, g, jsonify, request

from core.accounts.api import RequestInvalid as BodyInvalid
from core.accounts.api import body
from core.audit.log import AuditLog
from core.database import connect
from core.disruptions.model import (
    ACTIVE,
    CANCELLATION,
    DELAY,
    DIVERSION,
    PLANNED,
    RESOLVED,
    WITHDRAWN,
    DisruptionClosed,
    DisruptionInput,
    DisruptionNotFound,
    IdempotencyConflict,
    InvalidScope,
    Position,
    StaffFilter,
    WindowInvalid,
)
from core.disruptions.repository import DisruptionRepository
from core.disruptions.service import DisruptionService, DisruptionWriter
from core.network.model import ConcurrentChange
from core.network.repository import lock_wait_is_conflict
from core.outbox import Outbox
from core.schedules.api import integer
from core.schedules.planner import TripPlanner
from core.schedules.repository import ScheduleRepository
from core.trips.api import (
    RequestInvalid,
    database_url,
    decode_keyset,
    encode_keyset,
    optional,
    parse_instant,
    parse_limit,
    parse_uuid,
)
from platform_common.auth import require_auth
from platform_common.runtime import error_response

STAFF = "staff"
DISRUPTIONS = "/api/v1/admin/disruptions"
DESCRIPTION_MAX = 2000
KEY_MAX = 200
TYPES = (DELAY, CANCELLATION, DIVERSION)
STATUSES = (PLANNED, ACTIVE, RESOLVED, WITHDRAWN)
STOP_KEYS = {"stop_id", "alternative_stop_id"}

blueprint = Blueprint("disruptions", __name__)
logger = logging.getLogger("core.disruptions")


def service(connection: Any) -> DisruptionService:
    return DisruptionService(DisruptionRepository(connection), current_app.extensions["core.clock"])


def writer(connection: Any, actor: uuid.UUID | None = None) -> DisruptionWriter:
    """Staff writes pass the signed-in account as actor of their audit entry (TD-005 of
    add-history-and-audit); the preview passes none, so it cannot record."""
    trips, outbox = ScheduleRepository(connection), Outbox(connection)
    return DisruptionWriter(
        DisruptionRepository(connection), trips, current_app.extensions["core.clock"],
        TripPlanner(trips, outbox), outbox,
        AuditLog(connection, actor) if actor is not None else None,
    )


def log(message: str) -> None:
    logger.info(message, extra={"component": "core", "correlation_id": g.correlation_id})


@blueprint.get("/api/v1/disruptions")
def list_disruptions() -> Any:
    line_id = optional("line_id", parse_uuid)
    stop_id = optional("stop_id", parse_uuid)
    with connect(database_url()) as connection:
        items = service(connection).list_open(line_id, stop_id)
    return jsonify({"items": items})


# Staff reads (TD-012 to TD-015) ------------------------------------------------------------------


def status_param(name: str, value: str) -> str:
    if value not in STATUSES:
        raise RequestInvalid(f"{name} must be one of {', '.join(STATUSES)}.")
    return value


def staff_filter() -> StaffFilter:
    filters = StaffFilter(
        status=optional("status", status_param),
        line_id=optional("line_id", parse_uuid),
        stop_id=optional("stop_id", parse_uuid),
        period_from=optional("from", parse_instant),
        period_until=optional("until", parse_instant),
    )
    start, end = filters.period_from, filters.period_until
    # An empty [t, t) would list what covers the instant t, so it is malformed too (TD-013).
    if start is not None and end is not None and start >= end:
        raise RequestInvalid("from must be before until.")
    return filters


@blueprint.get(DISRUPTIONS)
@require_auth(role=STAFF)
def list_admin_disruptions() -> Any:
    filters = staff_filter()
    cursor = request.args.get("cursor")
    after = Position(*decode_keyset(cursor)) if cursor is not None else None
    limit = parse_limit(request.args.get("limit"))
    with connect(database_url()) as connection:
        items, position = service(connection).list_for_staff(filters, after, limit)
    next_cursor = encode_keyset(position.starts_at, position.disruption_id) if position else None
    return jsonify({"items": items, "next_cursor": next_cursor})


@blueprint.get(f"{DISRUPTIONS}/<disruption_id>")
@require_auth(role=STAFF)
def get_admin_disruption(disruption_id: str) -> Any:
    target = disruption_id_of(disruption_id)
    with connect(database_url()) as connection:
        snapshot = service(connection).get_for_staff(target)
    return jsonify(snapshot)


# Body fields -------------------------------------------------------------------------------------


def type_field(name: str, value: Any) -> str:
    if value not in TYPES:
        raise RequestInvalid(f"{name} must be one of {', '.join(TYPES)}.")
    return value


def description_field(name: str, value: Any) -> str:
    text = value.strip() if isinstance(value, str) else ""
    if not 1 <= len(text) <= DESCRIPTION_MAX:
        raise RequestInvalid(
            f"{name} must be a non-blank string of at most {DESCRIPTION_MAX} characters."
        )
    return text


def instant_field(name: str, value: Any) -> datetime:
    if not isinstance(value, str):
        raise RequestInvalid(f"{name} must be a date-time with a time zone, for example ...Z.")
    return parse_instant(name, value)


def optional_instant_field(name: str, value: Any) -> datetime | None:
    return None if value is None else instant_field(name, value)


def uuid_field(name: str, value: Any) -> uuid.UUID:
    if not isinstance(value, str):
        raise RequestInvalid(f"{name} must be a UUID.")
    return parse_uuid(name, value)


def ids_field(name: str, value: Any) -> tuple[uuid.UUID, ...]:
    if not isinstance(value, list):
        raise RequestInvalid(f"{name} must be a list of UUIDs.")
    ids = tuple(uuid_field(name, item) for item in value)
    if len(set(ids)) != len(ids):
        raise RequestInvalid(f"{name} must not repeat an id.")
    return ids


def stops_field(name: str, value: Any) -> tuple[tuple[uuid.UUID, uuid.UUID | None], ...]:
    if not isinstance(value, list):
        raise RequestInvalid(f"{name} must be a list of stops.")
    stops = []
    for item in value:
        if not isinstance(item, dict) or "stop_id" not in item or set(item) - STOP_KEYS:
            raise RequestInvalid(f"Each of {name} has stop_id and optionally alternative_stop_id.")
        alternative = item.get("alternative_stop_id")
        stops.append((
            uuid_field("stop_id", item["stop_id"]),
            None if alternative is None else uuid_field("alternative_stop_id", alternative),
        ))
    return tuple(stops)


REGISTRATION_FIELDS = {
    "type": type_field,
    "description": description_field,
    "starts_at": instant_field,
    "ends_at": optional_instant_field,
    "line_ids": ids_field,
    "trip_ids": ids_field,
    "stops": stops_field,
    "delay_minutes": lambda name, value: integer(name, value, 1),
    "delay_from_sequence": lambda name, value: integer(name, value, 1),
}


def registration() -> DisruptionInput:
    fields = body(REGISTRATION_FIELDS, required={"type", "description", "starts_at"})
    draft = DisruptionInput(**fields)
    if draft.ends_at is not None and draft.ends_at <= draft.starts_at:
        raise RequestInvalid("ends_at must be after starts_at.")
    return draft


def idempotency_key() -> str | None:
    key = request.headers.get("Idempotency-Key")
    if key is not None and not 1 <= len(key) <= KEY_MAX:
        raise RequestInvalid(f"Idempotency-Key must have 1 to {KEY_MAX} characters.")
    return key


def utc(value: datetime | None) -> str | None:
    return None if value is None else value.astimezone(timezone.utc).isoformat()


def request_hash(draft: DisruptionInput) -> str:
    """SHA-256 of the validated body as canonical JSON (TD-009): sorted keys, instants in UTC and
    id lists in order, so two spellings of one request hash the same."""
    canonical = {
        "type": draft.type,
        "description": draft.description,
        "starts_at": utc(draft.starts_at),
        "ends_at": utc(draft.ends_at),
        "line_ids": sorted(str(value) for value in draft.line_ids),
        "trip_ids": sorted(str(value) for value in draft.trip_ids),
        # "" for no alternative: a stop named twice must not compare None with a string.
        "stops": sorted([str(stop), "" if alt is None else str(alt)] for stop, alt in draft.stops),
        "delay_minutes": draft.delay_minutes,
        "delay_from_sequence": draft.delay_from_sequence,
    }
    text = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


# Staff writes ------------------------------------------------------------------------------------


@blueprint.post(DISRUPTIONS)
@require_auth(role=STAFF)
def register_disruption() -> Any:
    draft = registration()
    key = idempotency_key()
    digest = request_hash(draft) if key is not None else None
    # A lock wait that runs out in any repository of this transaction answers 409 (TD-008).
    with connect(database_url()) as connection, lock_wait_is_conflict():
        staff = writer(connection, g.principal.account_id)
        snapshot = staff.register(draft, key, digest, g.correlation_id)
    log(f"Disruption {snapshot['disruption_id']} registered.")
    return jsonify(snapshot), 201


@blueprint.post(f"{DISRUPTIONS}/preview")
@require_auth(role=STAFF)
def preview_disruption() -> Any:
    draft = registration()
    with connect(database_url()) as connection:
        preview = writer(connection).preview(draft)
    return jsonify(preview)


UPDATE_FIELDS = {
    "description": description_field,
    "ends_at": optional_instant_field,
    "delay_minutes": lambda name, value: integer(name, value, 1),
}


def disruption_id_of(value: str) -> uuid.UUID:
    return parse_uuid("disruption_id", value)


@blueprint.patch(f"{DISRUPTIONS}/<disruption_id>")
@require_auth(role=STAFF)
def update_disruption(disruption_id: str) -> Any:
    target = disruption_id_of(disruption_id)
    changes = body(UPDATE_FIELDS, required=set())
    with connect(database_url()) as connection, lock_wait_is_conflict():
        snapshot = writer(connection, g.principal.account_id).update(
            target, changes, g.correlation_id
        )
    log(f"Disruption {target} updated.")
    return jsonify(snapshot)


@blueprint.post(f"{DISRUPTIONS}/<disruption_id>/resolution")
@require_auth(role=STAFF)
def resolve_disruption(disruption_id: str) -> Any:
    target = disruption_id_of(disruption_id)
    with connect(database_url()) as connection, lock_wait_is_conflict():
        snapshot = writer(connection, g.principal.account_id).resolve(target, g.correlation_id)
    log(f"Disruption {target} resolved.")
    return jsonify(snapshot)


@blueprint.post(f"{DISRUPTIONS}/<disruption_id>/withdrawal")
@require_auth(role=STAFF)
def withdraw_disruption(disruption_id: str) -> Any:
    target = disruption_id_of(disruption_id)
    with connect(database_url()) as connection, lock_wait_is_conflict():
        snapshot = writer(connection, g.principal.account_id).withdraw(target, g.correlation_id)
    log(f"Disruption {target} withdrawn.")
    return jsonify(snapshot)


# Errors ------------------------------------------------------------------------------------------

ERRORS: dict[type[Exception], tuple[str, str, int]] = {
    DisruptionNotFound: ("DISRUPTION_NOT_FOUND", "No disruption with this id exists.", 404),
    DisruptionClosed: (
        "DISRUPTION_CLOSED", "The disruption is already resolved or withdrawn.", 422,
    ),
    IdempotencyConflict: (
        "IDEMPOTENCY_CONFLICT", "This Idempotency-Key was used for a different request.", 409,
    ),
    ConcurrentChange: (
        "CONCURRENT_CHANGE", "Another change of the same data is in progress; try again.", 409,
    ),
}


@blueprint.errorhandler(RequestInvalid)
@blueprint.errorhandler(BodyInvalid)
@blueprint.errorhandler(WindowInvalid)
def request_invalid(error: Exception) -> Any:
    return error_response("VALIDATION_ERROR", str(error), 400)


@blueprint.errorhandler(InvalidScope)
def invalid_scope(error: InvalidScope) -> Any:
    return error_response("INVALID_DISRUPTION_SCOPE", str(error), 422)


def mapped(error: Exception) -> Any:
    return error_response(*ERRORS[type(error)])


for error_type in ERRORS:
    blueprint.register_error_handler(error_type, mapped)
