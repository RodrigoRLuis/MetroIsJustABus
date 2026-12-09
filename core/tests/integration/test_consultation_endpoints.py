"""Passenger consultation reads against a real, migrated core database (FR-INF-01..09, NFR-DAT-03,
NFR-PRF-01; TD-001 to TD-008 of add-passenger-consultation). Every request is anonymous unless a
test says otherwise, and every 200 body is checked against core-v1.yaml."""

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

from core.app import create_app
from testsupport.clock import FixedClock
from testsupport.contracts import validate_response
from testsupport.core_api import CORRELATION_ID, assert_error
from testsupport.core_seed import (
    deactivate,
    insert_disruption,
    insert_line,
    insert_schedule,
    insert_schedule_trip,
    insert_stop,
    instant,
    seed_trip,
)

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 7, 8, 0, tzinfo=timezone.utc)
LINES = "/api/v1/lines"
STOPS = "/api/v1/stops"
LINE = "/api/v1/lines/{line_id}"
STOP = "/api/v1/stops/{stop_id}"
DISRUPTIONS = "/api/v1/disruptions"
TIMETABLE = "/api/v1/lines/{line_id}/timetable"
DEPARTURES = "/api/v1/stops/{stop_id}/departures"
TRACED = {"X-Correlation-Id": CORRELATION_ID}


@pytest.fixture
def core_db(database_factory):
    return database_factory("core")


@pytest.fixture
def clock():
    return FixedClock(NOW)


@pytest.fixture
def app(core_db, clock):
    # The app connects with the application role, as in the deployed topology.
    return create_app(database_url=core_db.app_url, clock=clock)


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def seed(core_db):
    with core_db.connect_owner(autocommit=True) as connection:
        yield connection


def read(client, template: str, status: int = 200, query: dict | None = None, **ids) -> dict:
    """GET a public read and check its status; a 200 body must match the contract."""
    response = client.get(template.format(**ids), query_string=query or {}, headers=TRACED)
    assert response.status_code == status, response.get_data(as_text=True)
    if status == 200:
        assert validate_response(template, "get", 200, response.json) == []
    return response.json


def assert_traced_error(response, status: int, code: str) -> None:
    assert_error(response, status, code)
    assert response.json["error"]["correlation_id"] == CORRELATION_ID


# Lines and stops (FR-INF-01..03, FR-INF-09; TD-002) -------------------------------------------


def network(seed) -> dict[str, str]:
    """Lines 3, 15E and 28 active and 12 deactivated; ids by code and by stop name."""
    stops = {name: insert_stop(seed, name) for name in ("Cais do Sodré", "Santos", "Belém")}
    ids = dict(stops)
    sequence = list(stops.values())
    for code in ("3", "15E", "28", "12"):
        ids[code] = insert_line(seed, sequence, code=code)
    deactivate(seed, "lines", ids["12"])
    return ids


def test_fr_inf_01_lines_listed_without_account(client, seed):
    network(seed)

    response = client.get(LINES)

    assert response.status_code == 200
    assert [line["code"] for line in response.json["items"]] == ["15E", "28", "3"]
    assert validate_response(LINES, "get", 200, response.json) == []


def test_fr_inf_09_token_on_public_read_ignored(app, client, seed, clock):
    network(seed)
    anonymous = client.get(LINES).json
    expired = app.extensions["core.token_issuer"].issue(
        uuid.uuid4(), "passenger", clock() - timedelta(hours=2)
    )

    for value in (f"Bearer {expired}", "Bearer not.a.token", "Basic abc"):
        response = client.get(LINES, headers={"Authorization": value})
        assert response.status_code == 200, value
        assert response.json == anonymous


def test_fr_inf_02_line_stops_in_sequence(client, seed):
    stops = [insert_stop(seed, name) for name in ("Cais do Sodré", "Santos", "Belém")]
    line_id = insert_line(seed, stops, code="15E", travel_minutes=[0, 4, 11])

    line = read(client, LINE, line_id=line_id)

    assert (line["line_id"], line["code"], line["status"]) == (line_id, "15E", "active")
    assert line["stops"] == [
        {"sequence": 1, "stop_id": stops[0], "travel_minutes": 0},
        {"sequence": 2, "stop_id": stops[1], "travel_minutes": 4},
        {"sequence": 3, "stop_id": stops[2], "travel_minutes": 11},
    ]


