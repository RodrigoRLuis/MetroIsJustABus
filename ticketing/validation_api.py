from flask import Blueprint, current_app, g, request
from psycopg.errors import LockNotAvailable, QueryCanceled

from platform_common.auth import require_auth
from platform_common.runtime import error_response, utc_instant
from ticketing.backfill import DependencyUnavailable, TripNotFound
from ticketing.catalogue import InvalidInput
from ticketing.http_api import register_error_handlers, unavailable
from ticketing.occupancy_repository import OccupancyRepository
from ticketing.read_query import decode_cursor, identifier, parse_limit, query_digest, timestamp
from ticketing.read_query import encode_cursor as encode_history_cursor
from ticketing.validation_repository import ValidationRepository
from ticketing.validation_service import (
    BoardingRequest,
    StopOutsideTrip,
    TicketNotFound,
    ValidationService,
    validation_history,
)

validations = Blueprint("validations", __name__, url_prefix="/api/v1")
staff_validation_history = Blueprint("staff_validation_history", __name__, url_prefix="/api/v1")
for blueprint in (validations, staff_validation_history):
    register_error_handlers(blueprint)
    blueprint.register_error_handler(LockNotAvailable, unavailable)
    blueprint.register_error_handler(QueryCanceled, unavailable)

REQUEST_FIELDS = {"ticket_id", "trip_id", "stop_id", "validated_at"}
HISTORY_UUID_FIELDS = ("ticket_id", "ticket_type_id", "line_id", "trip_id", "stop_id")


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
@require_auth("passenger")
def validate_ticket():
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
    decision = service.validate(g.principal.account_id, key, intent, g.correlation_id)
    return represent_decision(decision)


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


def decode_history_cursor(value, digest):
    return decode_cursor(value, digest, "Invalid cursor for this validation history query.")


@staff_validation_history.get("/admin/validations")
@require_auth("staff")
def read_validation_history():
    filters = parse_history_filters(request.args)
    limit = parse_limit(request.args.get("limit"))
    digest = query_digest(filters, limit)
    after = decode_history_cursor(request.args.get("cursor"), digest)
    repository = ValidationRepository(current_app.config["TICKETING_DATABASE_URL"])
    rows, accepted, rejected, next_position = validation_history(
        repository, limit=limit, after=after, **filters,
    )
    next_cursor = encode_history_cursor(next_position, digest) if next_position else None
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
