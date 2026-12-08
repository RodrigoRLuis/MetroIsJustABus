"""Disruption effects on one trip (TD-001 to TD-004 of add-disruption-management): pure, no HTTP, no
SQL and no clock of its own. Every path that writes a trip (registration, update, resolution and
withdrawal of a disruption; generation, reinstatement and recompute of trips) rebuilds the trip's
state with `apply`, from its planned stop times and every disruption that may cover it. Effects are
never patched onto stored values, so the result does not depend on the order of operations.
"""

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol

from core.disruptions.model import Disruption
from core.trips.timing import StopTime

SCHEDULED = "scheduled"
CANCELLED = "cancelled"
DELAY = "delay"
CANCELLATION = "cancellation"
DIVERSION = "diversion"

STOP_KEYS = (
    "sequence", "stop_id", "local_minutes", "scheduled_at", "expected_at", "not_served",
    "alternative_stop_id",
)


class TripKey(Protocol):
    trip_id: uuid.UUID
    line_id: uuid.UUID
    status: str


@dataclass(frozen=True)
class TripState:
    status: str
    # Stop rows as stored: STOP_KEYS, in sequence order.
    stops: list[dict[str, Any]]
    # The disruptions that cover the trip or one of its stops that has not passed (TD-006).
    causes: frozenset[uuid.UUID] = frozenset()


def _before_end(instant: datetime, end: datetime | None) -> bool:
    return end is None or instant < end


def _inside(instant: datetime, window: tuple[datetime, datetime | None]) -> bool:
    start, end = window
    return start <= instant and _before_end(instant, end)


def cancels(disruption: Disruption, trip: TripKey, first_scheduled_at: datetime) -> bool:
    """TD-002: a cancellation by lines covers trips of its lines whose first stop is scheduled
    inside the window; a cancellation by trips covers each named trip whose first stop is
    scheduled before the window's end, so a running trip can be cancelled by name."""
    window = disruption.window()
    if disruption.type != CANCELLATION or window is None:
        return False
    if disruption.trips_named:
        return trip.trip_id in disruption.trip_ids and _before_end(first_scheduled_at, window[1])
    return trip.line_id in disruption.line_ids and _inside(first_scheduled_at, window)


def delay_at(disruption: Disruption, trip: TripKey, stop: StopTime) -> int:
    """TD-002: minutes a delay adds at a stop of its trip, from its sequence on, for stops
    scheduled before the window's end. The window's start is ignored: staff name the trip."""
    window = disruption.window()
    if (
        disruption.type != DELAY
        or window is None
        or trip.trip_id not in disruption.trip_ids
        or stop.sequence < (disruption.delay_from_sequence or 0)
        or not _before_end(stop.scheduled_at, window[1])
    ):
        return 0
    return disruption.delay_minutes or 0


def diverts(disruption: Disruption, trip: TripKey, stop: StopTime) -> bool:
    """TD-002: a diversion covers a named stop on trips of its lines scheduled there inside the
    window."""
    window = disruption.window()
    return (
        disruption.type == DIVERSION
        and window is not None
        and trip.line_id in disruption.line_ids
        and stop.stop_id in dict(disruption.alternatives)
        and _inside(stop.scheduled_at, window)
    )


EARLIEST = datetime.min.replace(tzinfo=timezone.utc)


def registration_order(disruption: Disruption) -> tuple[datetime, uuid.UUID]:
    # TD-004: the later created_at wins, then the larger id. created_at comes from the injected
    # clock, so tests are deterministic.
    return disruption.created_at or EARLIEST, disruption.disruption_id


def stop_effect(
    trip: TripKey, stop: StopTime, disruptions: Sequence[Disruption]
) -> dict[str, Any]:
    """The stop as the disruptions make it, from its plan (TD-001, TD-004): delays add up, and the
    latest registered diversion of the stop gives the alternative. A delay and a diversion touch
    different columns, so they combine without a rule."""
    minutes = sum(delay_at(disruption, trip, stop) for disruption in disruptions)
    diversions = [disruption for disruption in disruptions if diverts(disruption, trip, stop)]
    latest = max(diversions, key=registration_order) if diversions else None
    return {
        "sequence": stop.sequence,
        "stop_id": stop.stop_id,
        "local_minutes": stop.local_minutes,
        "scheduled_at": stop.scheduled_at,
        # Elapsed minutes on a UTC instant, so a clock change in between does not matter.
        "expected_at": stop.scheduled_at + timedelta(minutes=minutes),
        "not_served": latest is not None,
        "alternative_stop_id": dict(latest.alternatives)[stop.stop_id] if latest else None,
    }


def stored_row(row: dict[str, Any]) -> dict[str, Any]:
    return {key: row[key] for key in STOP_KEYS}


def stored_plan(rows: Sequence[dict[str, Any]]) -> list[StopTime]:
    """A trip's stored stop times as its plan, without effects (TD-003: a started trip keeps it)."""
    return [
        StopTime(row["sequence"], row["stop_id"], row["local_minutes"], row["scheduled_at"],
                 row["scheduled_at"])
        for row in rows
    ]


def finished(stored: Sequence[dict[str, Any]], now: datetime) -> bool:
    return bool(stored) and stored[-1]["expected_at"] <= now


def apply(
    trip: TripKey,
    planned: Sequence[StopTime],
    stored: Sequence[dict[str, Any]] | None,
    disruptions: Iterable[Disruption],
    now: datetime,
) -> TripState:
    """The trip's status and stop rows under every disruption that covers it.

    `planned` are the stop times of `core.trips.timing.stop_times` (or, for a started trip, its
    stored plan); `stored` are its stored rows, or None for a new trip. TD-003: a finished trip
    keeps its stored state, and a stop whose stored expected_at is at or before now keeps its row;
    the status of a started trip may still change. A cancelled trip keeps the other effects on its
    stops (TD-004), so lifting the cancellation restores them without a special case.
    """
    relevant = list(disruptions)
    if stored and finished(stored, now):
        return TripState(trip.status, [stored_row(row) for row in stored])
    passed = {
        row["sequence"]: stored_row(row) for row in stored or () if row["expected_at"] <= now
    }
    stops = [
        passed.get(stop.sequence) or stop_effect(trip, stop, relevant) for stop in planned
    ]
    first = planned[0].scheduled_at
    open_stops = [stop for stop in planned if stop.sequence not in passed]
    causes = frozenset(
        disruption.disruption_id
        for disruption in relevant
        if cancels(disruption, trip, first)
        or any(
            delay_at(disruption, trip, stop) or diverts(disruption, trip, stop)
            for stop in open_stops
        )
    )
    cancelled = any(cancels(disruption, trip, first) for disruption in relevant)
    return TripState(CANCELLED if cancelled else SCHEDULED, stops, causes)