def test_fr_inf_02_deactivated_line_readable_not_listed(client, seed):
    ids = network(seed)

    line = read(client, LINE, line_id=ids["12"])

    assert (line["code"], line["status"]) == ("12", "deactivated")
    assert [stop["stop_id"] for stop in line["stops"]] == [
        ids["Cais do Sodré"], ids["Santos"], ids["Belém"]
    ]
    assert "12" not in [item["code"] for item in read(client, LINES)["items"]]


def test_fr_inf_02_unknown_or_malformed_line(client):
    unknown = client.get(LINE.format(line_id=uuid.uuid4()), headers=TRACED)
    malformed = client.get(LINE.format(line_id="abc"), headers=TRACED)

    assert_traced_error(unknown, 404, "LINE_NOT_FOUND")
    assert_traced_error(malformed, 400, "VALIDATION_ERROR")


def test_fr_inf_03_stops_searched_by_name(client, seed):
    for name in ("Cais do Sodré", "Cais do Ginjal", "Santos", "Cais Velho"):
        stop_id = insert_stop(seed, name)
    deactivate(seed, "stops", stop_id)  # Cais Velho

    found = read(client, STOPS, query={"name": "CAIS"})["items"]
    every = read(client, STOPS)["items"]

    assert [stop["name"] for stop in found] == ["Cais do Ginjal", "Cais do Sodré"]
    assert [stop["name"] for stop in every] == ["Cais do Ginjal", "Cais do Sodré", "Santos"]
    assert {stop["status"] for stop in every} == {"active"}


def test_fr_inf_03_search_text_matched_literally(client, seed):
    for name in ("50% Praça", "Rua_Nova", "Barra\\Sul", "Rossio"):
        insert_stop(seed, name)

    def names(text: str) -> list[str]:
        return [stop["name"] for stop in read(client, STOPS, query={"name": text})["items"]]

    assert names("%") == ["50% Praça"]
    assert names("_") == ["Rua_Nova"]
    assert names("\\") == ["Barra\\Sul"]
    assert names("a_n") == ["Rua_Nova"]
    assert names("Rossio%") == []


def test_fr_inf_03_rejected_search_text(client, seed):
    insert_stop(seed, "Santos")

    for text in ("", "x" * 201):
        response = client.get(STOPS, query_string={"name": text}, headers=TRACED)
        assert_traced_error(response, 400, "VALIDATION_ERROR")
    assert len(read(client, STOPS, query={"name": "x" * 200})["items"]) == 0


def test_fr_inf_03_stop_lists_active_lines(client, seed):
    ids = network(seed)  # 28 also serves the stop; 12 is deactivated

    stop = read(client, STOP, stop_id=ids["Santos"])

    assert stop["stop_id"] == ids["Santos"] and stop["status"] == "active"
    assert stop["line_ids"] == [ids["15E"], ids["28"], ids["3"]]


def test_fr_inf_03_deactivated_stop_readable(client, seed):
    stop_id = insert_stop(seed, "Cais Velho")
    deactivate(seed, "stops", stop_id)

    stop = read(client, STOP, stop_id=stop_id)

    assert (stop["name"], stop["status"], stop["line_ids"]) == ("Cais Velho", "deactivated", [])
    assert read(client, STOPS)["items"] == []


def test_fr_inf_03_unknown_or_malformed_stop(client):
    unknown = client.get(STOP.format(stop_id=uuid.uuid4()), headers=TRACED)
    malformed = client.get(STOP.format(stop_id="abc"), headers=TRACED)

    assert_traced_error(unknown, 404, "STOP_NOT_FOUND")
    assert_traced_error(malformed, 400, "VALIDATION_ERROR")


# Disruptions (FR-INF-07, FR-INF-08; TD-005, TD-006) ------------------------------------------


def listed(client, **query) -> list[str]:
    return [item["disruption_id"] for item in read(client, DISRUPTIONS, query=query)["items"]]


def lines_3_and_15e(seed) -> dict[str, str]:
    """Line 3 serves Cais do Sodré and Santos; line 15E serves Santos and Belém."""
    ids = {name: insert_stop(seed, name) for name in ("Cais do Sodré", "Santos", "Belém")}
    ids["3"] = insert_line(seed, [ids["Cais do Sodré"], ids["Santos"]], code="3")
    ids["15E"] = insert_line(seed, [ids["Santos"], ids["Belém"]], code="15E")
    return ids


