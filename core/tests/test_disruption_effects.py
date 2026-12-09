"""Disruption effects on one trip (FR-DIS-02 to FR-DIS-05, FR-DIS-07, FR-HIS-01, NFR-DAT-03;
TD-001 to TD-004 of add-disruption-management). Pure: no database, no clock."""

import itertools
import uuid
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from core.disruptions.effects import CANCELLED, SCHEDULED, apply
from core.disruptions.model import Disruption
from core.trips.timing import StopTime, stop_times

LINE_3 = uuid.uuid4()
LINE_15E = uuid.uuid4()
SANTOS, CAIS, RATO = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()


def at(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def on_dec_7(clock: str) -> datetime:
    return at(f"2026-12-07T{clock}:00Z")


@dataclass(frozen=True)
class Trip:
    trip_id: uuid.UUID
    line_id: uuid.UUID
    status: str


def trip(line_id=LINE_3, status=SCHEDULED) -> Trip:
    return Trip(uuid.uuid4(), line_id, status)


def planned(instants, stop_ids=None) -> list[StopTime]:
    """Stops at the given UTC instants; local_minutes is irrelevant to the effects."""
    stop_ids = stop_ids or [uuid.uuid4() for _ in instants]
    return [
        StopTime(sequence, stop_id, 0, instant, instant)
        for sequence, (stop_id, instant) in enumerate(zip(stop_ids, instants, strict=True), 1)
    ]


def stored(plan, expected=None, not_served=None) -> list[dict]:
    """Stored rows of a plan; `expected` and `not_served` override by sequence."""
    expected, not_served = expected or {}, not_served or {}
    return [
        {
            "trip_id": uuid.uuid4(),
            "sequence": stop.sequence,
            "stop_id": stop.stop_id,
            "local_minutes": stop.local_minutes,
            "scheduled_at": stop.scheduled_at,
            "expected_at": expected.get(stop.sequence, stop.scheduled_at),
            "not_served": stop.sequence in not_served,
            "alternative_stop_id": not_served.get(stop.sequence),
        }
        for stop in plan
    ]


CREATED = on_dec_7("05:00")


def disruption(type, starts_at, ends_at=None, **fields) -> Disruption:
    values = {
        "disruption_id": uuid.uuid4(),
        "type": type,
        "description": "Road works",
        "starts_at": starts_at,
        "ends_at": ends_at,
        "resolved_at": None,
        "withdrawn_at": None,
        "delay_minutes": None,
        "delay_from_sequence": None,
        "line_ids": (),
        "stop_ids": (),
        "trip_ids": (),
        "updated_at": CREATED,
        "trips_named": type == "delay",
        "created_at": CREATED,
    }
    values.update(fields)
    return Disruption(**values)


def line_cancellation(starts_at, ends_at, line_id=LINE_3, **fields) -> Disruption:
    return disruption("cancellation", starts_at, ends_at, line_ids=(line_id,), **fields)


def named_cancellation(running, starts_at, ends_at=None, **fields) -> Disruption:
    return disruption(
        "cancellation", starts_at, ends_at, line_ids=(running.line_id,),
        trip_ids=(running.trip_id,), trips_named=True, **fields,
    )


def delay(delayed, minutes, from_sequence, starts_at, ends_at=None, **fields) -> Disruption:
    return disruption(
        "delay", starts_at, ends_at, line_ids=(delayed.line_id,), trip_ids=(delayed.trip_id,),
        delay_minutes=minutes, delay_from_sequence=from_sequence, **fields,
    )


def diversion(starts_at, ends_at, alternative, stop_id=SANTOS, **fields) -> Disruption:
    return disruption(
        "diversion", starts_at, ends_at, line_ids=(LINE_3,), stop_ids=(stop_id,),
        alternatives=((stop_id, alternative),), **fields,
    )


def expected(state) -> list[datetime]:
    return [stop["expected_at"] for stop in state.stops]


def diverted(state) -> list[tuple[bool, uuid.UUID | None]]:
    return [(stop["not_served"], stop["alternative_stop_id"]) for stop in state.stops]


# FR-DIS-04: cancellations ------------------------------------------------------------------------


def test_fr_dis_04_line_cancellation_cancels_departures_inside_window():
    cancellation = line_cancellation(on_dec_7("14:00"), on_dec_7("16:00"))
    now = on_dec_7("12:00")
    statuses = {}
    for departure in ("13:40", "14:20", "15:50", "16:05"):
        plan = planned([on_dec_7(departure), on_dec_7(departure) + timedelta(minutes=30)])
        statuses[departure] = apply(trip(), plan, stored(plan), [cancellation], now).status

    assert statuses == {
        "13:40": SCHEDULED, "14:20": CANCELLED, "15:50": CANCELLED, "16:05": SCHEDULED
    }
    other_line = trip(line_id=LINE_15E)
    plan = planned([on_dec_7("14:20"), on_dec_7("14:50")])
    assert apply(other_line, plan, None, [cancellation], now).status == SCHEDULED


def test_fr_dis_04_named_trip_cancelled_while_running():
    running = trip()
    plan = planned([on_dec_7(clock) for clock in ("13:40", "13:50", "14:00", "14:10")])
    rows = stored(plan, expected={2: on_dec_7("13:52")})  # served two minutes late
    now = on_dec_7("14:05")

    state = apply(running, plan, rows, [named_cancellation(running, now)], now)

    assert state.status == CANCELLED
    assert state.stops[:3] == [
        {key: row[key] for key in state.stops[0]} for row in rows[:3]
    ]
    assert expected(state)[3] == on_dec_7("14:10")


def test_fr_dis_04_cancellation_reaches_trip_past_midnight():
    plan = stop_times(date(2026, 12, 18), 24 * 60 + 35, [(uuid.uuid4(), 0), (uuid.uuid4(), 20)])
    assert plan[0].scheduled_at == at("2026-12-19T00:35:00Z")
    cancellation = line_cancellation(at("2026-12-19T00:00:00Z"), at("2026-12-19T02:00:00Z"))

    state = apply(trip(), plan, None, [cancellation], at("2026-12-18T22:00:00Z"))

    assert state.status == CANCELLED


# FR-DIS-03: delays -------------------------------------------------------------------------------


def test_fr_dis_03_delay_shifts_from_sequence():
    running = trip()
    plan = planned([on_dec_7(clock) for clock in ("07:15", "07:22", "07:28", "07:35")])
    now = on_dec_7("07:20")

    state = apply(running, plan, stored(plan), [delay(running, 10, 2, now)], now)

    assert expected(state) == [on_dec_7(clock) for clock in ("07:15", "07:32", "07:38", "07:45")]
    assert [stop["scheduled_at"] for stop in state.stops] == [stop.scheduled_at for stop in plan]
    assert state.status == SCHEDULED


def test_fr_dis_03_delay_ignores_window_start():
    # Staff name the trip, so stops scheduled before starts_at are shifted too (TD-002).
    delayed = trip()
    plan = planned([on_dec_7(clock) for clock in ("07:15", "07:22", "07:28", "07:35")])
    later_start = delay(delayed, 10, 2, on_dec_7("07:30"))

    state = apply(delayed, plan, stored(plan), [later_start], on_dec_7("07:10"))

    assert expected(state) == [on_dec_7(clock) for clock in ("07:15", "07:32", "07:38", "07:45")]


def test_fr_dis_03_delay_across_clocks_going_back():
    delayed = trip()
    plan = planned(
        [at("2026-10-24T23:50:00Z"), at("2026-10-25T00:30:00Z"), at("2026-10-25T02:10:00Z")]
    )
    now = at("2026-10-25T00:10:00Z")

    state = apply(delayed, plan, stored(plan), [delay(delayed, 30, 2, now)], now)

    assert expected(state)[1:] == [at("2026-10-25T01:00:00Z"), at("2026-10-25T02:40:00Z")]


# FR-DIS-05: diversions ---------------------------------------------------------------------------


def santos_trip(line_id, clock):
    """A trip that serves Santos at the given time, between two other stops."""
    when = on_dec_7(clock)
    return trip(line_id=line_id), planned(
        [when - timedelta(minutes=5), when, when + timedelta(minutes=5)],
        [uuid.uuid4(), SANTOS, uuid.uuid4()],
    )


def test_fr_dis_05_diversion_marks_stops_inside_window_only():
    detour = diversion(on_dec_7("06:00"), on_dec_7("20:00"), CAIS)
    now = on_dec_7("05:00")

    inside = apply(*santos_trip(LINE_3, "19:50"), None, [detour], now)
    after = apply(*santos_trip(LINE_3, "20:10"), None, [detour], now)
    other_line = apply(*santos_trip(LINE_15E, "12:00"), None, [detour], now)

    assert diverted(inside) == [(False, None), (True, CAIS), (False, None)]
    assert diverted(after) == [(False, None)] * 3
    assert diverted(other_line) == [(False, None)] * 3
    assert inside.status == SCHEDULED


def test_fr_dis_05_diversion_without_alternative():
    detour = diversion(on_dec_7("06:00"), on_dec_7("20:00"), None)

    state = apply(*santos_trip(LINE_3, "12:00"), None, [detour], on_dec_7("05:00"))

    assert diverted(state)[1] == (True, None)


# FR-DIS-07, FR-DIS-02, FR-HIS-01 ---------------------------------------------------------------


def test_fr_dis_07_delay_does_not_move_trip_into_cancellation():
    delayed = trip()
    plan = planned([on_dec_7("13:55"), on_dec_7("14:25")])
    disruptions = [
        delay(delayed, 10, 1, on_dec_7("13:00")),
        line_cancellation(on_dec_7("14:00"), on_dec_7("16:00")),
    ]

    state = apply(delayed, plan, stored(plan), disruptions, on_dec_7("13:30"))

    assert state.status == SCHEDULED
    assert expected(state)[0] == on_dec_7("14:05")


def test_fr_dis_02_resolution_ends_effect_on_later_stops():
    delayed = trip()
    plan = planned([on_dec_7(clock) for clock in ("07:15", "07:28", "07:35", "07:45")])
    rows = stored(plan, expected={2: on_dec_7("07:38"), 3: on_dec_7("07:45"), 4: on_dec_7("07:55")})
    resolved = delay(delayed, 10, 2, on_dec_7("07:00"), resolved_at=on_dec_7("07:30"))

    state = apply(delayed, plan, rows, [resolved], on_dec_7("07:30"))

    # Stop 2 is scheduled before the resolution and not reached yet, so it keeps the delay.
    assert expected(state) == [on_dec_7(clock) for clock in ("07:15", "07:38", "07:35", "07:45")]


def test_fr_dis_02_withdrawal_reverts_unpassed_stops():
    delayed = trip()
    plan = planned([on_dec_7(clock) for clock in ("07:15", "07:22", "07:28", "07:35")])
    rows = stored(plan, expected={2: on_dec_7("07:32"), 3: on_dec_7("07:38"), 4: on_dec_7("07:45")})
    withdrawn = delay(delayed, 10, 2, on_dec_7("07:20"), withdrawn_at=on_dec_7("07:33"))

    state = apply(delayed, plan, rows, [withdrawn], on_dec_7("07:33"))

    assert expected(state) == [on_dec_7(clock) for clock in ("07:15", "07:32", "07:28", "07:35")]


def test_fr_his_01_passed_stops_and_finished_trips_frozen():
    ran = trip()
    plan = planned([on_dec_7("07:15"), on_dec_7("07:22")])
    rows = stored(plan, expected={2: on_dec_7("07:25")}, not_served={1: CAIS})
    now = on_dec_7("08:00")
    disruptions = [named_cancellation(ran, on_dec_7("06:00")), delay(ran, 10, 1, on_dec_7("06:00"))]

    state = apply(ran, plan, rows, disruptions, now)

    assert state.status == SCHEDULED
    assert state.stops == [{key: row[key] for key in state.stops[0]} for row in rows]

    # A running trip: its passed stop keeps its stored row, even with a stale not_served.
    state = apply(ran, plan, rows, [], on_dec_7("07:20"))
    assert state.stops[0]["not_served"] is True
    assert expected(state)[1] == on_dec_7("07:22")


# TD-004: combined disruptions --------------------------------------------------------------------


def test_fr_dis_03_delays_add_by_sequence():
    delayed = trip()
    plan = planned([on_dec_7("07:00") + timedelta(minutes=10 * index) for index in range(5)])
    disruptions = [
        delay(delayed, 5, 2, on_dec_7("06:00")),
        delay(delayed, 10, 4, on_dec_7("06:00")),
    ]

    state = apply(delayed, plan, None, disruptions, on_dec_7("06:30"))

    shifts = [(e - s.scheduled_at) // timedelta(minutes=1) for e, s in zip(expected(state), plan)]
    assert shifts == [0, 5, 5, 15, 15]


def test_fr_dis_05_latest_diversion_wins_then_earlier_returns():
    earlier = diversion(on_dec_7("06:00"), on_dec_7("20:00"), CAIS, created_at=on_dec_7("05:00"))
    later = diversion(on_dec_7("06:00"), on_dec_7("20:00"), RATO, created_at=on_dec_7("05:30"))
    running, plan = santos_trip(LINE_3, "12:00")

    state = apply(running, plan, None, [later, earlier], on_dec_7("06:00"))
    assert diverted(state)[1] == (True, RATO)

    withdrawn = replace(later, withdrawn_at=on_dec_7("11:00"))
    state = apply(running, plan, stored(plan, not_served={2: RATO}), [withdrawn, earlier],
                  on_dec_7("11:00"))
    assert diverted(state)[1] == (True, CAIS)

    # Equal registration instants: the larger id decides, whatever the input order.
    first, second = sorted(
        [replace(earlier, created_at=CREATED), replace(later, created_at=CREATED)],
        key=lambda item: item.disruption_id,
    )
    for order in ([first, second], [second, first]):
        state = apply(running, plan, None, order, on_dec_7("06:00"))
        assert diverted(state)[1] == (True, dict(second.alternatives)[SANTOS])


def test_fr_dis_04_withdrawn_cancellation_keeps_delay():
    delayed = trip()
    plan = planned([on_dec_7("14:20"), on_dec_7("14:50")])
    late = delay(delayed, 10, 1, on_dec_7("13:00"))
    cancellation = line_cancellation(on_dec_7("14:00"), on_dec_7("16:00"))
    now = on_dec_7("13:30")

    cancelled = apply(delayed, plan, stored(plan), [late, cancellation], now)
    assert cancelled.status == CANCELLED
    assert expected(cancelled) == [on_dec_7("14:30"), on_dec_7("15:00")]

    withdrawn = replace(cancellation, withdrawn_at=now)
    rows = stored(plan, expected={1: on_dec_7("14:30"), 2: on_dec_7("15:00")})
    state = apply(replace(delayed, status=CANCELLED), plan, rows, [late, withdrawn], now)
    assert state.status == SCHEDULED
    assert expected(state) == [on_dec_7("14:30"), on_dec_7("15:00")]


def test_fr_dis_03_result_independent_of_order():
    affected, plan = santos_trip(LINE_3, "14:20")
    disruptions = [
        delay(affected, 5, 1, on_dec_7("06:00")),
        delay(affected, 10, 2, on_dec_7("06:00")),
        diversion(on_dec_7("06:00"), on_dec_7("20:00"), CAIS, created_at=on_dec_7("05:00")),
        diversion(on_dec_7("06:00"), on_dec_7("20:00"), RATO, created_at=on_dec_7("05:10")),
        line_cancellation(on_dec_7("14:00"), on_dec_7("16:00")),
    ]
    now = on_dec_7("06:30")

    # Compared by equality, not repr: a frozenset of causes may print in insertion order.
    results = [
        apply(affected, plan, stored(plan), order, now)
        for order in itertools.permutations(disruptions)
    ]

    assert all(result == results[0] for result in results)
    state = apply(affected, plan, stored(plan), disruptions, now)
    assert state.status == CANCELLED
    assert diverted(state)[1] == (True, RATO)
    assert expected(state)[2] == plan[2].scheduled_at + timedelta(minutes=15)


def test_fr_dis_02_window_closed_before_start_has_no_effect():
    delayed = trip()
    plan = planned([on_dec_7("07:15"), on_dec_7("07:22")])
    never_began = delay(delayed, 10, 1, on_dec_7("09:00"), resolved_at=on_dec_7("07:00"))

    state = apply(delayed, plan, None, [never_began], on_dec_7("07:00"))

    assert expected(state) == [stop.scheduled_at for stop in plan]
