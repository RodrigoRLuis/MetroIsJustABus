"""Trip read endpoints without a database: validation, dependency failures and snapshot mapping
(NFR-COM-03, NFR-COM-05, NFR-DAT-03; TD-006, TD-014)."""

import base64
import json
import uuid
from datetime import date, datetime, timedelta, timezone

import psycopg
import pytest

from core import database
from core.app import create_app
from core.disruptions.model import Disruption
from core.network.model import ACTIVE, DEACTIVATED, LineStop
from core.schedules.planner import TripPlanner, window_end
from core.trip_window import TripWindow
from core.trips.api import decode_cursor, encode_cursor
from core.trips.model import Position, TripFilter
from core.trips.service import TripNotFound, TripService
from testsupport.clock import FixedClock
from testsupport.contracts import validate_response
from testsupport.schedules import (
    LINE,
    A,
    B,
    C,
    D,
    MemoryOutbox,
    MemoryWindowStore,
    memory_transaction,
    minutes,
)

# Nothing listens on port 1, so every connection attempt is refused at once.
UNREACHABLE = "postgresql://core_app:unused@127.0.0.1:1/core_db"
TRIP_PATH = "/api/v1/trips/{trip_id}"
LIST_PATH = "/api/v1/trips"


def client():
    return create_app(database_url=UNREACHABLE).test_client()