def test_fr_inf_08_only_active_and_planned_listed(client, seed):
    ids = lines_3_and_15e(seed)
    lines = [ids["15E"], ids["3"]]
    planned = insert_disruption(
        seed, "cancellation", "Line 3 stops at 10:00.", "2026-12-07T10:00:00Z", line_ids=lines
    )
    active = insert_disruption(
        seed, "delay", "Line 3 runs late.", "2026-12-07T07:00:00Z", line_ids=[ids["3"]]
    )
    insert_disruption(seed, "cancellation", "Resolved.", "2026-12-07T06:00:00Z",
                      resolved_at="2026-12-07T07:45:00Z", line_ids=[ids["3"]])
    insert_disruption(seed, "cancellation", "Withdrawn.", "2026-12-07T09:00:00Z",
                      withdrawn_at="2026-12-07T07:50:00Z", line_ids=[ids["3"]])
    insert_disruption(seed, "cancellation", "Window ended.", "2026-12-07T06:00:00Z",
                      ends_at="2026-12-07T07:30:00Z", line_ids=[ids["3"]])

    response = client.get(DISRUPTIONS)

    assert response.status_code == 200
    assert validate_response(DISRUPTIONS, "get", 200, response.json) == []
    items = response.json["items"]
    assert [(item["disruption_id"], item["status"]) for item in items] == [
        (active, "active"), (planned, "planned"),
    ]
    assert items[0]["delay_minutes"] == 5 and items[1]["delay_minutes"] is None
    assert items[1]["line_ids"] == sorted(lines)


def test_fr_inf_08_filtered_by_line(client, seed):
    ids = lines_3_and_15e(seed)
    both = insert_disruption(seed, "cancellation", "Lines 3 and 15E.", "2026-12-07T07:00:00Z",
                             line_ids=[ids["3"], ids["15E"]])
    insert_disruption(seed, "cancellation", "Line 15E.", "2026-12-07T07:00:00Z",
                      line_ids=[ids["15E"]])

    assert listed(client, line_id=ids["3"]) == [both]
    assert len(listed(client, line_id=ids["15E"])) == 2


def test_fr_inf_08_diversion_reaches_only_named_stops(client, seed):
    ids = lines_3_and_15e(seed)
    diversion = insert_disruption(
        seed, "diversion", "Santos is not served.", "2026-12-07T07:00:00Z",
        line_ids=[ids["3"]], stops=[(ids["Santos"], ids["Belém"])],
    )

    assert listed(client, stop_id=ids["Santos"]) == [diversion]
    assert listed(client, stop_id=ids["Cais do Sodré"]) == []
    # The alternative stop is not a stop the diversion names as affected.
    assert listed(client, stop_id=ids["Belém"]) == []


def test_fr_inf_08_line_wide_disruption_reaches_every_stop(client, seed):
    ids = lines_3_and_15e(seed)
    cancellation = insert_disruption(
        seed, "cancellation", "Line 3 does not run.", "2026-12-07T07:00:00Z", line_ids=[ids["3"]]
    )

    assert listed(client, stop_id=ids["Cais do Sodré"]) == [cancellation]
    assert listed(client, stop_id=ids["Santos"]) == [cancellation]


def test_fr_inf_08_line_wide_disruption_of_other_line_not_listed(client, seed):
    ids = lines_3_and_15e(seed)
    insert_disruption(
        seed, "cancellation", "Line 15E does not run.", "2026-12-07T07:00:00Z",
        line_ids=[ids["15E"]],
    )
    old_line = insert_line(seed, [ids["Cais do Sodré"], ids["Belém"]], code="12")
    insert_disruption(
        seed, "cancellation", "Line 12 does not run.", "2026-12-07T07:00:00Z",
        line_ids=[old_line],
    )
    deactivate(seed, "lines", old_line)

    # Cais do Sodré is served by line 3 and by line 12, which no longer runs.
    assert listed(client, stop_id=ids["Cais do Sodré"]) == []
    assert listed(client, line_id=old_line) != []


def test_fr_inf_08_filtered_by_line_and_stop(client, seed):
    ids = lines_3_and_15e(seed)

    def diversion(line: str, stop: str, starts_at: str) -> str:
        return insert_disruption(seed, "diversion", f"{stop} not served.", starts_at,
                                 line_ids=[ids[line]], stops=[(ids[stop], None)])

    at_santos = diversion("3", "Santos", "2026-12-07T07:00:00Z")
    diversion("3", "Cais do Sodré", "2026-12-07T07:00:00Z")
    diversion("15E", "Santos", "2026-12-07T07:00:00Z")
    line_wide = insert_disruption(seed, "cancellation", "Line 3 does not run.",
                                  "2026-12-07T09:00:00Z", line_ids=[ids["3"]])

    assert listed(client, line_id=ids["3"], stop_id=ids["Santos"]) == [at_santos, line_wide]


