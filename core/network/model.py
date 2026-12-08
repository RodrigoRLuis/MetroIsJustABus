"""Value types and outcomes shared by the network service and repository."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, NamedTuple

from platform_common.runtime import utc_instant

ACTIVE = "active"
DEACTIVATED = "deactivated"


@dataclass(frozen=True)
class Stop:
    stop_id: uuid.UUID
    name: str
    latitude: Decimal
    longitude: Decimal
    status: str
    updated_at: datetime

    def snapshot(self) -> dict[str, Any]:
        """Stop schema of contracts/schemas/stop-v1.schema.json: response body and event data."""
        return {
            "stop_id": str(self.stop_id),
            "name": self.name,
            "latitude": float(self.latitude),
            "longitude": float(self.longitude),
            "status": self.status,
            "updated_at": utc_instant(self.updated_at),
        }


class LineStop(NamedTuple):
    stop_id: uuid.UUID
    # Minutes from the line's first stop (TD-008).
    travel_minutes: int


@dataclass(frozen=True)
class Line:
    line_id: uuid.UUID
    code: str
    name: str
    status: str
    stops: tuple[LineStop, ...]
    updated_at: datetime

    def snapshot(self) -> dict[str, Any]:
        """Line schema of contracts/schemas/line-v1.schema.json: response body and event data."""
        return {
            "line_id": str(self.line_id),
            "code": self.code,
            "name": self.name,
            "status": self.status,
            "stops": [
                {
                    "sequence": sequence,
                    "stop_id": str(stop.stop_id),
                    "travel_minutes": stop.travel_minutes,
                }
                for sequence, stop in enumerate(self.stops, start=1)
            ],
            "updated_at": utc_instant(self.updated_at),
        }


class InvalidNetworkData(ValueError):
    """Blank or too long text, a stop repeated in a row, or invalid travel times (400
    VALIDATION_ERROR)."""


class StopNotFound(LookupError):
    """No stop with this id (404)."""


class StopNotActive(Exception):
    """The stop is deactivated, or a sequence names a missing or deactivated stop (422, TD-001)."""


class StopInUse(Exception):
    """An active line, a trip still to run or an open disruption uses the stop (422, TD-003)."""


class LineNotFound(LookupError):
    """No line with this id (404)."""


class LineNotActive(Exception):
    """The line is deactivated and no longer changed (422, TD-001)."""


class LineInUse(Exception):
    """A scheduled trip of the line is still to run (422, TD-002)."""


class LineCodeTaken(Exception):
    """Another line uses this code in any letter case (409, TD-005)."""


class ConcurrentChange(Exception):
    """A row this write needs stayed locked by another write past the lock timeout; nothing was
    changed (409, TD-012)."""
