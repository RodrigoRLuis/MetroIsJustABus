"""Schedule and trip planner rules without a database (FR-NET-03, FR-NET-04, FR-NET-06, FR-NET-07;
TD-003 to TD-006 and TD-008 of add-schedules-and-trips). The stores are in-memory stand-ins; SQL and
locks are covered by core/tests/integration/test_schedule_endpoints.py."""

import uuid
from dataclasses import replace
from datetime import date, datetime, timezone

import pytest

from core.disruptions.model import Disruption
from core.network.model import DEACTIVATED, LineStop
from core.schedules.model import (
    CANCELLED,
    DRAFT,
    PUBLISHED,
    SCHEDULED,
    WITHDRAWN,
    InvalidSchedule,
    Schedule,
    TemplateTrip,
    days,
    winning_schedule,
)
from core.schedules.planner import LineDays, TripPlanner, window_end
from core.schedules.service import ScheduleService, template_trips
from testsupport.audit import MemoryAudit
from testsupport.clock import FixedClock
from testsupport.schedules import (
    LINE,
    A,
    B,
    C,
    D,
    MemoryOutbox,
    MemoryPlannerStore,
    minutes,
)

NOW = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
CID = "3c0a6f9e-2b7d-4e51-8a3f-9d6c1b2e4f70"
def planner(store):
    outbox = MemoryOutbox()
    return TripPlanner(store, outbox), outbox


def test_fr_net_04_highest_priority_schedule_wins_each_day():
    store = MemoryPlannerStore()
    base = store.publish(0, date(2026, 12, 21), date(2026, 12, 31))
    holiday = store.publish(1, date(2026, 12, 24), date(2026, 12, 24), departures=("09:00",))
    special = store.publish(2, date(2026, 12, 24), date(2026, 12, 25), departures=("10:00",),
                            days_of_week=(4,))
    trip_planner, outbox = planner(store)

    trip_planner.reconcile(LINE, date(2026, 12, 21), date(2026, 12, 25), NOW, CID)

    assert store.on(date(2026, 12, 21)) == {base.schedule_id: [SCHEDULED, SCHEDULED]}
    assert store.on(date(2026, 12, 23)) == {base.schedule_id: [SCHEDULED, SCHEDULED]}
    # Thursday: the special event (2) beats the holiday (1) and the base (0).
    assert store.on(date(2026, 12, 24)) == {special.schedule_id: [SCHEDULED]}
    assert holiday.schedule_id not in {trip.schedule_id for trip in store.trips.values()}
    # Friday: the special schedule covers the date but not the weekday.
    assert store.on(date(2026, 12, 25)) == {base.schedule_id: [SCHEDULED, SCHEDULED]}
    assert outbox.types() == ["core.trip.scheduled"] * 9
    for event in outbox.events:
        trip_id = uuid.UUID(event["data"]["trip_id"])
        assert event["occurred_at"] == "2026-12-07T10:00:00+00:00"
        assert event["data"]["updated_at"] == "2026-12-07T10:00:00Z"
        assert event["correlation_id"] == CID
        assert store.trips[trip_id].capacity == event["data"]["capacity"] == 80


def test_fr_net_04_departed_runs_and_past_days_not_generated():
    store = MemoryPlannerStore()
    schedule = store.publish(0, date(2026, 12, 1), date(2026, 12, 9))
    trip_planner, outbox = planner(store)

    trip_planner.generate(schedule, date(2026, 12, 1), date(2026, 12, 9), NOW, CID)

    generated = sorted(
        (trip.service_day, trip.departure_minutes) for trip in store.trips.values()
    )
    # 10:00Z on Monday 2026-12-07: today's 07:15 run has departed, earlier days are past.
    assert generated == [
        (date(2026, 12, 7), minutes("23:30")),
        (date(2026, 12, 8), minutes("07:15")),
        (date(2026, 12, 8), minutes("23:30")),
        (date(2026, 12, 9), minutes("07:15")),
        (date(2026, 12, 9), minutes("23:30")),
    ]
    assert len(outbox.events) == 5

    # Generating again is a no-op: every template trip has its trip.
    trip_planner.generate(schedule, date(2026, 12, 1), date(2026, 12, 9), NOW, CID)
    assert len(store.trips) == 5 and len(outbox.events) == 5


