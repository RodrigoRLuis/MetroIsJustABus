"""Value types shared by the trip service and repository."""

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any


@dataclass(frozen=True)
class TripFilter:
    line_id: uuid.UUID | None = None
    service_day_from: date | None = None
    service_day_to: date | None = None
    updated_since: datetime | None = None
    # Trips with a stop time at the stop, served or not (TD-009 of add-history-and-audit).
    stop_id: uuid.UUID | None = None
    # Also the trips the rolling window has not stored yet, as projected trips (TD-005 of
    # add-rolling-trip-generation).
    include_projected: bool = False


@dataclass(frozen=True)
class Position:
    """Keyset position in the trip order (updated_at, trip_id)."""

    updated_at: datetime
    trip_id: uuid.UUID


@dataclass(frozen=True)
class ProjectedPosition:
    """Keyset position in the projected part (TD-005 of add-rolling-trip-generation): service day,
    departure from the first stop in minutes after the day's local midnight, line, template trip.
    A departure of -1 stands before every trip of the day."""

    service_day: date
    departure_minutes: int
    line_id: uuid.UUID
    schedule_trip_id: uuid.UUID


@dataclass(frozen=True)
class ProjectedTrip:
    """A trip the rolling window has not stored yet, as it will generate it; never stored
    (TD-004 of add-rolling-trip-generation)."""

    line_id: uuid.UUID
    schedule_id: uuid.UUID
    schedule_trip_id: uuid.UUID
    service_day: date
    status: str
    capacity: int
    # Stop rows as the disruption effects give them, in sequence order.
    stops: list[dict[str, Any]]

    def position(self) -> ProjectedPosition:
        return ProjectedPosition(
            self.service_day, self.stops[0]["local_minutes"], self.line_id, self.schedule_trip_id
        )