def test_fr_inf_08_unknown_or_malformed_filter(client, seed):
    ids = lines_3_and_15e(seed)
    insert_disruption(seed, "cancellation", "Line 3.", "2026-12-07T07:00:00Z", line_ids=[ids["3"]])

    for name in ("line_id", "stop_id"):
        assert listed(client, **{name: str(uuid.uuid4())}) == [], name
        response = client.get(DISRUPTIONS, query_string={name: "abc"}, headers=TRACED)
        assert_traced_error(response, 400, "VALIDATION_ERROR")


# Timetable notices (FR-INF-07, NFR-DAT-03; TD-004) -------------------------------------------


def two_stop_line(seed, code: str = "3", travel_minutes: list[int] | None = None) -> str:
    stops = [insert_stop(seed, f"{code} first"), insert_stop(seed, f"{code} last")]
    return insert_line(seed, stops, code=code, travel_minutes=travel_minutes or [0, 45])


def notices(client, line_id: str, day: str) -> list[dict]:
    return read(client, TIMETABLE, query={"date": day}, line_id=line_id)["notices"]


def notice_ids(client, line_id: str, day: str) -> list[str]:
    return [item["disruption_id"] for item in notices(client, line_id, day)]


def test_fr_inf_07_notice_during_day(client, seed):
    line_id = two_stop_line(seed)
    during = insert_disruption(seed, "cancellation", "No service today.", "2026-12-07T06:00:00Z",
                               ends_at="2026-12-07T20:00:00Z", line_ids=[line_id])

    assert notice_ids(client, line_id, "2026-12-07") == [during]
    assert notice_ids(client, line_id, "2026-12-06") == []
    assert notice_ids(client, line_id, "2026-12-08") == []
    assert notices(client, line_id, "2026-12-07")[0]["status"] == "active"


def test_fr_inf_07_notice_through_trip_past_midnight(client, seed):
    line_id = two_stop_line(seed)
    trip = seed_trip(seed, service_day=date(2026, 12, 7), line_id=line_id, stop_times=[
        ("23:50", "2026-12-07T23:50:00Z"), ("24:35", "2026-12-08T00:35:00Z"),
    ])
    cancellation = insert_disruption(
        seed, "cancellation", "The 23:50 does not run.", "2026-12-08T00:30:00Z",
        ends_at="2026-12-08T01:00:00Z", line_ids=[line_id], trip_ids=[trip.trip_id],
    )

    assert notice_ids(client, line_id, "2026-12-07") == [cancellation]
    assert notice_ids(client, line_id, "2026-12-08") == [cancellation]
    assert notice_ids(client, line_id, "2026-12-06") == []


def test_fr_inf_07_next_day_disruption_not_notice(client, seed):
    line_id = two_stop_line(seed)
    next_day_trip = seed_trip(seed, service_day=date(2026, 12, 8), line_id=line_id, stop_times=[
        ("06:10", "2026-12-08T06:10:00Z"), ("06:55", "2026-12-08T06:55:00Z"),
    ])
    next_day = insert_disruption(seed, "cancellation", "Tomorrow's 06:10.", "2026-12-08T06:00:00Z",
                                 line_ids=[line_id], trip_ids=[next_day_trip.trip_id])

    assert notice_ids(client, line_id, "2026-12-07") == []
    assert notice_ids(client, line_id, "2026-12-08") == [next_day]


def test_nfr_dat_03_notice_day_bounds_on_dst_days(client, seed):
    line_id = two_stop_line(seed)
    autumn = insert_disruption(seed, "cancellation", "Late on 25 October.", "2026-10-25T23:30:00Z",
                               ends_at="2026-10-26T00:30:00Z", line_ids=[line_id])
    spring = insert_disruption(seed, "cancellation", "Late on 28 March.", "2027-03-28T23:00:00Z",
                               ends_at="2027-03-28T23:30:00Z", line_ids=[line_id])

    # The 25-hour day ends at 2026-10-26T00:00Z; the 23-hour day at 2027-03-28T23:00Z.
    assert notice_ids(client, line_id, "2026-10-25") == [autumn]
    assert notice_ids(client, line_id, "2026-10-26") == [autumn]
    assert notice_ids(client, line_id, "2027-03-28") == []
    assert notice_ids(client, line_id, "2027-03-29") == [spring]