def test_fr_net_04_cancelled_trips_untouched_by_reconcile():
    store = MemoryPlannerStore()
    day = date(2026, 12, 24)
    base = store.publish(0, date(2026, 12, 21), date(2026, 12, 31))
    early = store.seed(base, day, template=0)
    cancelled = store.seed(base, day, status=CANCELLED, template=1)
    holiday = store.publish(1, day, day, departures=("09:00",))
    trip_planner, outbox = planner(store)

    trip_planner.reconcile(LINE, day, day, NOW, CID)

    assert store.trips[early].status == WITHDRAWN
    assert store.trips[cancelled].status == CANCELLED
    assert cancelled not in {uuid.UUID(e["data"]["trip_id"]) for e in outbox.events}
    assert sorted(outbox.types()) == ["core.trip.scheduled", "core.trip.withdrawn"]
    assert store.on(day, SCHEDULED) == {holiday.schedule_id: [SCHEDULED]}

    # Withdrawing the holiday: the withdrawn base trip comes back, the cancelled one stays.
    store.schedules.remove(holiday)
    trip_planner.reconcile(LINE, day, day, NOW, CID)
    assert store.trips[early].status == SCHEDULED
    assert store.trips[cancelled].status == CANCELLED
    assert outbox.types()[-2:] == ["core.trip.withdrawn", "core.trip.reinstated"]


def test_fr_net_07_deactivated_line_reconcile_only_withdraws():
    store = MemoryPlannerStore()
    day = date(2026, 12, 24)
    base = store.publish(0, date(2026, 12, 21), date(2026, 12, 31))
    holiday = store.publish(1, day, day, departures=("09:00",))
    holiday_trip = store.seed(holiday, day)
    withdrawn_base = store.seed(base, day, status=WITHDRAWN)
    store.status = DEACTIVATED
    # Staff withdraw the holiday; the base schedule wins the day again.
    store.schedules.remove(holiday)
    trip_planner, outbox = planner(store)

    trip_planner.reconcile(LINE, day, day, NOW, CID)

    assert store.trips[holiday_trip].status == WITHDRAWN
    assert store.trips[withdrawn_base].status == WITHDRAWN
    assert len(store.trips) == 2
    assert outbox.types() == ["core.trip.withdrawn"]
    trip_planner.generate(base, day, day, NOW, CID)
    assert len(store.trips) == 2


def test_fr_net_07_recompute_skips_trips_with_unchanged_stop_times():
    store = MemoryPlannerStore()
    base = store.publish(0, date(2026, 12, 7), date(2026, 12, 11))
    old_line = [LineStop(A, 0), LineStop(B, 30), LineStop(C, 75)]
    stale = store.seed(base, date(2026, 12, 8), line_stops=old_line)
    current = store.seed(base, date(2026, 12, 9))
    # Started at 07:15 today: frozen whatever the line says (TD-004).
    running = store.seed(base, date(2026, 12, 7), line_stops=old_line)
    before = {trip_id: list(store.times[trip_id]) for trip_id in (current, running)}
    trip_planner, outbox = planner(store)

    trip_planner.recompute_line(LINE, NOW, CID)

    assert [stop["local_minutes"] for stop in store.times[stale]] == [435, 475, 510]
    assert store.updated[stale] == NOW
    assert {trip_id: store.times[trip_id] for trip_id in before} == before
    assert store.updated[current] != NOW and store.updated[running] != NOW
    [event] = outbox.events
    assert event["event_type"] == "core.trip.scheduled"
    assert event["data"]["trip_id"] == str(stale)
    assert [stop["local_time"] for stop in event["data"]["stops"]] == ["07:15", "07:55", "08:30"]
    assert event["data"]["capacity"] == 80 and event["data"]["status"] == SCHEDULED


