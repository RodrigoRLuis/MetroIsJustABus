"""Value types shared by the disruption service and repository."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from platform_common.runtime import utc_instant

PLANNED = "planned"
ACTIVE = "active"
RESOLVED = "resolved"
WITHDRAWN = "withdrawn"


def optional_instant(value: datetime | None) -> str | None:
    return utc_instant(value) if value is not None else None


@dataclass(frozen=True)
class Disruption:
    """A disruption with the scope the operator declared (TD-008 of add-core-schema-and-contracts).
    Its status is not stored: the service derives it (TD-005)."""

    disruption_id: uuid.UUID
    type: str
    description: str
    starts_at: datetime
    ends_at: datetime | None
    resolved_at: datetime | None
    withdrawn_at: datetime | None
    delay_minutes: int | None
    delay_from_sequence: int | None
    # Sorted, for stable output.
    line_ids: tuple[uuid.UUID, ...]
    stop_ids: tuple[uuid.UUID, ...]
    trip_ids: tuple[uuid.UUID, ...]
    updated_at: datetime

    def snapshot(self, status: str) -> dict[str, Any]:
        """contracts/schemas/disruption-v1.schema.json: response body and notice."""
        return {
            "disruption_id": str(self.disruption_id),
            "type": self.type,
            "status": status,
            "description": self.description,
            "starts_at": utc_instant(self.starts_at),
            "ends_at": optional_instant(self.ends_at),
            "resolved_at": optional_instant(self.resolved_at),
            "withdrawn_at": optional_instant(self.withdrawn_at),
            "delay_minutes": self.delay_minutes,
            "delay_from_sequence": self.delay_from_sequence,
            "line_ids": [str(value) for value in self.line_ids],
            "stop_ids": [str(value) for value in self.stop_ids],
            "trip_ids": [str(value) for value in self.trip_ids],
            "updated_at": utc_instant(self.updated_at),
        }
