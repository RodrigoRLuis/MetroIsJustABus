"""Stop times of a trip from its departure and its line's travel times (TD-002 of
add-schedules-and-trips): pure, no database, the one function that generation, recompute and
reinstatement all use, so a trip's times never depend on which path produced them.
"""

import uuid
from collections.abc import Iterable
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from typing import NamedTuple
from zoneinfo import ZoneInfo

LISBON = ZoneInfo("Europe/Lisbon")
MINUTE = timedelta(minutes=1)


class StopTime(NamedTuple):
    sequence: int
    stop_id: uuid.UUID
    # Minutes after the service day's local midnight; may pass 24:00 (up to 47:59).
    local_minutes: int
    scheduled_at: datetime
    expected_at: datetime


def lisbon_date(instant: datetime) -> date:
    """The calendar date in Lisbon at an instant: "today" for the schedule and trip rules."""
    return instant.astimezone(LISBON).date()


# Pure, and the same local times recur on every run of a line: cached, so a page of projected
# trips does not repeat the time-zone arithmetic (TD-008 of add-rolling-trip-generation).
@lru_cache(maxsize=65536)
def lisbon_instant(service_day: date, local_minutes: int) -> datetime:
    """The UTC instant of a local time of the service day in Europe/Lisbon (TD-006 of
    add-core-schema-and-contracts).

    A time that occurs twice, when clocks go back, takes its first occurrence (fold=0). A time that
    does not exist, when clocks go forward, maps to the instant of the change: zoneinfo alone would
    place it after the change (01:15 on 2027-03-28 as 01:15Z), so the gap is detected by converting
    to UTC and back.
    """
    wall = datetime.combine(service_day, time()) + timedelta(minutes=local_minutes)
    instant = wall.replace(tzinfo=LISBON, fold=0).astimezone(timezone.utc)
    if instant.astimezone(LISBON).replace(tzinfo=None) == wall:
        return instant
    # In the gap, fold=0 uses the offset before the change, so the instant lies after it: step back
    # to the change itself, which is on a whole minute and at most one gap length away.
    after = instant.astimezone(LISBON).utcoffset()
    while (instant - MINUTE).astimezone(LISBON).utcoffset() == after:
        instant -= MINUTE
    return instant


def lisbon_day_bounds(day: date) -> tuple[datetime, datetime]:
    """The UTC instants of the Lisbon calendar day: [its local midnight, the next one). It lasts 25
    hours when clocks go back and 23 when they go forward. Local midnight always exists, because
    Lisbon changes clocks at 01:00 UTC (TD-004 of add-passenger-consultation)."""
    return lisbon_instant(day, 0), lisbon_instant(day + timedelta(days=1), 0)


def stop_times(
    service_day: date, departure_minutes: int, line_stops: Iterable[tuple[uuid.UUID, int]]
) -> list[StopTime]:
    """Each stop at departure plus its travel_minutes; expected_at starts as scheduled_at.

    Disruption effects are applied after this function by the planner (FEAT-CORE-06), so it stays
    pure.
    """
    result: list[StopTime] = []
    for sequence, (stop_id, travel_minutes) in enumerate(line_stops, start=1):
        local_minutes = departure_minutes + travel_minutes
        scheduled_at = lisbon_instant(service_day, local_minutes)
        # Travel times never decrease and both rules above keep that order, so this cannot fail
        # for valid lines (TD-002).
        assert not result or scheduled_at >= result[-1].scheduled_at, "stop times decrease"
        result.append(StopTime(sequence, stop_id, local_minutes, scheduled_at, scheduled_at))
    return result