def test_fr_inf_07_resolved_and_withdrawn_notices(client, seed):
    line_id = two_stop_line(seed)
    resolved = insert_disruption(seed, "cancellation", "Evening cancellation.",
                                 "2026-12-06T20:00:00Z", resolved_at="2026-12-06T23:30:00Z",
                                 line_ids=[line_id])
    insert_disruption(seed, "cancellation", "Withdrawn.", "2026-12-06T22:00:00Z",
                      ends_at="2026-12-07T22:00:00Z", withdrawn_at="2026-12-06T21:00:00Z",
                      line_ids=[line_id])

    found = notices(client, line_id, "2026-12-06")
    assert [(item["disruption_id"], item["status"]) for item in found] == [(resolved, "resolved")]
    assert notice_ids(client, line_id, "2026-12-07") == []


def test_fr_inf_07_resolved_before_start_never_notice(client, seed):
    line_id = two_stop_line(seed)
    trip = seed_trip(seed, service_day=date(2026, 12, 7), line_id=line_id, stop_times=[
        ("10:00", "2026-12-07T10:00:00Z"), ("10:45", "2026-12-07T10:45:00Z"),
    ])
    insert_disruption(seed, "cancellation", "Called off.", "2026-12-07T10:00:00Z",
                      resolved_at="2026-12-07T09:00:00Z", line_ids=[line_id],
                      trip_ids=[trip.trip_id])

    assert notice_ids(client, line_id, "2026-12-07") == []


def test_fr_inf_07_other_lines_disruption_not_notice(client, seed):
    line_id = two_stop_line(seed, "3")
    other = two_stop_line(seed, "15E")
    insert_disruption(seed, "cancellation", "Line 15E only.", "2026-12-07T06:00:00Z",
                      ends_at="2026-12-07T20:00:00Z", line_ids=[other])

    assert notice_ids(client, line_id, "2026-12-07") == []
    assert len(notice_ids(client, other, "2026-12-07")) == 1


# Timetable (FR-INF-04, FR-INF-05, NFR-DAT-03; TD-002, TD-003) --------------------------------


def published(seed, line_id: str, departures: list[str], **window) -> str:
    schedule_id = insert_schedule(seed, line_id, status="published", **window)
    for departure in departures:
        insert_schedule_trip(seed, schedule_id, departure=departure)
    return schedule_id


def timetable(client, line_id: str, day: str) -> dict:
    return read(client, TIMETABLE, query={"date": day}, line_id=line_id)


def departures(table: dict) -> list[str]:
    return [trip["departure"] for trip in table["trips"]]


def test_fr_inf_04_highest_priority_schedule_applies(client, seed):
    line_id = two_stop_line(seed)
    weekdays = published(seed, line_id, ["08:15", "07:15"])
    special = published(seed, line_id, ["09:00"], priority=10, days_of_week=(2,),
                        valid_from=date(2026, 12, 8), valid_to=date(2026, 12, 8))

    monday = timetable(client, line_id, "2026-12-07")
    tuesday = timetable(client, line_id, "2026-12-08")

    assert (monday["line_id"], monday["date"]) == (line_id, "2026-12-07")
    assert (monday["schedule_id"], departures(monday)) == (weekdays, ["07:15", "08:15"])
    assert (tuesday["schedule_id"], departures(tuesday)) == (special, ["09:00"])


def test_fr_inf_05_timetable_stop_times_follow_travel_times(client, seed):
    stops = [insert_stop(seed, name) for name in ("Cais do Sodré", "Santos", "Belém")]
    line_id = insert_line(seed, stops, code="15E", travel_minutes=[0, 4, 11])
    published(seed, line_id, ["07:15"])

    (trip,) = timetable(client, line_id, "2026-12-07")["trips"]

    assert (trip["departure"], trip["capacity"]) == ("07:15", 80)
    assert trip["stop_times"] == [
        {"sequence": 1, "stop_id": stops[0], "local_time": "07:15"},
        {"sequence": 2, "stop_id": stops[1], "local_time": "07:19"},
        {"sequence": 3, "stop_id": stops[2], "local_time": "07:26"},
    ]


