"""Notification time windows: their shape, which moments are inside, and when the next one opens
(FR-SUB-04, NFR-DAT-03, NFR-SEC-08; TD-002, TD-004 of add-notification-time-windows).

Lisbon is on UTC+0 in winter and UTC+1 in summer. In 2026 the clocks jump from 01:00 to 02:00 on
29 March and go back from 02:00 to 01:00 on 25 October, both at 01:00 UTC.
"""

from datetime import datetime, time, timedelta, timezone

import pytest

from notification.subscriptions.windows import (
    LISBON,
    TimeWindow,
    WindowInvalid,
    first_with_offset,
    is_inside,
    next_opening,
    parse_windows,
)

UTC = timezone.utc
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri")
MORNINGS = TimeWindow(WEEKDAYS, time(7, 0), time(9, 30))
FRIDAY_NIGHT = TimeWindow(("fri",), time(22, 0), time(2, 0))


def lisbon(year, month, day, hour, minute=0, fold=0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=LISBON, fold=fold)


def utc(year, month, day, hour, minute=0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=UTC)


# 2026-12-07 is a Monday; December is on UTC+0.
@pytest.mark.parametrize(
    "moment,inside",
    (
        (lisbon(2026, 12, 8, 7, 0), True),
        (lisbon(2026, 12, 8, 9, 29), True),
        (lisbon(2026, 12, 8, 6, 59), False),
        (lisbon(2026, 12, 8, 9, 30), False),
        (lisbon(2026, 12, 12, 8, 0), False),
    ),
)
def test_fr_sub_04_same_day_window(moment, inside):
    assert is_inside([MORNINGS], moment) is inside


@pytest.mark.parametrize(
    "moment,inside",
    (
        (lisbon(2026, 12, 11, 22, 0), True),
        (lisbon(2026, 12, 12, 1, 59), True),
        (lisbon(2026, 12, 12, 2, 0), False),
        (lisbon(2026, 12, 11, 1, 0), False),
        (lisbon(2026, 12, 10, 23, 0), False),
    ),
)
def test_fr_sub_04_window_past_midnight_belongs_to_the_day_it_starts(moment, inside):
    assert is_inside([FRIDAY_NIGHT], moment) is inside


def test_fr_sub_04_whole_day_window_lasts_24_hours():
    weekend = TimeWindow(("sat", "sun"), time(0, 0), time(0, 0))
    assert is_inside([weekend], lisbon(2026, 12, 12, 0, 0))
    assert is_inside([weekend], lisbon(2026, 12, 13, 23, 59))
    assert not is_inside([weekend], lisbon(2026, 12, 11, 23, 59))
    assert not is_inside([weekend], lisbon(2026, 12, 14, 0, 0))

    monday_from_seven = TimeWindow(("mon",), time(7, 0), time(7, 0))
    assert is_inside([monday_from_seven], lisbon(2026, 12, 8, 6, 59))
    assert not is_inside([monday_from_seven], lisbon(2026, 12, 8, 7, 0))
    assert not is_inside([monday_from_seven], lisbon(2026, 12, 7, 6, 59))


def test_fr_sub_04_overlapping_windows_add_up():
    late_friday = TimeWindow(("fri",), time(9, 0), time(12, 0))
    assert is_inside([MORNINGS, late_friday], lisbon(2026, 12, 11, 11, 0))
    assert is_inside([MORNINGS, late_friday], lisbon(2026, 12, 11, 7, 30))
    assert not is_inside([MORNINGS, late_friday], lisbon(2026, 12, 10, 11, 0))


@pytest.mark.parametrize(
    "windows,moment,opening",
    (
        ([MORNINGS], lisbon(2026, 12, 8, 6, 30), utc(2026, 12, 8, 7, 0)),
        ([MORNINGS], lisbon(2026, 12, 11, 10, 0), utc(2026, 12, 14, 7, 0)),
        ([FRIDAY_NIGHT], lisbon(2026, 12, 12, 3, 0), utc(2026, 12, 18, 22, 0)),
        # Summer time: 07:00 in Lisbon is 06:00 UTC.
        ([MORNINGS], lisbon(2026, 6, 9, 6, 30), utc(2026, 6, 9, 6, 0)),
    ),
    ids=("before-the-window", "after-the-last-of-the-week", "past-midnight", "summer-time"),
)
def test_fr_sub_04_next_opening(windows, moment, opening):
    assert next_opening(windows, moment) == opening


def test_fr_sub_04_no_windows_no_opening():
    assert next_opening([], lisbon(2026, 12, 8, 6, 30)) is None


def test_nfr_dat_03_spring_change_opens_when_the_clocks_jump():
    # 01:30 does not exist on 29 March: the window opens at the jump, 01:00 UTC, which reads 02:00.
    window = TimeWindow(("sun",), time(1, 30), time(3, 0))
    assert next_opening([window], utc(2026, 3, 29, 0, 45)) == utc(2026, 3, 29, 1, 0)
    assert is_inside([window], utc(2026, 3, 29, 1, 0))
    assert not is_inside([window], utc(2026, 3, 29, 0, 59))


def test_nfr_dat_03_repeated_autumn_hour_is_inside_both_times():
    window = TimeWindow(("sun",), time(1, 15), time(1, 45))
    first, second = lisbon(2026, 10, 25, 1, 30), lisbon(2026, 10, 25, 1, 30, fold=1)
    assert first.astimezone(UTC) == utc(2026, 10, 25, 0, 30)
    assert second.astimezone(UTC) == utc(2026, 10, 25, 1, 30)
    assert is_inside([window], first) and is_inside([window], second)
    # 00:50 UTC reads 01:50 the first time; 01:15 comes again at 01:15 UTC.
    assert next_opening([window], utc(2026, 10, 25, 0, 50)) == utc(2026, 10, 25, 1, 15)


