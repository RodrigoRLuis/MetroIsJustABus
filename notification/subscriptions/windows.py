"""A passenger's notification time windows (add-notification-time-windows TD-002, TD-004, TD-009).

A window names days of the week and a start and an end on the Europe/Lisbon wall clock. A moment is
inside a window when its Lisbon wall-clock time is on a listed day from start until end; a window
whose end is before its start passes midnight and belongs to the day it starts, and one whose start
equals its end lasts 24 hours. The wall clock decides across daylight-saving changes, so the hour
skipped in spring is never inside and the hour repeated in autumn is inside both times.

No I/O and no clock: callers pass the moment.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

LISBON = ZoneInfo("Europe/Lisbon")
# Indexed by date.weekday().
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
MAX_WINDOWS = 10
WINDOW_FIELDS = {"days", "start", "end"}
TIME_PATTERN = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")
# A window wholly in the hour skipped in spring opens a week later at the earliest, and a week
# after any moment every listed day has come round again: fifteen local days hold every opening.
SEARCH_DAYS = 15


class WindowInvalid(ValueError):
    """A malformed list of windows. The message names the field and the rule, never the value."""


@dataclass(frozen=True)
class TimeWindow:
    days: tuple[str, ...]
    start: time
    end: time

    def contains(self, local: datetime) -> bool:
        """Whether a Lisbon wall-clock time is inside this window (TD-002)."""
        day = DAYS[local.weekday()]
        previous_day = DAYS[(local.weekday() - 1) % 7]
        clock = local.time()
        if self.start < self.end:
            return day in self.days and self.start <= clock < self.end
        # Past midnight, or 24 hours when start equals end: from start on a listed day until end on
        # the day after.
        return (day in self.days and clock >= self.start) or (
            previous_day in self.days and clock < self.end
        )

    def to_json(self) -> dict[str, Any]:
        return {
            "days": list(self.days),
            "start": self.start.strftime("%H:%M"),
            "end": self.end.strftime("%H:%M"),
        }


def parse_windows(value: Any) -> list[TimeWindow]:
    """The windows of a request body, in the order sent; raises WindowInvalid."""
    if not isinstance(value, list):
        raise WindowInvalid("time_windows must be a list.")
    if len(value) > MAX_WINDOWS:
        raise WindowInvalid(f"time_windows may hold at most {MAX_WINDOWS} windows.")
    return [parse_window(f"time_windows[{index}]", item) for index, item in enumerate(value)]


def parse_window(name: str, value: Any) -> TimeWindow:
    if not isinstance(value, dict):
        raise WindowInvalid(f"{name} must be an object.")
    missing, unknown = sorted(WINDOW_FIELDS - set(value)), sorted(set(value) - WINDOW_FIELDS)
    if missing:
        raise WindowInvalid(f"{name}.{missing[0]} is required.")
    if unknown:
        raise WindowInvalid(f"{name}.{unknown[0]} is not a known field.")
    days = value["days"]
    if not isinstance(days, list) or not days:
        raise WindowInvalid(f"{name}.days must be a list of one to seven days.")
    for day in days:
        if not isinstance(day, str) or day not in DAYS:
            raise WindowInvalid(f"{name}.days may contain only {', '.join(DAYS)}.")
    if len(set(days)) != len(days):
        raise WindowInvalid(f"{name}.days must not repeat a day.")
    start = parse_time(f"{name}.start", value["start"])
    return TimeWindow(tuple(days), start, parse_time(f"{name}.end", value["end"]))


def parse_time(name: str, value: Any) -> time:
    if not isinstance(value, str) or not TIME_PATTERN.fullmatch(value):
        raise WindowInvalid(f"{name} must be a time from 00:00 to 23:59 as HH:MM.")
    return time(int(value[:2]), int(value[3:]))


def wall_clock(moment: datetime) -> datetime:
    """The moment's Lisbon wall-clock time, without a zone."""
    return moment.astimezone(LISBON).replace(tzinfo=None)


def is_inside(windows: Iterable[TimeWindow], moment: datetime) -> bool:
    local = wall_clock(moment)
    return any(window.contains(local) for window in windows)


def held_until(windows: Sequence[TimeWindow], moment: datetime) -> datetime | None:
    """When a notification delivered at this moment becomes visible, or None for at once: no
    windows, or a moment inside one (TD-003)."""
    if not windows or is_inside(windows, moment):
        return None
    return next_opening(windows, moment)


def next_opening(windows: Sequence[TimeWindow], moment: datetime) -> datetime | None:
    """The earliest moment after this one that is inside a window, in UTC (TD-004).

    Whether a moment is inside changes only where the wall clock reaches a window's start or where
    the clocks change, so those are the candidates: each start in the next fifteen local days, in
    both occurrences when it falls in the repeated autumn hour and in none when it falls in the
    skipped spring hour, and every clock change in those days. A clock change covers a start in the
    skipped hour, where the window opens as the clocks jump, and a window that the clocks going back
    re-enter without passing its start. None only when there are no windows.
    """
    if not windows:
        return None
    after = moment.astimezone(timezone.utc)
    first_day = wall_clock(after).date()
    days = [first_day + timedelta(days=offset) for offset in range(SEARCH_DAYS)]
    candidates = set(clock_changes(days[0], days[-1] + timedelta(days=1)))
    for day in days:
        for window in windows:
            if DAYS[day.weekday()] in window.days:
                candidates.update(occurrences(datetime.combine(day, window.start)))
    openings = [c for c in candidates if c > after and is_inside(windows, c)]
    return min(openings) if openings else None


def occurrences(local: datetime) -> list[datetime]:
    """The UTC moments whose Lisbon wall clock reads this time: none, one, or two in the repeated
    hour."""
    found = []
    for fold in (0, 1):
        moment = local.replace(tzinfo=LISBON, fold=fold).astimezone(timezone.utc)
        if wall_clock(moment) == local and moment not in found:
            found.append(moment)
    return found


def clock_changes(first: date, last: date) -> list[datetime]:
    """The UTC moments in [first, last), as Lisbon dates, where Lisbon's offset changes."""
    start = datetime.combine(first, time(), tzinfo=LISBON).astimezone(timezone.utc)
    end = datetime.combine(last, time(), tzinfo=LISBON).astimezone(timezone.utc)
    changes = []
    hour = timedelta(hours=1)
    moment = start
    while moment < end:
        later = moment + hour
        if moment.astimezone(LISBON).utcoffset() != later.astimezone(LISBON).utcoffset():
            changes.append(first_with_offset(moment, later))
        moment = later
    return changes


def first_with_offset(before: datetime, after: datetime) -> datetime:
    """The first second in (before, after] with after's offset; the offsets differ at the ends."""
    target = after.astimezone(LISBON).utcoffset()
    low, high = before, after
    while high - low > timedelta(seconds=1):
        middle = low + (high - low) / 2
        if middle.astimezone(LISBON).utcoffset() == target:
            high = middle
        else:
            low = middle
    return high.replace(microsecond=0)