def test_fr_inf_04_no_schedule_applies(client, seed):
    line_id = two_stop_line(seed)
    published(seed, line_id, ["07:15"])  # weekdays of December 2026
    insert_schedule(seed, line_id, status="draft", days_of_week=(1, 2, 3, 4, 5, 6, 7),
                    valid_from=date(2027, 1, 1), valid_to=date(2027, 1, 31))
    withdrawn = insert_schedule(seed, line_id, status="withdrawn", days_of_week=(6, 7))
    insert_schedule_trip(seed, withdrawn, departure="10:00")

    for day in ("2026-11-30", "2026-12-12", "2027-01-04"):  # outside, Saturday, draft only
        table = timetable(client, line_id, day)
        assert (table["schedule_id"], table["trips"]) == (None, []), day


def test_nfr_dat_03_timetable_trip_past_midnight(client, seed):
    line_id = two_stop_line(seed, travel_minutes=[0, 45])
    published(seed, line_id, ["23:50"])

    (trip,) = timetable(client, line_id, "2026-12-07")["trips"]

    assert [stop["local_time"] for stop in trip["stop_times"]] == ["23:50", "24:35"]


def test_nfr_dat_03_timetable_on_dst_days(client, seed):
    line_id = two_stop_line(seed, travel_minutes=[0, 5])
    for day in (date(2026, 10, 25), date(2027, 3, 28)):  # both Sundays
        published(seed, line_id, ["01:30", "00:50"], days_of_week=(7,), valid_from=day,
                  valid_to=day)

    for day in ("2026-10-25", "2027-03-28", "2026-10-18"):
        table = timetable(client, line_id, day)
        expected = [] if day == "2026-10-18" else [["00:50", "00:55"], ["01:30", "01:35"]]
        assert [
            [stop["local_time"] for stop in trip["stop_times"]] for trip in table["trips"]
        ] == expected, day


def test_fr_inf_04_deactivated_line_timetable_empty(client, seed):
    line_id = two_stop_line(seed)
    published(seed, line_id, ["07:15"])
    insert_disruption(seed, "cancellation", "Line 3.", "2026-12-07T06:00:00Z", line_ids=[line_id])
    deactivate(seed, "lines", line_id)

    table = timetable(client, line_id, "2026-12-07")

    assert (table["schedule_id"], table["trips"], table["notices"]) == (None, [], [])


def test_fr_inf_04_unknown_line_or_rejected_date(client, seed):
    line_id = two_stop_line(seed)

    def get(line: str, query: dict):
        return client.get(TIMETABLE.format(line_id=line), query_string=query, headers=TRACED)

    assert_traced_error(get(str(uuid.uuid4()), {"date": "2026-12-07"}), 404, "LINE_NOT_FOUND")
    assert_traced_error(get("abc", {"date": "2026-12-07"}), 400, "VALIDATION_ERROR")
    for query in ({}, {"date": "2026-02-30"}, {"date": "2026-12-7"}, {"date": "today"}):
        assert_traced_error(get(line_id, query), 400, "VALIDATION_ERROR")


# Next departures (FR-INF-06, FR-INF-07, NFR-DAT-03; TD-007, TD-008) --------------------------


def later(local_time: str, at: str, minutes: int) -> tuple[str, str]:
    """The local time and UTC instant `minutes` after a stop time."""
    hours, mins = (int(part) for part in local_time.split(":"))
    total = hours * 60 + mins + minutes
    moment = instant(at) + timedelta(minutes=minutes)
    return f"{total // 60:02d}:{total % 60:02d}", moment.strftime("%Y-%m-%dT%H:%M:%SZ")


class Departures:
    """Lines that start at one shared stop X, and trips that leave X at given instants."""

    def __init__(self, seed):
        self.seed = seed
        self.x = insert_stop(seed, "Cais do Sodré")
        self.lines: dict[str, str] = {}

    def line(self, code: str) -> str:
        if code not in self.lines:
            end = insert_stop(self.seed, f"End of {code}")
            self.lines[code] = insert_line(self.seed, [self.x, end], code=code,
                                           travel_minutes=[0, 30])
        return self.lines[code]

    def trip(self, code: str, local_time: str, at: str, *, expected: str | None = None,
             not_served: bool = False, alternative: str | None = None,
             status: str = "scheduled", day: date = date(2026, 12, 7)) -> str:
        first = (local_time, at, expected or at, not_served, alternative)
        return seed_trip(self.seed, service_day=day, line_id=self.line(code), status=status,
                         stop_times=[first, later(local_time, expected or at, 30)]).trip_id


