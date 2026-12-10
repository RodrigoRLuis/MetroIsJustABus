from datetime import datetime
from uuid import UUID

from flask import Blueprint, current_app, g, request

from platform_common.auth import require_auth
from platform_common.runtime import error_response, utc_instant
from ticketing.backfill import DependencyUnavailable, TripNotFound
from ticketing.catalogue import InvalidInput
from ticketing.http_api import register_error_handlers
from ticketing.occupancy_repository import OccupancyRepository
from ticketing.occupancy_service import OccupancyService

occupancy = Blueprint("occupancy", __name__, url_prefix="/api/v1")
register_error_handlers(occupancy)


def service():
    config = current_app.config
    return OccupancyService(
        OccupancyRepository(config["TICKETING_DATABASE_URL"]),
        config["OCCUPANCY_BACKFILL"],
        config["OCCUPANCY_CLOCK"],
    )


def trip_uuid(value):
    try:
        trip_id = UUID(value)
    except ValueError as error:
        raise TripNotFound from error
    if str(trip_id) != value.lower():
        raise TripNotFound
    return trip_id


def history_bound(name):
    values = request.args.getlist(name)
    if not values:
        return None
    try:
        if len(values) != 1 or "T" not in values[0]:
            raise ValueError
        bound = datetime.fromisoformat(values[0].replace("Z", "+00:00"))
        if bound.utcoffset() is None:
            raise ValueError
    except ValueError as error:
        raise InvalidInput(f"Invalid {name} timestamp.") from error
    return bound


def represent(trip_id, row):
    return {
        "trip_id": str(trip_id),
        "observed_at": utc_instant(row["observed_at"]),
        "capacity": row["capacity"],
        "occupancy": row["occupancy"],
        "available_capacity": row["capacity"] - row["occupancy"],
    }


@occupancy.get("/trips/<trip_id>/occupancy")
def current_occupancy(trip_id):
    identifier = trip_uuid(trip_id)
    return represent(identifier, service().current(identifier, g.correlation_id))


@occupancy.get("/admin/trips/<trip_id>/occupancy")
@require_auth("staff")
def occupancy_history(trip_id):
    identifier = trip_uuid(trip_id)
    start, end = history_bound("from"), history_bound("until")
    if start is not None and end is not None and start >= end:
        raise InvalidInput("The history start must precede its end.")
    rows = service().history(identifier, start, end, g.correlation_id)
    return [represent(identifier, row) for row in rows]


@occupancy.errorhandler(TripNotFound)
def missing_trip(error):
    return error_response("NOT_FOUND", "Trip unavailable.", 404)


@occupancy.errorhandler(DependencyUnavailable)
def missing_dependency(error):
    return error_response("DEPENDENCY_UNAVAILABLE", "Trip occupancy unavailable.", 503)
