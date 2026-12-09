"""Stop times are departure plus travel time, placed in Europe/Lisbon (FR-NET-03, NFR-DAT-03;
TD-002 of add-schedules-and-trips)."""

import uuid
from datetime import date, datetime, timezone

from core.trips.timing import lisbon_day_bounds, stop_times

A, B, C = (uuid.UUID(int=index) for index in range(1, 4))


def line(*minutes: int) -> list[tuple[uuid.UUID, int]]:
    return list(zip((A, B, C), minutes))


def local(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def times(service_day: date, departure: str, *minutes: int) -> list[tuple[str, datetime]]:
    hours, mins = departure.split(":")
    result = stop_times(service_day, int(hours) * 60 + int(mins), line(*minutes))
    assert [stop.expected_at for stop in result] == [stop.scheduled_at for stop in result]
    assert [stop.scheduled_at for stop in result] == sorted(stop.scheduled_at for stop in result)
    return [(local(stop.local_minutes), stop.scheduled_at) for stop in result]


def test_fr_net_03_stop_time_is_departure_plus_travel_time():
    result = stop_times(date(2026, 12, 7), 7 * 60 + 15, line(0, 40, 75))

    assert [(stop.sequence, stop.stop_id) for stop in result] == [(1, A), (2, B), (3, C)]
    assert [local(stop.local_minutes) for stop in result] == ["07:15", "07:55", "08:30"]
    assert [stop.scheduled_at for stop in result] == [
        utc("2026-12-07T07:15:00Z"), utc("2026-12-07T07:55:00Z"), utc("2026-12-07T08:30:00Z")
    ]
    # Summer time: Lisbon is UTC+1.
    assert times(date(2026, 7, 6), "07:15", 0, 40, 75)[0] == ("07:15", utc("2026-07-06T06:15:00Z"))


def test_nfr_dat_03_trip_past_midnight_stop_times():
    assert times(date(2026, 12, 18), "23:30", 0, 40, 75) == [
        ("23:30", utc("2026-12-18T23:30:00Z")),
        ("24:10", utc("2026-12-19T00:10:00Z")),
        ("24:45", utc("2026-12-19T00:45:00Z")),
    ]


def test_nfr_dat_03_spring_forward_gap_maps_to_change_instant():
    # 01:15 does not exist on 2027-03-28: clocks jump from 01:00 to 02:00 at 01:00Z.
    assert times(date(2027, 3, 28), "00:30", 0, 45, 120) == [
        ("00:30", utc("2027-03-28T00:30:00Z")),
        ("01:15", utc("2027-03-28T01:00:00Z")),
        ("02:30", utc("2027-03-28T01:30:00Z")),
    ]
    # The first and last minutes of the gap map to the change, which is also the instant of 02:00.
    assert times(date(2027, 3, 28), "01:00", 0, 59, 60) == [
        ("01:00", utc("2027-03-28T01:00:00Z")),
        ("01:59", utc("2027-03-28T01:00:00Z")),
        ("02:00", utc("2027-03-28T01:00:00Z")),
    ]
    # Past midnight of the day before: 25:15 of 2027-03-27 is 01:15 on 2027-03-28.
    assert times(date(2027, 3, 27), "23:30", 0, 105)[1] == ("25:15", utc("2027-03-28T01:00:00Z"))


def test_nfr_dat_03_fall_back_takes_first_occurrence():
    # 01:00-01:59 occurs twice on 2026-10-25: first at UTC+1, then at UTC+0 from 01:00Z.
    assert times(date(2026, 10, 25), "00:50", 0, 40, 80) == [
        ("00:50", utc("2026-10-24T23:50:00Z")),
        ("01:30", utc("2026-10-25T00:30:00Z")),
        ("02:10", utc("2026-10-25T02:10:00Z")),
    ]


def test_nfr_dat_03_latest_stop_time_is_47_59():
    assert times(date(2026, 12, 18), "23:59", 0, 1440) == [
        ("23:59", utc("2026-12-18T23:59:00Z")),
        ("47:59", utc("2026-12-19T23:59:00Z")),
    ]


def test_nfr_dat_03_lisbon_day_bounds_on_dst_days():
    """A Lisbon calendar day in UTC: 25 hours when clocks go back, 23 when they go forward, and
    WET (UTC) or WEST (UTC+1) midnights on ordinary days (TD-004 of add-passenger-consultation)."""
    cases = {
        date(2026, 10, 25): ("2026-10-24T23:00:00Z", "2026-10-26T00:00:00Z", 25),
        date(2027, 3, 28): ("2027-03-28T00:00:00Z", "2027-03-28T23:00:00Z", 23),
        date(2026, 12, 7): ("2026-12-07T00:00:00Z", "2026-12-08T00:00:00Z", 24),
        date(2026, 7, 15): ("2026-07-14T23:00:00Z", "2026-07-15T23:00:00Z", 24),
    }
    for day, (start, end, hours) in cases.items():
        first, after = lisbon_day_bounds(day)
        assert (first, after) == (utc(start), utc(end)), day
        assert (after - first).total_seconds() == hours * 3600, day