def departures_at(client, stop_id: str, **query) -> list[dict]:
    return read(client, DEPARTURES, query=query, stop_id=stop_id)["items"]


def test_fr_inf_06_departures_across_lines(client, seed):
    network = Departures(seed)
    line_3 = network.trip("3", "08:10", "2026-12-07T08:10:00Z")
    line_15e = network.trip("15E", "08:05", "2026-12-07T08:05:00Z")

    response = client.get(DEPARTURES.format(stop_id=network.x))

    assert response.status_code == 200
    assert validate_response(DEPARTURES, "get", 200, response.json) == []
    assert response.json["stop_id"] == network.x
    first, second = response.json["items"]
    assert first == {
        "trip_id": line_15e, "line_id": network.lines["15E"], "sequence": 1,
        "local_time": "08:05", "scheduled_at": "2026-12-07T08:05:00Z",
        "expected_at": "2026-12-07T08:05:00Z", "status": "scheduled", "not_served": False,
        "alternative_stop_id": None,
    }
    assert (second["trip_id"], second["line_id"]) == (line_3, network.lines["3"])


def test_fr_inf_06_delayed_trip_ordered_by_expected_time(client, seed):
    network = Departures(seed)
    network.trip("3", "08:05", "2026-12-07T08:05:00Z")
    delayed = network.trip("3", "07:58", "2026-12-07T07:58:00Z", expected="2026-12-07T08:12:00Z")
    network.trip("15E", "08:20", "2026-12-07T08:20:00Z")

    items = departures_at(client, network.x)

    assert [item["expected_at"][11:16] for item in items] == ["08:05", "08:12", "08:20"]
    assert items[1]["trip_id"] == delayed
    assert (items[1]["scheduled_at"], items[1]["local_time"]) == ("2026-12-07T07:58:00Z", "07:58")


def test_fr_inf_06_gone_departures_not_listed(client, seed):
    network = Departures(seed)
    network.trip("3", "07:59", "2026-12-07T07:59:00Z")
    now = network.trip("3", "08:00", "2026-12-07T08:00:00Z")

    assert [item["trip_id"] for item in departures_at(client, network.x)] == [now]


def test_fr_inf_07_cancelled_withdrawn_and_not_served_departures(client, seed):
    network = Departures(seed)
    alternative = insert_stop(seed, "Santos")
    cancelled = network.trip("3", "08:05", "2026-12-07T08:05:00Z", status="cancelled")
    network.trip("3", "08:10", "2026-12-07T08:10:00Z", status="withdrawn")
    diverted = network.trip("15E", "08:15", "2026-12-07T08:15:00Z", not_served=True,
                            alternative=alternative)

    items = departures_at(client, network.x)

    assert [(item["trip_id"], item["status"]) for item in items] == [
        (cancelled, "cancelled"), (diverted, "scheduled"),
    ]
    assert (items[1]["not_served"], items[1]["alternative_stop_id"]) == (True, alternative)
    # TD-008: the diverted trip has no time at its alternative stop, so it is not listed there.
    assert departures_at(client, alternative) == []


def test_fr_inf_06_last_stop_not_a_departure(client, seed):
    network = Departures(seed)
    through = network.trip("3", "08:10", "2026-12-07T08:10:00Z")
    start = insert_stop(seed, "Belém")
    ending = insert_line(seed, [start, network.x], code="728", travel_minutes=[0, 10])
    seed_trip(seed, service_day=date(2026, 12, 7), line_id=ending, stop_times=[
        ("07:55", "2026-12-07T07:55:00Z"), ("08:05", "2026-12-07T08:05:00Z"),
    ])

    assert [item["trip_id"] for item in departures_at(client, network.x)] == [through]


def test_fr_inf_06_limit_and_from(client, seed):
    network = Departures(seed)
    for index in range(15):
        local, at = later("08:05", "2026-12-07T08:05:00Z", 10 * index)
        network.trip("3", local, at)

    def times(**query) -> list[str]:
        return [item["local_time"] for item in departures_at(client, network.x, **query)]

    assert len(times()) == 10 and times()[0] == "08:05"
    assert times(limit="3") == ["08:05", "08:15", "08:25"]
    assert times(**{"from": "2026-12-07T09:00:00Z"}) == [
        "09:05", "09:15", "09:25", "09:35", "09:45", "09:55", "10:05", "10:15", "10:25",
    ]
    assert times(**{"from": "2026-12-07T10:00:00+01:00", "limit": "50"})[0] == "09:05"