def test_nfr_com_05_core_database_unavailable_returns_503():
    for url, template in ((f"/api/v1/trips/{uuid.uuid4()}", TRIP_PATH), (LIST_PATH, LIST_PATH)):
        response = client().get(url, headers={"X-Correlation-Id": "correlation-503"})

        assert response.status_code == 503, url
        assert response.json["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
        assert response.json["error"]["correlation_id"] == "correlation-503"
        assert validate_response(template, "get", 503, response.json) == []


def test_nfr_com_05_core_database_connection_has_timeouts(monkeypatch):
    captured = {}

    def refuse(url, **kwargs):
        captured.update(kwargs)
        raise psycopg.OperationalError("refused")

    monkeypatch.setattr(database.psycopg, "connect", refuse)
    with pytest.raises(database.DependencyUnavailable):
        with database.connect("postgresql://unused"):
            pass

    assert captured["connect_timeout"] == database.CONNECT_TIMEOUT_SECONDS
    assert f"statement_timeout={database.STATEMENT_TIMEOUT_MS}" in captured["options"]
    assert database.STATEMENT_TIMEOUT_MS < 200  # consultation budget per attempt


@pytest.mark.parametrize(
    "trip_id",
    [
        "not-a-uuid",
        "123",
        "efbbde42c22946709171afb49d8643ef",
        "{efbbde42-c229-4670-9171-afb49d8643ef}",
    ],
)
def test_nfr_com_03_malformed_trip_id_returns_400(trip_id):
    # The database is unreachable: a 400 proves the input is validated before any database access.
    response = client().get(f"/api/v1/trips/{trip_id}")

    assert response.status_code == 400
    assert response.json["error"]["code"] == "VALIDATION_ERROR"
    assert validate_response(TRIP_PATH, "get", 400, response.json) == []


def forged_cursor(payload) -> str:
    return base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")


@pytest.mark.parametrize(
    "query",
    [
        {"cursor": "not-a-cursor"},
        {"cursor": forged_cursor({"v": 2, "u": "2026-10-01T00:00:00Z", "t": str(uuid.uuid4())})},
        {"cursor": forged_cursor({"v": 1, "u": "2026-10-01T00:00:00", "t": str(uuid.uuid4())})},
        {"cursor": forged_cursor({"v": 1, "u": "2026-10-01T00:00:00+00:00", "t": "x"})},
        {"service_day_from": "2026-02-30"},
        {"service_day_to": "24-10-2026"},
        {"service_day_from": "2026-10-25", "service_day_to": "2026-10-24"},
        {"updated_since": "2026-10-24T10:00:00"},
        {"updated_since": "yesterday"},
        {"line_id": "line-3"},
        {"limit": "0"},
        {"limit": "501"},
        {"limit": "ten"},
    ],
    ids=lambda query: "&".join(f"{key}={value[:20]}" for key, value in query.items()),
)
def test_nfr_com_03_invalid_cursor_or_date_returns_400(query):
    response = client().get(LIST_PATH, query_string=query)

    assert response.status_code == 400
    assert response.json["error"]["code"] == "VALIDATION_ERROR"
    assert validate_response(LIST_PATH, "get", 400, response.json) == []


def test_nfr_com_03_cursor_round_trip_keeps_position():
    position = Position(datetime(2026, 10, 1, 9, 0, 0, 123456, tzinfo=timezone.utc), uuid.uuid4())
    assert decode_cursor(encode_cursor(position)) == position


class FakeStore:
    def __init__(self, trips, stops):
        self.trips = trips
        self.stops = stops
        self.calls = []

    def find_trip(self, trip_id):
        return next((trip for trip in self.trips if trip["id"] == trip_id), None)

    def find_trips(self, filters, after, limit):
        self.calls.append((filters, after, limit))
        return self.trips[:limit]

    def stops_of(self, trip_ids):
        return {trip_id: self.stops.get(trip_id, []) for trip_id in trip_ids}


def trip_row(updated_at: datetime) -> dict:
    return {
        "id": uuid.uuid4(),
        "line_id": uuid.uuid4(),
        "schedule_id": uuid.uuid4(),
        "service_day": date(2026, 10, 24),
        "status": "scheduled",
        "capacity": 60,
        "updated_at": updated_at,
    }


def stop_row(sequence: int, local_minutes: int, at: datetime) -> dict:
    return {
        "sequence": sequence,
        "stop_id": uuid.uuid4(),
        "local_minutes": local_minutes,
        "scheduled_at": at,
        "expected_at": at,
        "not_served": False,
        "alternative_stop_id": None,
    }


def test_nfr_dat_03_snapshot_shows_local_time_past_midnight_and_utc_instants():
    trip = trip_row(datetime(2026, 10, 1, 9, 0, tzinfo=timezone.utc))
    lisbon_summer = timezone(timedelta(hours=1))  # WEST, as the database may return it
    stops = [
        stop_row(2, 24 * 60 + 35, datetime(2026, 10, 25, 0, 35, tzinfo=lisbon_summer)),
        stop_row(1, 23 * 60 + 50, datetime(2026, 10, 24, 22, 50, tzinfo=timezone.utc)),
    ]
    snapshot = TripService(FakeStore([trip], {trip["id"]: stops})).get_trip(trip["id"])

    assert snapshot["service_day"] == "2026-10-24"
    assert [stop["sequence"] for stop in snapshot["stops"]] == [1, 2]
    assert snapshot["stops"][1]["local_time"] == "24:35"
    assert snapshot["stops"][1]["scheduled_at"] == "2026-10-24T23:35:00Z"
    assert snapshot["updated_at"] == "2026-10-01T09:00:00Z"
    assert validate_response(TRIP_PATH, "get", 200, snapshot) == []


def test_nfr_com_03_unknown_trip_raises_trip_not_found():
    with pytest.raises(TripNotFound):
        TripService(FakeStore([], {})).get_trip(uuid.uuid4())


def test_nfr_com_03_list_returns_position_only_when_more_trips_exist():
    rows = [trip_row(datetime(2026, 10, 1, 9, minute, tzinfo=timezone.utc)) for minute in range(3)]
    store = FakeStore(rows, {})

    items, position = TripService(store).list_trips(TripFilter(), None, limit=2)
    assert [item["trip_id"] for item in items] == [str(rows[0]["id"]), str(rows[1]["id"])]
    assert position == Position(rows[1]["updated_at"], rows[1]["id"])
    assert store.calls[-1][2] == 3  # one extra row tells whether another page exists

    items, position = TripService(store).list_trips(TripFilter(), None, limit=3)
    assert len(items) == 3 and position is None


# Projected trips past the rolling window (FR-INF-05; TD-004, TD-005 of add-rolling-trip-generation)

# Thursday 2026-12-10, 12:00Z: the window ends on Wednesday 2026-12-16.
WINDOW_NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
EVERY_DAY = (1, 2, 3, 4, 5, 6, 7)
# Every 15 minutes from 05:00 to 19:45.
SIXTY_A_DAY = tuple(
    f"{(300 + 15 * run) // 60:02d}:{(300 + 15 * run) % 60:02d}" for run in range(60)
)
L7 = uuid.UUID(int=7)
RATO = B


def at(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def disruption(type, starts_at, ends_at, **fields) -> Disruption:
    values = {
        "disruption_id": uuid.uuid4(), "type": type, "description": "Road works",
        "starts_at": at(starts_at), "ends_at": at(ends_at), "resolved_at": None,
        "withdrawn_at": None, "delay_minutes": None, "delay_from_sequence": None,
        "line_ids": (LINE,), "stop_ids": (), "trip_ids": (), "updated_at": WINDOW_NOW,
        "trips_named": False, "created_at": WINDOW_NOW,
    }
    values.update(fields)
    return Disruption(**values)


class World:
    """Core's trips over in-memory planner stores, one per line: the stored list reads the stored
    trips, and the projection is the real planner (TD-004)."""

    def __init__(self, now=WINDOW_NOW):
        self.clock = FixedClock(now)
        self.lines = {LINE: MemoryWindowStore()}
        self.outbox = MemoryOutbox()
        self.projected_lines: list[uuid.UUID] = []

    # TripStore ---------------------------------------------------------------------------------

    def find_trips(self, filters, after, limit):
        rows = [
            {"id": trip.trip_id, "line_id": trip.line_id, "schedule_id": trip.schedule_id,
             "service_day": trip.service_day, "status": trip.status, "capacity": trip.capacity,
             "updated_at": store.updated[trip.trip_id]}
            for store in self.lines.values() for trip in store.trips.values()
            if (filters.line_id is None or trip.line_id == filters.line_id)
            and (filters.service_day_from is None or trip.service_day >= filters.service_day_from)
            and (filters.service_day_to is None or trip.service_day <= filters.service_day_to)
        ]
        rows.sort(key=lambda row: (row["updated_at"], row["id"]))
        if after is not None:
            rows = [row for row in rows if (row["updated_at"], row["id"]) > (after.updated_at,
                                                                             after.trip_id)]
        return rows[:limit]

    def stops_of(self, trip_ids):
        times = {k: v for store in self.lines.values() for k, v in store.times.items()}
        return {trip_id: times[trip_id] for trip_id in trip_ids}

    def projection_lines(self, line_id, stop_id):
        return sorted(
            key for key, store in self.lines.items()
            if store.status == ACTIVE and line_id in (None, key)
            and (stop_id is None or stop_id in {stop.stop_id for stop in store.stops})
        )

    # TripProjection ----------------------------------------------------------------------------

    def window_end(self, now):
        return window_end(now)

    def project(self, line_id, first, last, now):
        self.projected_lines.append(line_id)
        return TripPlanner(self.lines[line_id], MemoryOutbox()).project(line_id, first, last, now)

    # Helpers -----------------------------------------------------------------------------------

    def service(self) -> TripService:
        return TripService(self, self.clock, projection=self)

    def run_window(self) -> None:
        """The trip-window task's pass at the clock's time, over the line LINE."""
        task = TripWindow(memory_transaction(self.lines[LINE], self.outbox), self.clock)
        while task.run_once(self.clock()):
            pass

    def page(self, limit=500, after=None, **filters):
        return self.service().list_trips(TripFilter(**filters), after, limit)


def line_trips(world, valid_from=date(2026, 12, 10), valid_to=date(2027, 1, 31),
               departures=("07:15", "23:30"), priority=0, days_of_week=EVERY_DAY, line=LINE):
    return world.lines[line].publish(priority, valid_from, valid_to, departures=departures,
                                     days_of_week=days_of_week)


def projected(items) -> list[dict]:
    return [item for item in items if item.get("projected")]


def valid_page(items, position) -> bool:
    body = {"items": items, "next_cursor": encode_cursor(position) if position else None}
    return validate_response(LIST_PATH, "get", 200, body) == []


def test_fr_inf_05_projected_trips_after_the_window():
    world = World()
    schedule = line_trips(world, departures=SIXTY_A_DAY)
    world.run_window()

    items, position = world.page(
        line_id=LINE, service_day_from=date(2026, 12, 15), service_day_to=date(2026, 12, 18),
        include_projected=True,
    )

    stored = [item for item in items if "trip_id" in item]
    assert {item["service_day"] for item in stored} == {"2026-12-15", "2026-12-16"}
    assert len(stored) == 120
    later = projected(items)
    assert items == stored + later  # the stored trips first
    assert [item["service_day"] for item in later] == ["2026-12-17"] * 60 + ["2026-12-18"] * 60
    for item in later:
        assert set(item) == {"projected", "line_id", "schedule_id", "schedule_trip_id",
                             "service_day", "status", "capacity", "stops"}
        assert (item["schedule_id"], item["status"], item["capacity"]) == (
            str(schedule.schedule_id), "scheduled", 80
        )
    templates = {str(trip.schedule_trip_id): trip for trip in schedule.trips}
    first = later[0]
    assert templates[first["schedule_trip_id"]].departure_minutes == minutes("05:00")
    assert [stop["scheduled_at"] for stop in first["stops"]] == [
        "2026-12-17T05:00:00Z", "2026-12-17T05:40:00Z", "2026-12-17T06:15:00Z"
    ]
    assert position is None
    assert valid_page(items, position)


def test_nfr_com_08_list_unchanged_without_include_projected():
    world = World()
    line_trips(world, departures=SIXTY_A_DAY)
    world.run_window()
    filters = {"line_id": LINE, "service_day_from": date(2026, 12, 15),
               "service_day_to": date(2026, 12, 18)}

    items, position = world.page(**filters)

    assert len(items) == 120 and projected(items) == []
    assert {item["service_day"] for item in items} == {"2026-12-15", "2026-12-16"}
    assert world.projected_lines == []
    assert valid_page(items, position)


def day_items(world, day: date, **filters) -> list[dict]:
    items, _ = world.page(service_day_from=day, service_day_to=day, include_projected=True,
                          **filters)
    return items


def test_fr_dis_04_projected_trip_inside_cancellation():
    world = World()
    line_trips(world)
    world.lines[LINE].disruptions.append(
        disruption("cancellation", "2026-12-24T00:00:00Z", "2026-12-25T00:00:00Z")
    )

    items = day_items(world, date(2026, 12, 24), line_id=LINE)

    assert [item["status"] for item in items] == ["cancelled", "cancelled"]
    assert [item["status"] for item in day_items(world, date(2026, 12, 25))] == [
        "scheduled", "scheduled"
    ]


def test_fr_dis_05_projected_trip_inside_diversion():
    world = World()
    line_trips(world)
    world.lines[LINE].disruptions.append(disruption(
        "diversion", "2026-12-22T00:00:00Z", "2026-12-23T00:00:00Z", stop_ids=(B,),
        alternatives=((B, D),),
    ))

    early, late = day_items(world, date(2026, 12, 22), line_id=LINE)

    # The 07:15 run is at B at 07:55, inside the diversion.
    assert early["status"] == "scheduled"
    assert [(stop["not_served"], stop["alternative_stop_id"]) for stop in early["stops"]] == [
        (False, None), (True, str(D)), (False, None)
    ]
    # The 23:30 run reaches B at 00:10 on 2026-12-23, after the diversion's end.
    assert not any(stop["not_served"] for stop in late["stops"])


def test_nfr_dat_03_projected_trip_across_dst_and_past_midnight():
    world = World(now=datetime(2027, 3, 10, 12, 0, tzinfo=timezone.utc))
    world.lines[LINE].stops = [LineStop(A, 0), LineStop(B, 45), LineStop(C, 120)]
    line_trips(world, valid_from=date(2027, 3, 1), valid_to=date(2027, 4, 30),
               departures=("00:30", "23:30"), days_of_week=(7,))

    items = day_items(world, date(2027, 3, 28), line_id=LINE)

    early, late = items
    assert [stop["scheduled_at"] for stop in early["stops"]] == [
        "2027-03-28T00:30:00Z", "2027-03-28T01:00:00Z", "2027-03-28T01:30:00Z"
    ]
    assert late["service_day"] == "2027-03-28"
    assert [stop["local_time"] for stop in late["stops"]] == ["23:30", "24:15", "25:30"]
    assert [stop["scheduled_at"] for stop in late["stops"]] == [
        "2027-03-28T22:30:00Z", "2027-03-28T23:15:00Z", "2027-03-29T00:30:00Z"
    ]


def test_fr_inf_05_override_after_the_window_projected():
    world = World()
    line_trips(world)
    holiday = line_trips(world, valid_from=date(2027, 1, 20), valid_to=date(2027, 1, 20),
                         departures=("10:00",), priority=1)

    items = day_items(world, date(2027, 1, 20), line_id=LINE)

    assert [(item["schedule_id"], item["stops"][0]["local_time"]) for item in items] == [
        (str(holiday.schedule_id), "10:00")
    ]
    assert len(day_items(world, date(2027, 1, 21), line_id=LINE)) == 2


def comparable(item: dict) -> tuple:
    return (item["schedule_trip_id"], item["status"], item["capacity"], item["stops"])


def test_fr_inf_05_projection_matches_what_the_window_later_generates():
    world = World()
    line_trips(world)
    store = world.lines[LINE]
    store.disruptions += [
        disruption("diversion", "2026-12-20T06:00:00Z", "2026-12-20T08:00:00Z", stop_ids=(B,),
                   alternatives=((B, D),)),
        disruption("cancellation", "2026-12-20T23:00:00Z", "2026-12-21T00:00:00Z"),
    ]
    day = date(2026, 12, 20)
    before = sorted(comparable(item) for item in day_items(world, day, line_id=LINE))
    # The 07:15 run is diverted at B, the 23:30 run cancelled.
    assert sorted(status for _, status, _, _ in before) == ["cancelled", "scheduled"]
    assert any(stop["not_served"] for _, _, _, stops in before for stop in stops)

    # 2026-12-14 00:30Z: the window now reaches 2026-12-20, and the task generates it.
    world.clock.now = datetime(2026, 12, 14, 0, 30, tzinfo=timezone.utc)
    world.run_window()

    generated = [item for item in day_items(world, day, line_id=LINE) if "trip_id" in item]
    after = sorted(
        (str(store.trips[uuid.UUID(item["trip_id"])].schedule_trip_id), item["status"],
         item["capacity"], item["stops"])
        for item in generated
    )
    assert after == before
    assert projected(day_items(world, day, line_id=LINE)) == []


def test_fr_inf_05_no_projection_without_winning_schedule_or_on_deactivated_line():
    world = World()
    line_trips(world, valid_to=date(2026, 12, 31), days_of_week=(1, 2, 3, 4, 5))

    # Saturday, and a day after every schedule's end.
    assert day_items(world, date(2026, 12, 19), line_id=LINE) == []
    assert day_items(world, date(2027, 1, 4), line_id=LINE) == []
    assert len(day_items(world, date(2026, 12, 21), line_id=LINE)) == 2

    world.lines[LINE].status = DEACTIVATED
    assert day_items(world, date(2026, 12, 21), line_id=LINE) == []
    # The planner itself projects nothing for a deactivated line, whoever asks.
    planner = TripPlanner(world.lines[LINE], MemoryOutbox())
    assert list(planner.project(LINE, date(2026, 12, 21), date(2026, 12, 31), WINDOW_NOW)) == []


def test_fr_inf_05_projected_trips_at_a_stop():
    world = World()
    world.lines[L7] = MemoryWindowStore()
    world.lines[L7].stops = [LineStop(D, 0), LineStop(RATO, 10)]
    line_trips(world)
    line_trips(world, departures=("08:00",), line=L7)
    world.lines[uuid.UUID(int=9)] = MemoryWindowStore()
    world.lines[uuid.UUID(int=9)].stops = [LineStop(A, 0), LineStop(C, 30)]
    line_trips(world, line=uuid.UUID(int=9))

    items = day_items(world, date(2026, 12, 22), stop_id=RATO)

    assert sorted((item["line_id"], item["stops"][0]["local_time"]) for item in items) == sorted([
        (str(LINE), "07:15"), (str(L7), "08:00"), (str(LINE), "23:30")
    ])
    for item in items:
        assert str(RATO) in {stop["stop_id"] for stop in item["stops"]}
    # Ordered by departure from the first stop, then line.
    assert [item["stops"][0]["local_time"] for item in items] == ["07:15", "08:00", "23:30"]


def every_page(world, limit, **filters) -> tuple[list[dict], list[int]]:
    items, sizes, after = [], [], None
    while True:
        page, position = world.page(limit=limit, after=after, **filters)
        assert valid_page(page, position)
        items += page
        sizes.append(len(page))
        if position is None:
            return items, sizes
        # Through the opaque cursor, as a client would.
        after = decode_cursor(encode_cursor(position))


def identity(item: dict) -> tuple:
    return (item.get("trip_id"), item["service_day"], item.get("schedule_trip_id"),
            item["line_id"])


def test_fr_inf_05_projected_paging_yields_each_trip_once():
    world = World()
    world.lines[L7] = MemoryWindowStore()
    world.lines[L7].stops = [LineStop(D, 0), LineStop(B, 10)]
    line_trips(world, departures=SIXTY_A_DAY[:20])
    line_trips(world, departures=SIXTY_A_DAY[::7], line=L7)
    world.run_window()
    filters = {"service_day_from": date(2026, 12, 14), "service_day_to": date(2026, 12, 24),
               "include_projected": True}
    whole, _ = world.page(limit=500, **filters)
    # The task ran for LINE only: L7's days within the window are projected too (TD-004).
    assert len(whole) == 3 * 20 + 3 * 9 + 8 * (20 + 9)

    for limit in (50, 60, 7):
        items, sizes = every_page(world, limit, **filters)
        assert max(sizes) <= limit
        assert [identity(item) for item in items] == [identity(item) for item in whole], limit
        assert len({identity(item) for item in items}) == len(items)

    # A page that ends exactly on the last stored trip continues with the first projected one.
    items, position = world.page(limit=60, **filters)
    assert projected(items) == [] and position.departure_minutes == -1
    following, _ = world.page(limit=1, after=decode_cursor(encode_cursor(position)), **filters)
    assert following == [whole[60]]


@pytest.mark.parametrize(
    "query",
    [
        {"include_projected": "true"},
        {"include_projected": "true", "service_day_from": "2026-12-20"},
        {"include_projected": "true", "service_day_to": "2026-12-20",
         "updated_since": "2026-12-10T10:00:00Z"},
        {"include_projected": "yes", "service_day_to": "2026-12-20"},
        {"include_projected": "True", "service_day_to": "2026-12-20"},
        {"service_day_to": "2026-12-20", "cursor": forged_cursor(
            {"v": 2, "d": "2026-12-20", "m": 300, "l": str(LINE), "s": str(A)})},
        {"include_projected": "true", "service_day_to": "2026-12-20", "cursor": forged_cursor(
            {"v": 2, "d": "2026-12-20", "m": -2, "l": str(LINE), "s": str(A)})},
        {"include_projected": "true", "service_day_to": "2026-12-20", "cursor": forged_cursor(
            {"v": 2, "d": "2026-12-20", "m": 300, "l": "line-3", "s": str(A)})},
    ],
    ids=["no-service-day-to", "only-from", "with-updated-since", "yes", "True",
         "v2-cursor-without-projection", "v2-negative-minutes", "v2-bad-line"],
)
def test_fr_inf_05_include_projected_requires_service_day_to_and_no_updated_since(query):
    # The database is unreachable: a 400 proves the input is validated before any database access.
    response = client().get(LIST_PATH, query_string=query)

    assert response.status_code == 400
    assert response.json["error"]["code"] == "VALIDATION_ERROR"
    assert validate_response(LIST_PATH, "get", 400, response.json) == []
    # Accepted with service_day_to and without updated_since: the request reaches the database.
    accepted = client().get(LIST_PATH, query_string={
        "include_projected": "false", "service_day_to": "2026-12-20"
    })
    assert accepted.status_code == 503


def test_fr_inf_05_narrowed_disruptions_give_the_same_projected_trip():
    """The projection hands effects.apply only the disruptions whose window holds a stop time of
    the trip (`spanning`); at the window's edges the result is the one the full list gives."""
    from core.disruptions import effects
    from core.schedules.model import SCHEDULED, PlannedTrip
    from core.schedules.planner import UNSTORED_TRIP_ID, spanning
    from core.trips.timing import stop_times

    stops = [LineStop(A, 0), LineStop(B, 40), LineStop(C, 75)]
    times = stop_times(date(2026, 12, 22), minutes("07:15"), stops)  # 07:15, 07:55, 08:30Z
    trip = PlannedTrip(UNSTORED_TRIP_ID, LINE, uuid.uuid4(), uuid.uuid4(), date(2026, 12, 22),
                       SCHEDULED, 80, minutes("07:15"), times[0].expected_at)
    edges = ["2026-12-22T07:15:00Z", "2026-12-22T07:55:00Z", "2026-12-22T08:30:00Z",
             "2026-12-22T07:14:00Z", "2026-12-22T08:31:00Z"]
    cases = [
        disruption(kind, start, end, stop_ids=(stop,), alternatives=((stop, D),))
        for kind in ("cancellation", "diversion") for stop in (A, B, C)
        for start in edges for end in edges if start < end
    ]
    for case in cases:
        full = effects.apply(trip, times, None, [case], WINDOW_NOW)
        narrowed = effects.apply(trip, times, None, spanning([case], times), WINDOW_NOW)
        assert (narrowed.status, narrowed.stops) == (full.status, full.stops), case


# Days the window has entered but not stored yet (review of PR #168; TD-004, TD-005)


def test_fr_inf_05_day_entered_window_projected_until_generated():
    # The task last ran at 2026-12-09T23:10Z, when the window ended on 2026-12-15.
    world = World(now=datetime(2026, 12, 9, 23, 10, tzinfo=timezone.utc))
    line_trips(world, valid_from=date(2026, 12, 1), departures=SIXTY_A_DAY)
    world.run_window()
    # 00:20Z on 2026-12-10: 2026-12-16 has entered the window, and the next run has not come.
    world.clock.now = datetime(2026, 12, 10, 0, 20, tzinfo=timezone.utc)
    day = date(2026, 12, 16)
    assert window_end(world.clock()) == day
    filters = {"line_id": LINE, "service_day_from": day, "service_day_to": day,
               "include_projected": True}

    items, position = world.page(**filters)

    assert len(items) == 60 and projected(items) == items
    assert {item["service_day"] for item in items} == {"2026-12-16"}
    assert valid_page(items, position)

    world.run_window()
    items, position = world.page(**filters)

    assert len(items) == 60 and projected(items) == []
    assert valid_page(items, position)


def test_fr_inf_05_worker_down_days_projected():
    # The worker stops at 2026-12-10T10:00Z, after storing the trips up to 2026-12-16.
    world = World(now=datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc))
    line_trips(world)
    world.run_window()
    world.clock.now = datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc)
    store = world.lines[LINE]
    store.trip_key_reads.clear()

    items, position = world.page(
        line_id=LINE, service_day_from=date(2026, 12, 12), service_day_to=date(2026, 12, 20),
        include_projected=True,
    )

    stored = [item for item in items if "trip_id" in item]
    later = projected(items)
    assert items == stored + later
    assert sorted(item["service_day"] for item in stored) == [
        f"2026-12-{day}" for day in range(12, 17) for _ in range(2)
    ]
    assert [item["service_day"] for item in later] == [
        f"2026-12-{day}" for day in range(17, 21) for _ in range(2)
    ]
    # Stored trips' keys are read once, for the requested days within the window only.
    assert store.trip_key_reads == [(date(2026, 12, 12), date(2026, 12, 18))]
    assert valid_page(items, position)


