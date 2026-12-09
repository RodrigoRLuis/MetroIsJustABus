import base64
import binascii
import json
import re
from datetime import datetime, timezone
from hashlib import sha256
from uuid import UUID

from flask import Blueprint, current_app, g, request
from psycopg.errors import LockNotAvailable, QueryCanceled

from platform_common.runtime import error_response, utc_instant
from ticketing.backfill import DependencyUnavailable, TripNotFound
from ticketing.catalogue import InvalidInput
from ticketing.http_api import register_error_handlers, unavailable, verified_subject
from ticketing.occupancy_repository import OccupancyRepository
from ticketing.validation_repository import ValidationRepository
from ticketing.validation_service import (
    BoardingRequest,
    StopOutsideTrip,
    TicketNotFound,
    ValidationService,
    validation_history,
)

validations = Blueprint("validations", __name__, url_prefix="/api/v1")
# Register in the application after ADR-012 is accepted.
staff_validation_history = Blueprint("staff_validation_history", __name__, url_prefix="/api/v1")
for blueprint in (validations, staff_validation_history):
    register_error_handlers(blueprint)
    blueprint.register_error_handler(LockNotAvailable, unavailable)
    blueprint.register_error_handler(QueryCanceled, unavailable)

REQUEST_FIELDS = {"ticket_id", "trip_id", "stop_id", "validated_at"}
HISTORY_UUID_FIELDS = ("ticket_id", "ticket_type_id", "line_id", "trip_id", "stop_id")
HISTORY_DEFAULT_LIMIT = 50
HISTORY_MAX_LIMIT = 100
TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]+)?(?:[Zz]|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


def identifier(value):
    if not isinstance(value, str):
        raise ValueError
    result = UUID(value)
    if str(result) != value.lower():
        raise ValueError
    return result


def timestamp(value):
    if not isinstance(value, str) or not TIMESTAMP.fullmatch(value):
        raise ValueError
    return datetime.fromisoformat(value.upper().replace("Z", "+00:00")).astimezone(timezone.utc)


def parse_intent(body):
    if not isinstance(body, dict) or set(body) != REQUEST_FIELDS:
        raise InvalidInput("Specify the ticket, trip, stop and validation timestamp.")
    try:
        return BoardingRequest(
            identifier(body["ticket_id"]),
            identifier(body["trip_id"]),
            identifier(body["stop_id"]),
            timestamp(body["validated_at"]),
        )
    except (ValueError, OverflowError) as error:
        raise InvalidInput("Invalid identifier or validation timestamp.") from error


@validations.post("/validations")
def validate_ticket():
    account = verified_subject("passenger")
    key = request.headers.get("Idempotency-Key", "")
    if not key.strip() or any(character in key for character in "\x00\r\n"):
        raise InvalidInput("A validation request key is required.")
    intent = parse_intent(request.get_json(silent=True))
    config = current_app.config
    url = config["TICKETING_DATABASE_URL"]
    service = ValidationService(
        ValidationRepository(url), OccupancyRepository(url),
        config["VALIDATION_BACKFILL"], config["VALIDATION_CLOCK"],
    )
    return represent_decision(service.validate(account, key, intent, g.correlation_id))


def represent_decision(row):
    result = {name: str(row[name]) for name in ("validation_id", "ticket_id", "trip_id", "stop_id")}
    result.update(validated_at=utc_instant(row["validated_at"]), decision=row["decision"])
    if row["reason_code"] is not None:
        result["reason_code"] = row["reason_code"]
    return result


def parse_history_filters(args):
    if set(args) - {*HISTORY_UUID_FIELDS, "from", "until", "limit", "cursor"}:
        raise InvalidInput("Unknown validation history filter.")
    if any(len(values) != 1 for _, values in args.lists()):
        raise InvalidInput("Each validation history filter may be supplied once.")
    try:
        filters = {
            name: identifier(args[name]) if name in args else None
            for name in HISTORY_UUID_FIELDS
        }
        start = timestamp(args["from"]) if "from" in args else None
        end = timestamp(args["until"]) if "until" in args else None
    except (ValueError, OverflowError) as error:
        raise InvalidInput("Invalid validation history filter.") from error
    if start is not None and end is not None and start >= end:
        raise InvalidInput("The history start must precede its end.")
    return {**filters, "start": start, "end": end}


def parse_history_limit(value):
    if value is None:
        return HISTORY_DEFAULT_LIMIT
    if re.fullmatch(r"[0-9]{1,3}", value) and 1 <= int(value) <= HISTORY_MAX_LIMIT:
        return int(value)
    raise InvalidInput(f"Limit must be an integer from 1 to {HISTORY_MAX_LIMIT}.")


def history_query_digest(filters, limit):
    payload = json.dumps({**filters, "limit": limit}, sort_keys=True, default=str)
    return sha256(payload.encode()).hexdigest()


def encode_history_cursor(position, query_digest):
    instant, validation_id = position
    payload = json.dumps([1, query_digest, utc_instant(instant), str(validation_id)])
    return base64.urlsafe_b64encode(payload.encode()).decode("ascii").rstrip("=")


def decode_history_cursor(value, query_digest):
    if value is None:
        return None
    try:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", value):
            raise ValueError
        raw = base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)
        payload = json.loads(raw)
        if not isinstance(payload, list) or len(payload) != 4 or payload[:2] != [1, query_digest]:
            raise ValueError
        position = timestamp(payload[2]), identifier(payload[3])
        if encode_history_cursor(position, query_digest) != value:
            raise ValueError
        return position
    except (binascii.Error, ValueError, OverflowError) as error:
        raise InvalidInput("Invalid cursor for this validation history query.") from error


@staff_validation_history.get("/admin/validations")
def read_validation_history():
    verified_subject("staff")
    filters = parse_history_filters(request.args)
    limit = parse_history_limit(request.args.get("limit"))
    query_digest = history_query_digest(filters, limit)
    after = decode_history_cursor(request.args.get("cursor"), query_digest)
    repository = ValidationRepository(current_app.config["TICKETING_DATABASE_URL"])
    rows, accepted, rejected, next_position = validation_history(
        repository, limit=limit, after=after, **filters,
    )
    next_cursor = encode_history_cursor(next_position, query_digest) if next_position else None
    return {
        "validations": [represent_decision(row) for row in rows],
        "accepted_count": accepted,
        "rejected_count": rejected,
        "next_cursor": next_cursor,
    }


@validations.errorhandler(TicketNotFound)
@validations.errorhandler(TripNotFound)
def missing_resource(error):
    return error_response("NOT_FOUND", "Ticket or trip unavailable.", 404)


@validations.errorhandler(StopOutsideTrip)
def ineligible_stop(error):
    return error_response("STOP_OUTSIDE_TRIP", "The stop is not eligible for boarding.", 422)


@validations.errorhandler(DependencyUnavailable)
def unavailable_trip(error):
    return error_response("DEPENDENCY_UNAVAILABLE", "Trip boarding information unavailable.", 503)