def test_fr_inf_06_rejected_query_values(client, seed):
    network = Departures(seed)
    rejected = [{"limit": "0"}, {"limit": "51"}, {"limit": "ten"}, {"limit": ""},
                {"from": "2026-12-07T09:00:00"}, {"from": "tomorrow"}]

    for query in rejected:
        response = client.get(DEPARTURES.format(stop_id=network.x), query_string=query,
                              headers=TRACED)
        assert_traced_error(response, 400, "VALIDATION_ERROR")


def test_nfr_dat_03_departure_past_midnight(client, seed):
    # The trip departs at 23:50 on service day 2026-12-07 and reaches X, its second stop, at 24:35.
    x = insert_stop(seed, "Cais do Sodré")
    stops = [insert_stop(seed, "Belém"), x, insert_stop(seed, "Algés")]
    line_id = insert_line(seed, stops, code="15E", travel_minutes=[0, 45, 60])
    late = seed_trip(seed, service_day=date(2026, 12, 7), line_id=line_id, stop_times=[
        ("23:50", "2026-12-07T23:50:00Z"), ("24:35", "2026-12-08T00:35:00Z"),
        ("24:50", "2026-12-08T00:50:00Z"),
    ]).trip_id

    (item,) = departures_at(client, x, **{"from": "2026-12-08T00:00:00Z"})

    assert (item["trip_id"], item["sequence"], item["local_time"], item["expected_at"]) == (
        late, 2, "24:35", "2026-12-08T00:35:00Z"
    )


def test_nfr_dat_03_departures_across_dst_changes(client, seed):
    network = Departures(seed)
    autumn = date(2026, 10, 25)
    second = network.trip("3", "02:10", "2026-10-25T02:10:00Z", day=autumn)
    first = network.trip("3", "01:30", "2026-10-25T00:30:00Z", day=autumn)  # before clocks go back
    gap = network.trip("3", "01:15", "2027-03-28T01:00:00Z", day=date(2027, 3, 28))

    items = departures_at(client, network.x, **{"from": "2026-10-25T00:00:00Z"})
    spring = departures_at(client, network.x, **{"from": "2027-03-28T00:00:00Z"})

    assert [(item["trip_id"], item["local_time"], item["expected_at"]) for item in items[:2]] == [
        (first, "01:30", "2026-10-25T00:30:00Z"), (second, "02:10", "2026-10-25T02:10:00Z"),
    ]
    assert [(item["trip_id"], item["local_time"], item["expected_at"]) for item in spring] == [
        (gap, "01:15", "2027-03-28T01:00:00Z"),
    ]


def test_fr_inf_06_deactivated_unknown_or_malformed_stop(client, seed):
    network = Departures(seed)
    network.trip("3", "08:10", "2026-12-07T08:10:00Z")
    deactivate(seed, "stops", network.x)

    assert read(client, DEPARTURES, stop_id=network.x)["items"] == []
    unknown = client.get(DEPARTURES.format(stop_id=uuid.uuid4()), headers=TRACED)
    malformed = client.get(DEPARTURES.format(stop_id="abc"), headers=TRACED)
    assert_traced_error(unknown, 404, "STOP_NOT_FOUND")
    assert_traced_error(malformed, 400, "VALIDATION_ERROR")


# Failure behaviour (NFR-PRF-01) ----------------------------------------------------------------


def test_nfr_prf_01_slow_consultation_query_returns_503(client, seed, core_db):
    network = Departures(seed)
    network.trip("3", "08:10", "2026-12-07T08:10:00Z")
    reads = {
        "trip_stop_times": DEPARTURES.format(stop_id=network.x),
        "lines": LINE.format(line_id=network.lines["3"]),
    }

    for table, url in reads.items():
        assert client.get(url).status_code == 200, url
        # Another transaction holds the table, so the read waits past core's statement timeout.
        with core_db.connect_owner() as holder:
            holder.execute(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE")
            response = client.get(url, headers=TRACED)
            holder.rollback()
        assert_traced_error(response, 503, "DEPENDENCY_UNAVAILABLE")
        assert validate_response(DEPARTURES, "get", 503, response.json) == []