def test_fr_inf_05_departed_run_of_ungenerated_today_not_projected():
    # The worker stopped after storing the trips up to 2026-12-16; today 2026-12-17 was never
    # generated.
    world = World(now=datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc))
    line_trips(world, departures=("08:00", "18:00"))
    world.run_window()
    world.clock.now = datetime(2026, 12, 17, 13, 0, tzinfo=timezone.utc)
    day = date(2026, 12, 17)

    items = day_items(world, day, line_id=LINE)

    assert [(item.get("projected"), item["stops"][0]["local_time"]) for item in items] == [
        (True, "18:00")
    ]
    # The task, once back, generates exactly what was projected: never the departed run.
    world.run_window()
    items = day_items(world, day, line_id=LINE)
    assert [("trip_id" in item, item["stops"][0]["local_time"]) for item in items] == [
        (True, "18:00")
    ]


class RunsBetweenReads(World):
    """The trip-window task commits once, after a response's stored part is read and before its
    projected part is."""

    def __init__(self, now):
        super().__init__(now)
        self.pending_run = False

    def project(self, line_id, first, last, now):
        if self.pending_run:
            self.pending_run = False
            self.run_window()
        return super().project(line_id, first, last, now)


def listed_both_ways(world, items) -> set:
    trips = world.lines[LINE].trips
    stored = {
        (str(trips[uuid.UUID(item["trip_id"])].schedule_trip_id), item["service_day"])
        for item in items if "trip_id" in item
    }
    return stored & {(item["schedule_trip_id"], item["service_day"]) for item in projected(items)}


