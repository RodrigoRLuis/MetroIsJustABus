"""Disruption reads (FR-INF-07, FR-INF-08; TD-004 to TD-006 of add-passenger-consultation): no HTTP,
no SQL."""

import uuid
from datetime import date, datetime
from typing import Any, Protocol

from core.disruptions.model import ACTIVE, PLANNED, RESOLVED, WITHDRAWN, Disruption
from core.trips.timing import lisbon_day_bounds
from platform_common.auth import Clock


class DisruptionStore(Protocol):
    def open_disruptions(
        self, now: datetime, line_id: uuid.UUID | None, stop_id: uuid.UUID | None
    ) -> list[Disruption]: ...

    def timetable_notices(
        self, line_id: uuid.UUID, day: date, day_start: datetime, day_end: datetime
    ) -> list[Disruption]: ...


def derived_status(disruption: Disruption, now: datetime) -> str:
    """TD-005, in this order. A window that ended without a staff action reads as resolved: the
    contract has no `ended` status, and showing it active would tell passengers it still applies."""
    if disruption.withdrawn_at is not None:
        return WITHDRAWN
    if disruption.resolved_at is not None:
        return RESOLVED
    if disruption.ends_at is not None and disruption.ends_at <= now:
        return RESOLVED
    if disruption.starts_at > now:
        return PLANNED
    return ACTIVE


class DisruptionService:
    def __init__(self, store: DisruptionStore, clock: Clock):
        self.store = store
        self.clock = clock

    def _snapshots(self, disruptions: list[Disruption], now: datetime) -> list[dict[str, Any]]:
        return [item.snapshot(derived_status(item, now)) for item in disruptions]

    def list_open(
        self, line_id: uuid.UUID | None, stop_id: uuid.UUID | None
    ) -> list[dict[str, Any]]:
        """Active and planned disruptions, optionally by line and by stop (TD-006)."""
        now = self.clock()
        return self._snapshots(self.store.open_disruptions(now, line_id, stop_id), now)

    def notices(self, line_id: uuid.UUID, day: date) -> list[dict[str, Any]]:
        """The timetable's notices of the line on the date (TD-004), each with its status now.
        Resolved ones stay notices over their effective window: a past date shows what happened."""
        day_start, day_end = lisbon_day_bounds(day)
        now = self.clock()
        return self._snapshots(
            self.store.timetable_notices(line_id, day, day_start, day_end), now
        )