def test_nfr_dat_03_window_reentered_when_the_clocks_go_back():
    # 00:40 UTC reads 01:40, after the window; at 01:00 UTC the clock reads 01:00 again.
    window = TimeWindow(("sun",), time(0, 30), time(1, 30))
    assert not is_inside([window], utc(2026, 10, 25, 0, 40))
    assert next_opening([window], utc(2026, 10, 25, 0, 40)) == utc(2026, 10, 25, 1, 0)


def test_nfr_dat_03_window_in_the_skipped_hour_opens_a_week_later():
    window = TimeWindow(("sun",), time(1, 15), time(1, 45))
    # 22 March is a Sunday on UTC+0; on 29 March 01:15 to 01:45 never happens; 5 April is on UTC+1.
    assert next_opening([window], utc(2026, 3, 22, 1, 50)) == utc(2026, 4, 5, 0, 15)


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (datetime(2026, 3, 29, 0, 30, tzinfo=UTC), datetime(2026, 3, 29, 1, 30, tzinfo=UTC)),
        (datetime(2026, 10, 25, 0, 17, tzinfo=UTC), datetime(2026, 10, 25, 1, 0, 1, tzinfo=UTC)),
    ],
)
def test_nfr_dat_03_clock_change_found_inside_an_interval(before, after):
    # Lisbon's changes fall on whole UTC hours, which the hourly scan of next_opening meets exactly;
    # an interval that does not start on the hour still finds the change at 01:00 UTC.
    assert first_with_offset(before, after) == after.replace(hour=1, minute=0, second=0)


SCAN_WINDOWS = {
    "same-day-across-the-changing-hour": [TimeWindow(("sun",), time(1, 30), time(3, 0))],
    "wholly-in-the-changing-hour": [TimeWindow(("sun",), time(1, 15), time(1, 45))],
    "past-midnight-into-the-changing-hour": [TimeWindow(("sat",), time(23, 30), time(1, 30))],
    "re-entered-when-the-clocks-go-back": [TimeWindow(("sun",), time(0, 30), time(1, 30))],
    "whole-day": [TimeWindow(("sun",), time(1, 0), time(1, 0))],
    "overlapping": [
        TimeWindow(WEEKDAYS, time(7, 0), time(9, 30)),
        TimeWindow(("fri", "sat"), time(9, 0), time(2, 0)),
    ],
}
# Three days around each 2026 change, scanned for up to 16 days after.
PERIODS = {"spring": utc(2026, 3, 27, 0, 0), "autumn": utc(2026, 10, 23, 0, 0)}
MINUTE = timedelta(minutes=1)


@pytest.mark.parametrize("period", PERIODS, ids=str)
@pytest.mark.parametrize("kind", SCAN_WINDOWS, ids=str)
def test_nfr_dat_03_next_opening_matches_minute_scan(kind, period):
    windows = SCAN_WINDOWS[kind]
    start = PERIODS[period]
    minutes = int(timedelta(days=19) / MINUTE)
    inside = [is_inside(windows, start + index * MINUTE) for index in range(minutes)]
    # next_inside[i]: the first minute at or after i that is inside.
    next_inside: list[int | None] = [None] * (minutes + 1)
    for index in range(minutes - 1, -1, -1):
        next_inside[index] = index if inside[index] else next_inside[index + 1]

    checked = 0
    for index in range(0, int(timedelta(days=3) / MINUTE), 7):
        if inside[index]:
            continue
        expected = next_inside[index + 1]
        assert expected is not None
        moment = start + index * MINUTE
        assert next_opening(windows, moment) == start + expected * MINUTE, moment
        checked += 1
    assert checked > 100


def test_nfr_sec_08_windows_round_trip():
    body = [
        {"days": ["mon", "tue", "wed", "thu", "fri"], "start": "07:00", "end": "09:30"},
        {"days": ["sat"], "start": "22:00", "end": "02:00"},
    ]
    assert [window.to_json() for window in parse_windows(body)] == body
    assert parse_windows([]) == []


def window(**changes):
    return {"days": ["mon"], "start": "07:00", "end": "09:30", **changes}


@pytest.mark.parametrize(
    "body,message",
    (
        ({"days": ["mon"]}, "time_windows must be a list"),
        ([window()] * 11, "at most 10 windows"),
        (["07:00"], r"time_windows\[0\] must be an object"),
        ([{"days": ["mon"], "start": "07:00"}], r"time_windows\[0\]\.end is required"),
        ([window(note="x")], r"time_windows\[0\]\.note is not a known field"),
        ([window(days=[])], r"\.days must be a list of one to seven days"),
        ([window(days="mon")], r"\.days must be a list of one to seven days"),
        ([window(days=["monday"])], r"\.days may contain only mon, tue"),
        ([window(days=["mon", "mon"])], r"\.days must not repeat a day"),
        ([window(), window(start="7:00")], r"time_windows\[1\]\.start must be a time"),
        ([window(end="24:00")], r"\.end must be a time"),
        ([window(start="07:00:00")], r"\.start must be a time"),
        ([window(start=700)], r"\.start must be a time"),
    ),
    ids=(
        "not-a-list", "too-many", "not-an-object", "missing-field", "unknown-field", "no-days",
        "days-not-a-list", "unknown-day", "repeated-day", "short-time", "past-23-59", "seconds",
        "number",
    ),
)
def test_nfr_sec_08_malformed_windows_rejected(body, message):
    with pytest.raises(WindowInvalid, match=message):
        parse_windows(body)