def test_fr_inf_05_response_never_lists_a_trip_stored_and_projected():
    world = RunsBetweenReads(now=datetime(2026, 12, 9, 23, 10, tzinfo=timezone.utc))
    line_trips(world, valid_from=date(2026, 12, 1), departures=SIXTY_A_DAY)
    world.run_window()
    world.clock.now = datetime(2026, 12, 10, 0, 20, tzinfo=timezone.utc)
    filters = {"line_id": LINE, "service_day_from": date(2026, 12, 15),
               "service_day_to": date(2026, 12, 17), "include_projected": True}
    # Without a run in between: 2026-12-15 stored, 2026-12-16 and 2026-12-17 projected.
    items, _ = world.page(**filters)
    assert len(items) == 3 * 60 and len(projected(items)) == 2 * 60
    assert listed_both_ways(world, items) == set()

    # The task stores 2026-12-16 while a client pages: after the stored pages of 2026-12-15 and
    # before the first projected page.
    world.pending_run = True
    items, sizes = every_page(world, 50, **filters)

    assert max(sizes) <= 50 and world.pending_run is False
    assert listed_both_ways(world, items) == set()
    assert len({identity(item) for item in items}) == len(items)
    # 2026-12-16 is missing from these pages, and the next request lists it as stored trips.
    assert sorted({item["service_day"] for item in items}) == ["2026-12-15", "2026-12-17"]
    items, _ = world.page(**filters)
    assert [len(items), len(projected(items))] == [3 * 60, 60]
    assert {item["service_day"] for item in projected(items)} == {"2026-12-17"}
    assert listed_both_ways(world, items) == set()
