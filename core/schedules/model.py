"""Value types and outcomes shared by the schedule service, the trip planner and their
repository."""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from platform_common.runtime import utc_instant

DRAFT = "draft"
PUBLISHED = "published"
WITHDRAWN = "withdrawn"

SCHEDULED = "scheduled"
CANCELLED = "cancelled"


@dataclass(frozen=True)
class TemplateTrip:
    schedule_trip_id: uuid.UUID
    # Minutes after the service day's local midnight, 0 to 1439 (TD-001).
    departure_minutes: int
    capacity: int


@dataclass(frozen=True)
class Schedule:
    schedule_id: uuid.UUID
    line_id: uuid.UUID
    name: str
    status: str
    days_of_week: tuple[int, ...]
    valid_from: date
    valid_to: date
    priority: int
    updated_at: datetime
    trips: tuple[TemplateTrip, ...] = ()

    def covers(self, day: date) -> bool:
        return self.valid_from <= day <= self.valid_to and day.isoweekday() in self.days_of_week

    def summary(self) -> dict[str, Any]:
        """contracts/schemas/schedule-summary-v2.schema.json: response body and event data."""
        return {
            "schedule_id": str(self.schedule_id),
            "line_id": str(self.line_id),
            "name": self.name,
            "status": self.status,
            "days_of_week": list(self.days_of_week),
            "valid_from": self.valid_from.isoformat(),
            "valid_to": self.valid_to.isoformat(),
            "priority": self.priority,
            "updated_at": utc_instant(self.updated_at),
        }


@dataclass(frozen=True)
class PlannedTrip:
    """A trip as the planner sees it: its row, its template's departure and its first stop."""

    trip_id: uuid.UUID
    line_id: uuid.UUID
    schedule_id: uuid.UUID
    schedule_trip_id: uuid.UUID
    service_day: date
    status: str
    capacity: int
    departure_minutes: int
    # expected_at of sequence 1; None only for a trip stored without stop times.
    first_expected_at: datetime | None


def winning_schedule(schedules: Iterable[Schedule], day: date) -> Schedule | None:
    """TD-004 of add-core-schema-and-contracts: the published schedule with the highest priority
    covering the day. The exclusion constraint leaves at most one per priority. Reconciliation and
    the timetable both use it, so they cannot disagree on a day's schedule."""
    covering = [schedule for schedule in schedules if schedule.covers(day)]
    return max(covering, key=lambda schedule: schedule.priority, default=None)


def days(first: date, last: date) -> list[date]:
    return [first + timedelta(days=offset) for offset in range((last - first).days + 1)]


class InvalidSchedule(Exception):
    """The window breaks a rule: order, 366 days, or entirely in the past at publication (422)."""


class ScheduleNotFound(LookupError):
    """No schedule with this id (404)."""


class ScheduleConflict(Exception):
    """A published schedule of the line with the same priority shares a day (409, TD-004 of
    add-core-schema-and-contracts)."""


class ScheduleStateInvalid(Exception):
    """A withdrawn schedule is published again (422, TD-006)."""