def test_fr_inf_04_timetable_and_reconciliation_share_winner():
    """The timetable (FR-INF-04) and reconciliation pick a day's schedule with one function, so a
    day's timetable shows the template trips of exactly the schedule whose trips were generated."""
    store = MemoryPlannerStore()
    base = store.publish(0, date(2026, 12, 21), date(2026, 12, 31))
    store.publish(1, date(2026, 12, 24), date(2026, 12, 24), departures=("09:00",))
    store.publish(2, date(2026, 12, 24), date(2026, 12, 25), departures=("10:00",),
                  days_of_week=(4,))
    trip_planner, _ = planner(store)
    first, last = date(2026, 12, 19), date(2026, 12, 31)
    trip_planner.reconcile(LINE, first, last, NOW, CID)

    context = LineDays(True, store.stops, store.published_schedules(LINE, first, last), {})
    for day in days(first, last):
        winner = winning_schedule(store.published_schedules(LINE, day, day), day)
        assert context.winner(day) == winner, day
        generated = set(store.on(day))
        assert generated == ({winner.schedule_id} if winner else set()), day
        if winner:
            departures = [trip["departure"] for trip in template_trips(winner, store.stops, day)]
            assert len(departures) == len(store.on(day)[winner.schedule_id]), day
    # Weekend days of the base window are covered by no schedule.
    assert winning_schedule(store.schedules, date(2026, 12, 26)) is None
    assert winning_schedule(store.schedules, date(2026, 12, 28)) == base


# add-disruption-management: the planner applies disruption effects (TD-005 to TD-007) -------------


