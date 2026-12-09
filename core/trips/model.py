"""Value types shared by the trip service and repository."""

import uuid
from dataclasses import dataclass
from datetime import date, datetime


@dataclass(frozen=True)
class TripFilter:
    line_id: uuid.UUID | None = None
    service_day_from: date | None = None
    service_day_to: date | None = None
    updated_since: datetime | None = None
    # Trips with a stop time at the stop, served or not (TD-009 of add-history-and-audit).
    stop_id: uuid.UUID | None = None


@dataclass(frozen=True)
class Position:
    """Keyset position in the trip order (updated_at, trip_id)."""

    updated_at: datetime
    trip_id: uuid.UUID