def utc(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def registered(type, starts_at, ends_at=None, **fields) -> Disruption:
    values = {
        "disruption_id": uuid.uuid4(), "type": type, "description": "Road works",
        "starts_at": utc(starts_at), "ends_at": utc(ends_at) if ends_at else None,
        "resolved_at": None, "withdrawn_at": None, "delay_minutes": None,
        "delay_from_sequence": None, "line_ids": (LINE,), "stop_ids": (), "trip_ids": (),
        "updated_at": NOW, "trips_named": type == "delay", "created_at": NOW,
    }
    values.update(fields)
    return Disruption(**values)


def test_fr_dis_04_generated_trip_inside_cancellation_is_cancelled():
    store = MemoryPlannerStore()
    cancellation = registered("cancellation", "2026-12-10T14:00:00Z", "2026-12-10T16:00:00Z")
    store.disruptions.append(cancellation)
    schedule = store.publish(0, date(2026, 12, 10), date(2026, 12, 10),
                             departures=("13:40", "14:20"))
    trip_planner, outbox = planner(store)

    trip_planner.generate(schedule, date(2026, 12, 10), date(2026, 12, 10), NOW, CID)

    by_departure = {trip.departure_minutes: trip for trip in store.trips.values()}
    assert by_departure[minutes("14:20")].status == CANCELLED
    assert by_departure[minutes("13:40")].status == SCHEDULED
    assert store.links == {cancellation.disruption_id: {by_departure[minutes("14:20")].trip_id}}
    statuses = {event["data"]["trip_id"]: event["data"]["status"] for event in outbox.events}
    assert outbox.types() == ["core.trip.scheduled"] * 2
    assert statuses[str(by_departure[minutes("14:20")].trip_id)] == CANCELLED
    assert all("cause_disruption_id" not in event["data"] for event in outbox.events)


def test_fr_dis_05_generated_trip_inside_diversion_not_served():
    store = MemoryPlannerStore()
    diversion = registered(
        "diversion", "2026-12-10T06:00:00Z", "2026-12-10T20:00:00Z", stop_ids=(B,),
        alternatives=((B, D),),
    )
    store.disruptions.append(diversion)
    schedule = store.publish(0, date(2026, 12, 10), date(2026, 12, 11), departures=("07:15",))
    trip_planner, outbox = planner(store)

    trip_planner.generate(schedule, date(2026, 12, 10), date(2026, 12, 11), NOW, CID)

    inside = next(t for t in store.trips.values() if t.service_day == date(2026, 12, 10))
    after = next(t for t in store.trips.values() if t.service_day == date(2026, 12, 11))
    rows = store.times[inside.trip_id]
    diverted = [(row["not_served"], row["alternative_stop_id"]) for row in rows]
    assert diverted == [(False, None), (True, D), (False, None)]
    assert not any(row["not_served"] for row in store.times[after.trip_id])
    assert inside.status == SCHEDULED
    assert store.links == {diversion.disruption_id: {inside.trip_id}}
    [snapshot] = [e["data"] for e in outbox.events if e["data"]["trip_id"] == str(inside.trip_id)]
    assert [stop["not_served"] for stop in snapshot["stops"]] == [False, True, False]


def test_fr_dis_05_reinstated_trip_gets_diversion():
    store = MemoryPlannerStore()
    day = date(2026, 12, 24)
    base = store.publish(0, date(2026, 12, 21), date(2026, 12, 31), departures=("07:15",))
    trip_id = store.seed(base, day)
    holiday = store.publish(1, day, day, departures=("09:00",))
    trip_planner, outbox = planner(store)
    trip_planner.reconcile(LINE, day, day, NOW, CID)
    assert store.trips[trip_id].status == WITHDRAWN

    store.disruptions.append(registered(
        "diversion", "2026-12-24T00:00:00Z", "2026-12-25T00:00:00Z", stop_ids=(B,),
        alternatives=((B, None),),
    ))
    store.schedules.remove(holiday)
    trip_planner.reconcile(LINE, day, day, NOW, CID)

    assert store.trips[trip_id].status == SCHEDULED
    assert [row["not_served"] for row in store.times[trip_id]] == [False, True, False]
    reinstated = [e for e in outbox.events if e["event_type"] == "core.trip.reinstated"]
    assert [stop["not_served"] for stop in reinstated[-1]["data"]["stops"]] == [False, True, False]


def test_fr_dis_03_delay_survives_line_edit():
    store = MemoryPlannerStore()
    schedule = store.publish(0, date(2026, 12, 8), date(2026, 12, 8), departures=("07:15",))
    trip_id = store.seed(schedule, date(2026, 12, 8))
    store.disruptions.append(registered(
        "delay", "2026-12-08T07:00:00Z", trip_ids=(trip_id,), delay_minutes=10,
        delay_from_sequence=2,
    ))
    trip_planner, outbox = planner(store)

    store.stops = [LineStop(A, 0), LineStop(B, 45), LineStop(C, 80)]
    trip_planner.recompute_line(LINE, NOW, CID)

    rows = store.times[trip_id]
    assert [row["scheduled_at"] for row in rows] == [
        utc("2026-12-08T07:15:00Z"), utc("2026-12-08T08:00:00Z"), utc("2026-12-08T08:35:00Z")
    ]
    assert [row["expected_at"] for row in rows] == [
        utc("2026-12-08T07:15:00Z"), utc("2026-12-08T08:10:00Z"), utc("2026-12-08T08:45:00Z")
    ]
    assert outbox.types() == ["core.trip.scheduled"]
    assert store.links == {}  # a delay names its trip; it is linked at registration

    # Recomputing again changes nothing, so no event: the delay is not added twice.
    trip_planner.recompute_line(LINE, NOW, CID)
    assert outbox.types() == ["core.trip.scheduled"]
    assert store.times[trip_id][1]["expected_at"] == utc("2026-12-08T08:10:00Z")


# TripPlanner.rebuild after a disruption write (TD-003, TD-007 of add-disruption-management) -------

DAY = date(2026, 12, 8)


def delayed_day() -> tuple[MemoryPlannerStore, Schedule, uuid.UUID]:
    """The base schedule's 07:15 trip of Tuesday 2026-12-08, stops A 07:15, B 07:55, C 08:30."""
    store = MemoryPlannerStore()
    base = store.publish(0, date(2026, 12, 7), date(2026, 12, 18), departures=("07:15",))
    return store, base, store.seed(base, DAY)


def rebuild(store, trip_planner, disruption, *trip_ids):
    """Register or change `disruption` in the store and rebuild the trips, as the service does."""
    known = disruption.disruption_id
    store.disruptions = [d for d in store.disruptions if d.disruption_id != known]
    store.disruptions.append(disruption)
    trip_planner.rebuild(list(trip_ids), disruption.disruption_id, NOW, CID)


def test_fr_dis_06_trip_event_type_by_change():
    store, _, trip_id = delayed_day()
    trip_planner, outbox = planner(store)
    cancellation = registered("cancellation", "2026-12-08T07:00:00Z", "2026-12-08T08:00:00Z")
    delay = registered("delay", "2026-12-08T07:00:00Z", trip_ids=(trip_id,), delay_minutes=10,
                       delay_from_sequence=2)
    diversion = registered("diversion", "2026-12-08T07:00:00Z", "2026-12-08T09:00:00Z",
                           stop_ids=(B,), alternatives=((B, D),))
    withdrawn = {"withdrawn_at": NOW}
    steps = [
        (cancellation, "core.trip.cancelled", CANCELLED),
        (replace(cancellation, **withdrawn), "core.trip.reinstated", SCHEDULED),
        (delay, "core.trip.delayed", SCHEDULED),
        (replace(delay, **withdrawn), "core.trip.delayed", SCHEDULED),
        (diversion, "core.trip.diverted", SCHEDULED),
        (replace(diversion, **withdrawn), "core.trip.diverted", SCHEDULED),
    ]
    for disruption, event_type, status in steps:
        rebuild(store, trip_planner, disruption, trip_id)

        event = outbox.events[-1]
        assert (event["event_type"], event["data"]["status"]) == (event_type, status)
        assert event["data"]["cause_disruption_id"] == str(disruption.disruption_id)
        assert store.trips[trip_id].status == status
    assert len(outbox.events) == len(steps)

    # After every withdrawal the trip is back to its plan: no delay, every stop served.
    assert [row["expected_at"] for row in store.times[trip_id]] == [
        row["scheduled_at"] for row in store.times[trip_id]
    ]
    assert outbox.events[3]["data"]["stops"][1]["expected_at"] == "2026-12-08T07:55:00Z"
    assert not any(row["not_served"] for row in store.times[trip_id])


def test_fr_dis_06_unchanged_trip_writes_no_event():
    store, _, trip_id = delayed_day()
    trip_planner, outbox = planner(store)
    updated = store.updated[trip_id]

    other_day = registered("cancellation", "2026-12-09T07:00:00Z", "2026-12-09T08:00:00Z")
    rebuild(store, trip_planner, other_day, trip_id)

    assert outbox.events == []
    assert store.updated[trip_id] == updated


def test_fr_dis_04_cancellation_rewrites_no_stop_times():
    """A cancellation changes the status alone (TD-004), so the stop rows stay: rewriting those of
    every trip a long cancellation covers went past core's 150 ms statement timeout."""
    store, _, trip_id = delayed_day()
    trip_planner, outbox = planner(store)
    rewritten = []
    store.replace_stop_times = lambda trips, now: rewritten.append(set(trips))

    cancellation = registered("cancellation", "2026-12-08T00:00:00Z", "2026-12-09T00:00:00Z")
    rebuild(store, trip_planner, cancellation, trip_id)

    assert store.trips[trip_id].status == CANCELLED
    assert store.updated[trip_id] == NOW
    assert outbox.types() == ["core.trip.cancelled"]
    assert rewritten == []


def test_fr_dis_02_reinstated_trip_follows_current_line():
    store, _, trip_id = delayed_day()
    trip_planner, outbox = planner(store)
    cancellation = registered("cancellation", "2026-12-08T00:00:00Z", "2026-12-09T00:00:00Z")
    rebuild(store, trip_planner, cancellation, trip_id)
    # A line edit leaves the cancelled trip as it is (FR-NET-07).
    store.stops = [LineStop(A, 0), LineStop(D, 20), LineStop(B, 45), LineStop(C, 80)]
    trip_planner.recompute_line(LINE, NOW, CID)
    assert [row["stop_id"] for row in store.times[trip_id]] == [A, B, C]

    rebuild(store, trip_planner, replace(cancellation, withdrawn_at=NOW), trip_id)

    assert store.trips[trip_id].status == SCHEDULED
    assert [(row["stop_id"], row["scheduled_at"]) for row in store.times[trip_id]] == [
        (A, utc("2026-12-08T07:15:00Z")), (D, utc("2026-12-08T07:35:00Z")),
        (B, utc("2026-12-08T08:00:00Z")), (C, utc("2026-12-08T08:35:00Z")),
    ]
    assert outbox.types() == ["core.trip.cancelled", "core.trip.reinstated"]
    assert len(outbox.events[-1]["data"]["stops"]) == 4


def test_fr_dis_02_lifted_cancellation_withdraws_trip_of_losing_schedule():
    store, _, base_trip = delayed_day()
    trip_planner, outbox = planner(store)
    cancellation = registered("cancellation", "2026-12-08T00:00:00Z", "2026-12-09T00:00:00Z")
    rebuild(store, trip_planner, cancellation, base_trip)
    # A holiday override published meanwhile: reconciliation leaves the cancelled base trip, and
    # the holiday trip is generated cancelled too.
    store.publish(1, DAY, DAY, departures=("09:00",))
    trip_planner.reconcile(LINE, DAY, DAY, NOW, CID)
    [holiday_trip] = [t for t in store.trips if t != base_trip]
    assert store.trips[base_trip].status == store.trips[holiday_trip].status == CANCELLED

    rebuild(store, trip_planner, replace(cancellation, withdrawn_at=NOW), base_trip, holiday_trip)

    assert store.trips[base_trip].status == WITHDRAWN
    assert store.trips[holiday_trip].status == SCHEDULED
    lifted = {e["data"]["trip_id"]: e for e in outbox.events[-2:]}
    assert lifted[str(base_trip)]["event_type"] == "core.trip.withdrawn"
    assert lifted[str(holiday_trip)]["event_type"] == "core.trip.reinstated"
    assert {e["data"]["cause_disruption_id"] for e in lifted.values()} == {
        str(cancellation.disruption_id)
    }


def test_fr_dis_02_lifted_cancellation_on_deactivated_line_withdraws_trip():
    store, _, trip_id = delayed_day()
    trip_planner, outbox = planner(store)
    cancellation = registered("cancellation", "2026-12-08T00:00:00Z", "2026-12-09T00:00:00Z")
    rebuild(store, trip_planner, cancellation, trip_id)
    store.status = DEACTIVATED

    rebuild(store, trip_planner, replace(cancellation, withdrawn_at=NOW), trip_id)

    assert store.trips[trip_id].status == WITHDRAWN
    assert outbox.types()[-1] == "core.trip.withdrawn"


# Audit entries (FR-HIS-03; TD-002, TD-005 of add-history-and-audit) -------------------------------


class MemoryScheduleStore(MemoryPlannerStore):
    """The schedule commands' store over the planner's in-memory one."""

    def find_line_status(self, line_id):
        return self.status

    def lock_line(self, line_id):
        return self.status

    def insert_schedule(self, line_id, name, days_of_week, valid_from, valid_to, priority, trips,
                        now):
        schedule = Schedule(
            uuid.uuid4(), line_id, name, DRAFT, tuple(days_of_week), valid_from, valid_to,
            priority, now, tuple(TemplateTrip(uuid.uuid4(), *trip) for trip in trips),
        )
        self.schedules.append(schedule)
        return schedule

    def find_schedule(self, schedule_id):
        return next((s for s in self.schedules if s.schedule_id == schedule_id), None)

    lock_schedule = find_schedule

    def set_status(self, schedule_id, status, now):
        found = self.find_schedule(schedule_id)
        changed = replace(found, status=status, updated_at=now)
        self.schedules[self.schedules.index(found)] = changed
        return changed


class RecordingReconcile:
    def __init__(self):
        self.calls: list[tuple] = []

    def lock_trips(self, line_id, first, last=None):
        pass  # Locking is TD-007 of add-event-publishing; nothing to lock in memory.

    def reconcile(self, line_id, first, last, now, correlation_id):
        self.calls.append((line_id, first, last, now, correlation_id))


def schedule_service():
    store, outbox, audit = MemoryScheduleStore(), MemoryOutbox(), MemoryAudit()
    clock = FixedClock(NOW)
    service = ScheduleService(store, RecordingReconcile(), clock, outbox, audit=audit)
    return service, outbox, audit, clock


def draft(service, cid=CID) -> dict:
    return service.create(
        LINE, "Line 15E December", [1, 2, 3, 4, 5], date(2026, 12, 7), date(2026, 12, 31), 0,
        [(minutes("07:15"), 80)], cid,
    )


def test_fr_his_03_schedule_commands_record_one_entry_each():
    service, outbox, audit, clock = schedule_service()
    created = draft(service, "cid-create")
    schedule_id = uuid.UUID(created["schedule_id"])
    clock.advance(60)
    published = service.publish(schedule_id, "cid-publish")
    clock.advance(60)
    withdrawn = service.withdraw(schedule_id, "cid-withdraw")

    assert audit.actions() == [
        ("schedule", "created"), ("schedule", "published"), ("schedule", "withdrawn"),
    ]
    snapshots = [created, published.summary(), withdrawn.summary()]
    cids = ["cid-create", "cid-publish", "cid-withdraw"]
    for entry, snapshot, cid in zip(audit.entries, snapshots, cids, strict=True):
        assert entry.entity_id == str(schedule_id)
        assert entry.snapshot == snapshot
        assert entry.correlation_id == cid
        assert entry.occurred_at.isoformat() == snapshot["updated_at"].replace("Z", "+00:00")
    # The draft's entry holds the ScheduleDetail that createSchedule answers, trips included.
    assert audit.entries[0].snapshot["trips"][0]["departure"] == "07:15"
    assert [event["data"] for event in outbox.events] == snapshots[1:]


def test_fr_his_03_draft_create_and_discard_recorded_without_event():
    service, outbox, audit, clock = schedule_service()
    schedule_id = uuid.UUID(draft(service)["schedule_id"])
    clock.advance(60)
    service.withdraw(schedule_id, CID)

    assert audit.actions() == [("schedule", "created"), ("schedule", "withdrawn")]
    assert outbox.events == []
    assert service.planner.calls == []


def test_fr_his_03_repeated_publish_or_withdraw_records_nothing():
    service, outbox, audit, clock = schedule_service()
    schedule_id = uuid.UUID(draft(service)["schedule_id"])
    service.publish(schedule_id, CID)
    clock.advance(60)
    service.publish(schedule_id, CID)
    service.withdraw(schedule_id, CID)
    clock.advance(60)
    service.withdraw(schedule_id, CID)

    assert audit.actions() == [
        ("schedule", "created"), ("schedule", "published"), ("schedule", "withdrawn"),
    ]
    assert len(outbox.events) == 2


# The rolling window (TD-001, TD-003 of add-rolling-trip-generation) -------------------------------


class RecordingPlanner(TripPlanner):
    """The real planner, recording the day ranges the service locks and reconciles."""

    def __init__(self, store, outbox):
        super().__init__(store, outbox)
        self.locked: list[tuple] = []
        self.reconciled: list[tuple] = []

    def lock_trips(self, line_id, first, last=None):
        self.locked.append((first, last))
        super().lock_trips(line_id, first, last)

    def reconcile(self, line_id, first, last, now, correlation_id):
        self.reconciled.append((first, last))
        super().reconcile(line_id, first, last, now, correlation_id)


def window_service():
    store, outbox, audit = MemoryScheduleStore(), MemoryOutbox(), MemoryAudit()
    clock = FixedClock(NOW)
    trip_planner = RecordingPlanner(store, outbox)
    return ScheduleService(store, trip_planner, clock, outbox, audit=audit), store, outbox, clock


def published(service, valid_from, valid_to, priority=0, departures=("07:15", "23:30"),
              days_of_week=(1, 2, 3, 4, 5)) -> uuid.UUID:
    created = service.create(
        LINE, f"Priority {priority}", list(days_of_week), valid_from, valid_to, priority,
        [(minutes(d), 80) for d in departures], CID,
    )
    schedule_id = uuid.UUID(created["schedule_id"])
    service.publish(schedule_id, CID)
    return schedule_id


def test_fr_net_03_publication_generates_only_the_window():
    service, store, outbox, _ = window_service()

    published(service, date(2026, 12, 7), date(2026, 12, 18))

    generated = sorted((trip.service_day, trip.departure_minutes) for trip in store.trips.values())
    # Monday 2026-12-07 at 10:00Z: the window ends on Sunday 2026-12-13, and today's 07:15 run
    # has departed.
    assert generated == sorted(
        [(date(2026, 12, day), minutes("23:30")) for day in range(7, 12)]
        + [(date(2026, 12, day), minutes("07:15")) for day in range(8, 12)]
    )
    assert outbox.types().count("core.trip.scheduled") == 9
    assert service.planner.locked == [(date(2026, 12, 7), date(2026, 12, 13))]
    assert service.planner.reconciled == [(date(2026, 12, 7), date(2026, 12, 13))]


def test_fr_net_03_schedule_starting_after_the_window_generates_nothing():
    service, store, outbox, _ = window_service()

    schedule_id = published(service, date(2027, 1, 4), date(2027, 1, 29))

    assert store.find_schedule(schedule_id).status == PUBLISHED
    assert store.trips == {}
    assert outbox.types() == ["core.schedule.published"]


def test_fr_net_04_override_after_the_window_changes_no_stored_trip():
    service, store, outbox, _ = window_service()
    published(service, date(2026, 12, 7), date(2027, 1, 31))
    before = dict(store.trips)
    events = len(outbox.events)

    # Wednesday 2027-01-20 lies after the window, which ends on 2026-12-13.
    published(service, date(2027, 1, 20), date(2027, 1, 20), priority=1, departures=("09:00",))

    assert store.trips == before
    assert outbox.types()[events:] == ["core.schedule.published"]
    assert max(trip.service_day for trip in store.trips.values()) <= date(2026, 12, 13)


def test_fr_net_07_withdrawal_reconciles_only_the_window():
    service, store, outbox, clock = window_service()
    schedule_id = published(service, date(2026, 12, 7), date(2027, 1, 31))
    service.planner.locked.clear()
    service.planner.reconciled.clear()
    clock.advance(3600)

    service.withdraw(schedule_id, CID)

    window = (date(2026, 12, 7), date(2026, 12, 13))
    assert service.planner.locked == [window]
    assert service.planner.reconciled == [window]
    assert {trip.status for trip in store.trips.values()} == {WITHDRAWN}
    assert outbox.types().count("core.trip.withdrawn") == len(store.trips)


def test_nfr_dat_03_window_end_follows_lisbon_date_in_summer_time():
    # 23:30Z on 1 June is 00:30 on 2 June in Lisbon (UTC+1): the window ends on 8 June.
    assert window_end(utc("2027-06-01T23:30:00Z")) == date(2027, 6, 8)
    assert window_end(utc("2027-06-01T22:59:00Z")) == date(2027, 6, 7)
    # In winter Lisbon is on UTC.
    assert window_end(utc("2026-12-10T23:30:00Z")) == date(2026, 12, 16)
    assert window_end(utc("2026-12-11T00:30:00Z")) == date(2026, 12, 17)


# The window may span a year (TD-009 of add-rolling-trip-generation) ------------------------------


def year_draft(service, valid_to):
    return service.create(
        LINE, "Line 15E 2027", [1, 2, 3, 4, 5], date(2027, 1, 1), valid_to, 0,
        [(minutes("07:15"), 80)], CID,
    )


def test_fr_net_04_schedule_for_a_whole_year_accepted():
    service, _, audit, _ = schedule_service()

    whole_year = year_draft(service, date(2027, 12, 31))
    # 366 service days, a leap year's timetable, is the longest window.
    longest = year_draft(service, date(2028, 1, 1))

    assert (whole_year["status"], whole_year["valid_to"]) == (DRAFT, "2027-12-31")
    assert longest["valid_to"] == "2028-01-01"
    assert len(audit.entries) == 2


def test_fr_net_04_window_over_366_days_rejected():
    service, outbox, audit, _ = schedule_service()

    with pytest.raises(InvalidSchedule):
        year_draft(service, date(2028, 1, 2))

    assert service.store.schedules == []
    assert (outbox.events, audit.entries) == ([], [])
