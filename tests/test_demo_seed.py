"""Unit tests for the demo seed and its shared client, with a fake opener instead of the network.

Change: seed-demo-data TD-003, TD-005, TD-006, TD-007, TD-009, TD-010, TD-011.

Requirements: NFR-DEP-03, NFR-SEC-02, NFR-COM-05, NFR-COM-06, NFR-DAT-03.
"""

import copy
import io
import json
import re
import urllib.error
import urllib.parse
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from infra.demo import client as demo_client
from infra.demo.client import ApiClient, ApiError, ConfigError, load_config
from infra.demo.seed import DEMO_DATA, Report, SeedStopped, build_plan, main, minutes, reconcile

REPO_ROOT = Path(__file__).resolve().parents[1]
RUN_ID = "run-correlation-id"
BASE_URL = "http://demo.test"
ENVIRON = {
    "DEMO_BASE_URL": BASE_URL,
    "STAFF_BOOTSTRAP_EMAIL": "staff@demo.test",
    "STAFF_BOOTSTRAP_PASSWORD": "staff-secret-password",
    "DEMO_PASSENGER_EMAIL": "passenger@demo.test",
    "DEMO_PASSENGER_PASSWORD": "passenger-secret-password",
}


class FakeResponse:
    def __init__(self, status: int, body: bytes) -> None:
        self.status = status
        self.body = body

    def read(self) -> bytes:
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def header(request, name: str) -> str | None:
    """urllib capitalises header names, so look them up ignoring case."""
    return {key.lower(): value for key, value in request.header_items()}.get(name.lower())


def http_error(request, status: int, body: bytes) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(request.full_url, status, "error", {}, io.BytesIO(body))


def error_body(code: str, correlation_id: str = "service-correlation-id") -> bytes:
    return json.dumps(
        {"error": {"code": code, "message": "details", "correlation_id": correlation_id}}
    ).encode()


# --- configuration (TD-009) -------------------------------------------------------------------


def test_nfr_sec_02_missing_variable_is_named_without_value():
    environ = dict(ENVIRON, DEMO_PASSENGER_EMAIL="")
    del environ["STAFF_BOOTSTRAP_EMAIL"]

    with pytest.raises(ConfigError) as raised:
        load_config(environ, passenger=True)

    message = str(raised.value)
    assert "STAFF_BOOTSTRAP_EMAIL" in message
    assert "DEMO_PASSENGER_EMAIL" in message
    for value in ENVIRON.values():
        assert value not in message


def test_nfr_sec_02_passenger_variables_needed_only_for_passenger_scripts():
    environ = {name: value for name, value in ENVIRON.items() if "PASSENGER" not in name}

    config = load_config(environ, passenger=False)

    assert config.passenger_email is None
    with pytest.raises(ConfigError, match="DEMO_PASSENGER_PASSWORD"):
        load_config(environ, passenger=True)


def test_nfr_sec_02_placeholder_password_is_refused():
    for name in ("STAFF_BOOTSTRAP_PASSWORD", "DEMO_PASSENGER_PASSWORD"):
        environ = dict(ENVIRON, **{name: "replace-with-a-real-password"})

        with pytest.raises(ConfigError) as raised:
            load_config(environ, passenger=True)

        assert name in str(raised.value)
        assert "replace-with-a-real-password" not in str(raised.value)


def test_nfr_sec_02_demo_variables_listed_with_dummy_values():
    example = {}
    for line in (REPO_ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            name, _, value = line.partition("=")
            example[name.strip()] = value.strip()

    assert example["DEMO_BASE_URL"] == "http://localhost:8080"
    assert example["DEMO_PASSENGER_EMAIL"].endswith("@example.org")
    assert example["DEMO_PASSENGER_PASSWORD"].startswith("replace-with-")
    # The committed values are exactly what the seed refuses to use as real credentials.
    with pytest.raises(ConfigError, match="STAFF_BOOTSTRAP_PASSWORD, DEMO_PASSENGER_PASSWORD"):
        load_config(example, passenger=True)


def test_nfr_sec_02_config_repr_hides_passwords():
    config = load_config(ENVIRON, passenger=True)

    assert ENVIRON["STAFF_BOOTSTRAP_PASSWORD"] not in repr(config)
    assert ENVIRON["DEMO_PASSENGER_PASSWORD"] not in repr(config)


# --- HTTP client (TD-005, TD-010) -------------------------------------------------------------


def test_nfr_dep_03_every_request_carries_run_correlation_id():
    sent = []

    def opener(request, timeout):
        sent.append((request, timeout))
        return FakeResponse(200, b'{"items": []}')

    client = ApiClient(BASE_URL + "/", RUN_ID, opener=opener)
    client.get("core", "/api/v1/admin/stops?status=active", token="t")
    client.post("ticketing", "/api/v1/admin/ticket-types", body={}, token="t", idempotency_key="k")
    client.put("notification", "/api/v1/notification-preferences", body={}, token="t")

    assert [request.full_url for request, _ in sent] == [
        "http://demo.test/api/core/api/v1/admin/stops?status=active",
        "http://demo.test/api/ticketing/api/v1/admin/ticket-types",
        "http://demo.test/api/notification/api/v1/notification-preferences",
    ]
    assert [request.get_method() for request, _ in sent] == ["GET", "POST", "PUT"]
    assert all(header(request, "X-Correlation-Id") == RUN_ID for request, _ in sent)
    assert all(header(request, "Authorization") == "Bearer t" for request, _ in sent)
    assert all(timeout == 10 for _, timeout in sent)
    assert header(sent[1][0], "Idempotency-Key") == "k"
    assert header(sent[0][0], "Idempotency-Key") is None


def test_nfr_dep_03_error_body_gives_code_and_correlation_id():
    def opener(request, timeout):
        raise http_error(request, 409, error_body("LINE_CODE_TAKEN"))

    client = ApiClient(BASE_URL, RUN_ID, opener=opener)

    with pytest.raises(ApiError) as raised:
        client.post("core", "/api/v1/admin/lines", body={}, token="t")

    error = raised.value
    assert (error.method, error.path, error.status) == ("POST", "/api/core/api/v1/admin/lines", 409)
    assert (error.code, error.correlation_id) == ("LINE_CODE_TAKEN", "service-correlation-id")


@pytest.mark.parametrize(
    ("failure", "code"),
    [
        (TimeoutError("timed out"), "TIMEOUT"),
        (urllib.error.URLError(TimeoutError("timed out")), "TIMEOUT"),
        (urllib.error.URLError(ConnectionRefusedError()), "CONNECTION_FAILED"),
    ],
)
def test_nfr_dep_03_timeout_is_reported_with_run_correlation_id(failure, code):
    def opener(request, timeout):
        raise failure

    client = ApiClient(BASE_URL, RUN_ID, opener=opener)

    with pytest.raises(ApiError) as raised:
        client.get("core", "/api/v1/admin/stops")

    assert (raised.value.status, raised.value.code) == (None, code)
    assert raised.value.correlation_id == RUN_ID


@pytest.mark.parametrize("status", [502, 504])
def test_nfr_dep_03_proxy_error_page_is_reported_with_run_correlation_id(status):
    def opener(request, timeout):
        raise http_error(request, status, b"<html>Bad Gateway</html>")

    client = ApiClient(BASE_URL, RUN_ID, opener=opener)

    with pytest.raises(ApiError) as raised:
        client.get("core", "/api/v1/admin/stops")

    assert (raised.value.status, raised.value.code) == (status, "INVALID_RESPONSE")
    assert raised.value.correlation_id == RUN_ID


def test_nfr_dep_03_success_without_json_is_reported_with_run_correlation_id():
    def opener(request, timeout):
        return FakeResponse(200, b"<html>")

    client = ApiClient(BASE_URL, RUN_ID, opener=opener)

    with pytest.raises(ApiError) as raised:
        client.get("core", "/api/v1/admin/stops")

    assert (raised.value.status, raised.value.code) == (200, "INVALID_RESPONSE")
    assert raised.value.correlation_id == RUN_ID


def test_nfr_sec_02_sign_in_staff_posts_configured_credentials():
    sent = []

    def opener(request, timeout):
        sent.append(request)
        return FakeResponse(200, b'{"access_token": "staff-token", "token_type": "Bearer"}')

    client = ApiClient(BASE_URL, RUN_ID, opener=opener)

    token = demo_client.sign_in_staff(client, load_config(ENVIRON, passenger=False))

    assert token == "staff-token"
    assert sent[0].full_url == "http://demo.test/api/core/api/v1/sessions"
    assert json.loads(sent[0].data) == {
        "email": "staff@demo.test",
        "password": "staff-secret-password",
    }


# --- seed data and plan (TD-002, TD-004, TD-011) ----------------------------------------------

SERVICE_DAY = date(2026, 12, 10)


def schedules_of(plan, code):
    return [schedule for schedule in plan.schedules if schedule.line_code == code]


def test_nfr_dep_03_plan_has_four_lines_and_three_interchanges():
    plan = build_plan(SERVICE_DAY)
    stop_names = {stop.name for stop in plan.stops}
    served_by = {}
    for line in plan.lines:
        for name, _ in line.stops:
            served_by.setdefault(name, set()).add(line.code)

    assert [line.code for line in plan.lines] == ["10", "20", "30", "40"]
    assert len(plan.stops) == len(stop_names) == 22
    assert set(served_by) == stop_names
    assert {name: codes for name, codes in served_by.items() if len(codes) > 1} == {
        "Central Square": {"10", "20", "40"},
        "Riverside Station": {"10", "30"},
        "Market Hall": {"20", "30"},
    }
    assert plan.passenger.line_codes == ("10",)
    assert plan.passenger.stop_names == ("Market Hall",)
    # The passenger reaches line 20 and 30 disruptions only through the stop (FR-NOT-01).
    assert "10" not in served_by["Market Hall"]


def test_nfr_dep_03_plan_departures_and_travel_times_within_core_limits():
    plan = build_plan(SERVICE_DAY)
    departure = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")

    for line in plan.lines:
        travel = [minutes for _, minutes in line.stops]
        assert len(travel) >= 2, line.code
        assert travel[0] == 0, line.code
        assert travel == sorted(travel), line.code
        assert travel[-1] <= 1440, line.code
    for schedule in plan.schedules:
        assert schedule.departures, schedule
        assert all(departure.match(time) for time in schedule.departures), schedule


def test_nfr_dat_03_plan_has_trips_past_midnight():
    plan = build_plan(SERVICE_DAY)
    travel = {line.code: line.stops[-1][1] for line in plan.lines}

    last_arrivals = {}
    for code in ("20", "40"):
        for schedule in schedules_of(plan, code):
            arrival = minutes(schedule.departures[-1]) + travel[code]
            last_arrivals[code, schedule.name] = f"{arrival // 60}:{arrival % 60:02d}"

    assert last_arrivals == {
        ("20", "Demo weekdays"): "24:29",
        ("20", "Demo weekends"): "24:24",
        ("40", "Demo weekdays"): "24:25",
        ("40", "Demo weekends"): "24:25",
    }


def test_nfr_dep_03_line_40_has_a_trip_under_way_every_minute():
    plan = build_plan(SERVICE_DAY)
    travel = next(line.stops[-1][1] for line in plan.lines if line.code == "40")
    by_day = {day: s for s in schedules_of(plan, "40") for day in s.days_of_week}

    for day in range(1, 8):
        previous = by_day[7 if day == 1 else day - 1]
        # A run of the previous service day is under way after midnight until it arrives.
        starts = [minutes(time) - 1440 for time in previous.departures]
        starts += [minutes(time) for time in by_day[day].departures]
        for minute in range(24 * 60):
            assert any(start <= minute < start + travel for start in starts), (day, minute)


def test_nfr_dep_03_plan_has_a_line_with_capacity_10():
    plan = build_plan(SERVICE_DAY)

    assert {schedule.capacity for schedule in schedules_of(plan, "30")} == {10}
    assert {s.capacity for s in plan.schedules if s.line_code != "30"} == {60}


def test_nfr_dep_03_schedule_window_is_30_days_from_service_day():
    plan = build_plan(SERVICE_DAY)

    assert len(plan.schedules) == 8
    assert {(s.valid_from, s.valid_to) for s in plan.schedules} == {
        (date(2026, 12, 10), date(2027, 1, 8))
    }


def test_nfr_dep_03_weekday_and_weekend_schedules_share_no_day():
    plan = build_plan(SERVICE_DAY)

    for line in plan.lines:
        weekdays, weekends = schedules_of(plan, line.code)
        assert (weekdays.name, weekends.name) == ("Demo weekdays", "Demo weekends")
        assert set(weekdays.days_of_week) == {1, 2, 3, 4, 5}
        assert set(weekends.days_of_week) == {6, 7}


# --- reconcile and main, against a fake proxy (TD-003, TD-006, TD-007, TD-010) -----------------

CORE = "/api/core/api/v1"
TICKETING = "/api/ticketing/api/v1"
NOTIFICATION = "/api/notification/api/v1"


@dataclass
class Sent:
    method: str
    path: str
    query: dict
    body: object
    headers: dict
    timeout: float
    status: int = 0


def new_id() -> str:
    return str(uuid.uuid4())


class FakeProxy:
    """Serves the endpoints the seed calls from memory, as the web proxy and backends would."""

    def __init__(self) -> None:
        self.sent: list[Sent] = []
        self.stops: list[dict] = []
        self.lines: list[dict] = []
        self.schedules: list[dict] = []
        self.ticket_types: list[dict] = []
        self.accounts = {
            ENVIRON["STAFF_BOOTSTRAP_EMAIL"]: {
                "account_id": new_id(),
                "password": ENVIRON["STAFF_BOOTSTRAP_PASSWORD"],
                "role": "staff",
            }
        }
        self.tokens: dict[str, dict] = {}
        self.subscriptions: list[dict] = []
        self.preferences: dict[str, list] = {}
        # Canned (status, body) answers served before the in-memory state, per (method, path).
        self.canned: dict[tuple[str, str], list[tuple[int, object]]] = {}

    def __call__(self, request, timeout):
        url = urllib.parse.urlsplit(request.full_url)
        assert f"{url.scheme}://{url.netloc}" == BASE_URL
        sent = Sent(
            request.get_method(),
            url.path,
            dict(urllib.parse.parse_qsl(url.query)),
            json.loads(request.data) if request.data else None,
            {key.lower(): value for key, value in request.header_items()},
            timeout,
        )
        self.sent.append(sent)
        canned = self.canned.get((sent.method, sent.path))
        if canned:
            sent.status, payload = canned.pop(0)
        else:
            sent.status, payload = self.answer(sent)
        raw = json.dumps(payload).encode()
        if sent.status >= 400:
            raise http_error(request, sent.status, raw)
        return FakeResponse(sent.status, raw)

    def answer(self, sent: Sent) -> tuple[int, object]:
        token = sent.headers.get("authorization", "").removeprefix("Bearer ")
        account = self.tokens.get(token)
        role = account["role"] if account else None
        route = (sent.method, sent.path)
        if route == ("POST", f"{CORE}/sessions"):
            found = self.accounts.get(sent.body["email"])
            if not found or found["password"] != sent.body["password"]:
                return 401, json.loads(error_body("INVALID_CREDENTIALS"))
            token = f"token-{new_id()}"
            self.tokens[token] = found
            return 200, {"access_token": token, "token_type": "Bearer", "expires_in": 1800}
        if route == ("POST", f"{CORE}/accounts"):
            if sent.body["email"] in self.accounts:
                return 409, json.loads(error_body("EMAIL_ALREADY_REGISTERED"))
            self.accounts[sent.body["email"]] = {
                "account_id": new_id(),
                "password": sent.body["password"],
                "role": "passenger",
            }
            return 201, {"email": sent.body["email"], "role": "passenger"}
        if "/admin/" in sent.path and role != "staff":
            return 403, json.loads(error_body("FORBIDDEN"))
        if route == ("GET", f"{CORE}/admin/stops"):
            status = sent.query.get("status")
            return 200, {"items": [s for s in self.stops if status in (None, s["status"])]}
        if route == ("POST", f"{CORE}/admin/stops"):
            return 201, self.add_stop(**sent.body)
        if route == ("GET", f"{CORE}/admin/lines"):
            return 200, {"items": copy.deepcopy(self.lines)}
        if route == ("POST", f"{CORE}/admin/lines"):
            if any(line["code"].casefold() == sent.body["code"].casefold() for line in self.lines):
                return 409, json.loads(error_body("LINE_CODE_TAKEN"))
            stops = [(stop["stop_id"], stop["travel_minutes"]) for stop in sent.body["stops"]]
            return 201, self.add_line(sent.body["code"], stops)
        if route == ("GET", f"{CORE}/admin/schedules"):
            line_id = sent.query["line_id"]
            return 200, {"items": [s for s in self.schedules if s["line_id"] == line_id]}
        if route == ("POST", f"{CORE}/admin/schedules"):
            schedule = dict(sent.body, schedule_id=new_id(), status="draft")
            self.schedules.append(schedule)
            return 201, schedule
        match = re.fullmatch(rf"{CORE}/admin/schedules/([^/]+)/publication", sent.path)
        if sent.method == "POST" and match:
            schedule = next(s for s in self.schedules if s["schedule_id"] == match[1])
            schedule["status"] = "published"
            return 200, schedule
        if route == ("GET", f"{TICKETING}/admin/ticket-types"):
            active = {"true": True, "false": False}.get(sent.query.get("active"))
            return 200, [t for t in self.ticket_types if active in (None, t["active"])]
        if route == ("POST", f"{TICKETING}/admin/ticket-types"):
            if not sent.headers.get("idempotency-key"):
                return 400, json.loads(error_body("INVALID_INPUT"))
            return 201, self.add_ticket_type(**sent.body)
        if sent.path.startswith(NOTIFICATION) and role != "passenger":
            return 401, json.loads(error_body("AUTHENTICATION_REQUIRED"))
        own = [s for s in self.subscriptions if s["account_id"] == account["account_id"]]
        if route == ("GET", f"{NOTIFICATION}/subscriptions"):
            return 200, {"items": own}
        if route == ("POST", f"{NOTIFICATION}/subscriptions"):
            target = (sent.body["target_type"], sent.body["target_id"])
            if any((s["target_type"], s["target_id"]) == target for s in own):
                return 409, json.loads(error_body("SUBSCRIPTION_ALREADY_EXISTS"))
            subscription = dict(sent.body, account_id=account["account_id"], active=True)
            self.subscriptions.append(subscription)
            return 201, subscription
        if route == ("PUT", f"{NOTIFICATION}/notification-preferences"):
            self.preferences[account["account_id"]] = sent.body["event_types"]
            return 200, sent.body
        return 404, json.loads(error_body("NOT_FOUND"))

    def add_stop(self, name, latitude=38.7, longitude=-9.1, status="active") -> dict:
        stop = {"stop_id": new_id(), "name": name, "latitude": latitude, "longitude": longitude}
        self.stops.append(dict(stop, status=status))
        return self.stops[-1]

    def add_line(self, code, stops, status="active") -> dict:
        line = {"line_id": new_id(), "code": code, "name": f"Line {code}", "status": status}
        line["stops"] = [
            {"sequence": index, "stop_id": stop_id, "travel_minutes": travel}
            for index, (stop_id, travel) in enumerate(stops, start=1)
        ]
        self.lines.append(line)
        return line

    def add_ticket_type(self, name, active=True, **terms) -> dict:
        ticket_type = dict(terms, ticket_type_id=new_id(), revision=1, name=name, active=active)
        self.ticket_types.append(ticket_type)
        return ticket_type

    def line(self, code) -> dict:
        return next(line for line in self.lines if line["code"] == code)

    def schedule(self, code, name) -> dict:
        line_id = self.line(code)["line_id"]
        return next(s for s in self.schedules if (s["line_id"], s["name"]) == (line_id, name))

    def writes(self) -> list[Sent]:
        """Requests that may change state: every request but reads and sign-ins."""
        return [s for s in self.sent if s.method != "GET" and not s.path.endswith("/sessions")]


def seed(proxy, *, dry_run=False, plan=None) -> Report:
    report = Report(dry_run)
    client = ApiClient(BASE_URL, RUN_ID, opener=proxy)
    plan = plan or build_plan(SERVICE_DAY)
    reconcile(client, plan, load_config(ENVIRON, passenger=True), dry_run=dry_run, report=report)
    return report


def seeded() -> FakeProxy:
    proxy = FakeProxy()
    seed(proxy)
    proxy.sent.clear()
    return proxy


def posted(proxy, path) -> list:
    return [s.body for s in proxy.sent if (s.method, s.path) == ("POST", path)]


def test_nfr_dep_03_first_run_creates_the_plan():
    proxy = FakeProxy()

    report = seed(proxy)

    assert report.counts == {
        "created": 22 + 4 + 8 + 3 + 1 + 2,
        "exists": 0,
        "published": 8,
        "skipped": 0,
        "replaced": 1,
        "warning": 0,
    }
    line_10 = proxy.line("10")
    stop_names = {stop["stop_id"]: stop["name"] for stop in proxy.stops}
    assert [stop_names[stop["stop_id"]] for stop in line_10["stops"]][3] == "Central Square"
    assert {s["status"] for s in proxy.schedules} == {"published"}
    weekdays = proxy.schedule("10", "Demo weekdays")
    assert weekdays["priority"] == 0
    assert (weekdays["valid_from"], weekdays["valid_to"]) == ("2026-12-10", "2027-01-08")
    assert len(weekdays["trips"]) == 108
    assert {(s["target_type"], s["target_id"]) for s in proxy.subscriptions} == {
        ("line", line_10["line_id"]),
        ("stop", next(s["stop_id"] for s in proxy.stops if s["name"] == "Market Hall")),
    }
    assert list(proxy.preferences.values()) == [
        ["delay", "cancellation", "diversion", "schedule_change"]
    ]


def test_nfr_dep_03_existing_stop_is_not_created():
    proxy = FakeProxy()
    central = proxy.add_stop("Central Square")
    proxy.add_stop("Market Hall", status="deactivated")

    report = seed(proxy)

    created = [body["name"] for body in posted(proxy, f"{CORE}/admin/stops")]
    assert "Central Square" not in created
    assert "Market Hall" in created  # a deactivated stop is history, not a match
    assert len(created) == 21
    assert report.counts["exists"] == 1
    for code in ("10", "20", "40"):
        assert central["stop_id"] in [stop["stop_id"] for stop in proxy.line(code)["stops"]]


def test_nfr_dep_03_line_code_taken_is_treated_as_existing():
    proxy = seeded()
    # Another run created the line between this run's lookup and its create.
    proxy.canned[("GET", f"{CORE}/admin/lines")] = [(200, {"items": []})]

    report = seed(proxy)

    line_creates = [s for s in proxy.sent if (s.method, s.path) == ("POST", f"{CORE}/admin/lines")]
    assert [s.status for s in line_creates] == [409, 409, 409, 409]
    assert report.counts["created"] == 0
    assert report.counts["exists"] >= 4
    assert len(proxy.lines) == 4
    assert [s for s in proxy.writes() if s.path.endswith("/admin/schedules")] == []


def test_nfr_dep_03_line_code_matches_ignoring_letter_case():
    data = copy.deepcopy(DEMO_DATA)
    data["lines"][0]["code"] = "N10"
    proxy = FakeProxy()
    seed(proxy, plan=build_plan(SERVICE_DAY, data))
    proxy.line("N10")["code"] = "n10"
    proxy.sent.clear()

    report = seed(proxy, plan=build_plan(SERVICE_DAY, data))

    assert posted(proxy, f"{CORE}/admin/lines") == []
    assert report.counts["created"] == 0


def test_nfr_dep_03_deactivated_line_stops_the_run():
    proxy = seeded()
    proxy.line("20")["status"] = "deactivated"

    with pytest.raises(SeedStopped, match="line 20"):
        seed(proxy)

    assert proxy.writes() == []


def test_nfr_dep_03_differing_line_is_warned_not_patched():
    proxy = seeded()
    proxy.line("10")["stops"][1]["travel_minutes"] = 5

    report = seed(proxy)

    assert report.counts["warning"] == 1
    assert [s.method for s in proxy.sent if s.method == "PATCH"] == []
    assert proxy.line("10")["stops"][1]["travel_minutes"] == 5
    # Its schedules are still reconciled: listed, found published, skipped.
    assert any(s.query.get("line_id") == proxy.line("10")["line_id"] for s in proxy.sent)
    assert report.counts["skipped"] == 8


def test_nfr_dep_03_draft_schedule_is_published():
    proxy = seeded()
    draft = proxy.schedule("30", "Demo weekends")
    draft["status"] = "draft"

    report = seed(proxy)

    assert [s.path for s in proxy.writes() if "/admin/" in s.path] == [
        f"{CORE}/admin/schedules/{draft['schedule_id']}/publication"
    ]
    assert draft["status"] == "published"
    assert (report.counts["published"], report.counts["skipped"]) == (1, 7)


def test_nfr_dep_03_published_schedule_is_skipped():
    proxy = seeded()

    report = seed(proxy)

    assert [s for s in proxy.writes() if "/admin/schedules" in s.path] == []
    assert (report.counts["published"], report.counts["skipped"]) == (0, 8)


def test_nfr_dep_03_expired_schedule_is_warned(capsys):
    proxy = seeded()

    report = seed(proxy, plan=build_plan(SERVICE_DAY + timedelta(days=30)))

    assert [s for s in proxy.writes() if "/admin/schedules" in s.path] == []
    assert (report.counts["warning"], report.counts["skipped"]) == (8, 0)
    assert "its window ended on 2027-01-08" in capsys.readouterr().out


def test_nfr_dep_03_withdrawn_schedule_is_warned_not_recreated(capsys):
    proxy = seeded()
    proxy.schedule("10", "Demo weekdays")["status"] = "withdrawn"

    report = seed(proxy)

    assert [s for s in proxy.writes() if "/admin/schedules" in s.path] == []
    assert (report.counts["warning"], report.counts["skipped"]) == (1, 7)
    assert len(proxy.schedules) == 8
    assert 'schedule "Demo weekdays" of line 10: withdrawn' in capsys.readouterr().out


def test_nfr_dep_03_publication_uses_60_second_timeout():
    proxy = FakeProxy()

    seed(proxy)

    publications = [s for s in proxy.sent if s.path.endswith("/publication")]
    assert len(publications) == 8
    assert {s.timeout for s in publications} == {60}
    assert {s.timeout for s in proxy.sent if s not in publications} == {10}


def test_nfr_dep_03_existing_ticket_type_is_not_created():
    proxy = FakeProxy()
    proxy.add_ticket_type("Single journey")
    proxy.add_ticket_type("10 journeys", active=False)

    seed(proxy)

    created = [body["name"] for body in posted(proxy, f"{TICKETING}/admin/ticket-types")]
    assert created == ["10 journeys", "24-hour pass"]


def test_nfr_dep_03_ticket_type_create_sends_fresh_idempotency_key():
    proxy = FakeProxy()

    seed(proxy)

    creates = [s for s in proxy.sent if s.path == f"{TICKETING}/admin/ticket-types"]
    creates = [s for s in creates if s.method == "POST"]
    keys = [s.headers["idempotency-key"] for s in creates]
    assert len(keys) == len(set(keys)) == 3
    assert all(str(uuid.UUID(key)) == key for key in keys)
    assert creates[0].body == {
        "name": "Single journey",
        "price": {"amount": 160, "currency": "EUR"},
        "validity_minutes": 90,
        "permitted_journeys": 1,
        "conditions": "One journey on any line within 90 minutes.",
        "active": True,
    }


def test_nfr_dep_03_registered_passenger_is_treated_as_existing():
    proxy = FakeProxy()
    proxy.accounts[ENVIRON["DEMO_PASSENGER_EMAIL"]] = {
        "account_id": new_id(),
        "password": ENVIRON["DEMO_PASSENGER_PASSWORD"],
        "role": "passenger",
    }

    seed(proxy)

    registrations = [s for s in proxy.sent if s.path == f"{CORE}/accounts"]
    assert [s.status for s in registrations] == [409]
    assert len(proxy.subscriptions) == 2


def test_nfr_dep_03_existing_subscription_is_kept():
    proxy = seeded()

    report = seed(proxy)

    subscribes = [s for s in proxy.sent if s.path == f"{NOTIFICATION}/subscriptions"]
    assert [s.method for s in subscribes] == ["GET"]
    assert len(proxy.subscriptions) == 2
    assert report.counts["created"] == 0


@pytest.mark.parametrize("dry_run", [False, True])
def test_nfr_dep_03_paused_subscription_is_warned_not_resumed(dry_run, capsys):
    proxy = seeded()
    proxy.subscriptions[0]["active"] = False

    report = seed(proxy, dry_run=dry_run)

    assert proxy.subscriptions[0]["active"] is False
    assert posted(proxy, f"{NOTIFICATION}/subscriptions") == []
    assert report.counts["warning"] == 1
    assert "paused; not resumed" in capsys.readouterr().out


def test_nfr_dep_03_preferences_are_always_put():
    proxy = FakeProxy()
    seed(proxy)
    account_id = next(iter(proxy.preferences))
    proxy.preferences[account_id] = ["delay"]
    proxy.sent.clear()

    seed(proxy)

    puts = [s for s in proxy.sent if s.method == "PUT"]
    assert [s.path for s in puts] == [f"{NOTIFICATION}/notification-preferences"]
    assert proxy.preferences[account_id] == [
        "delay",
        "cancellation",
        "diversion",
        "schedule_change",
    ]


NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def run_main(proxy, *args, environ=ENVIRON, now=NOW) -> int:
    return main(list(args), environ=environ, clock=lambda: now, opener=proxy)


def test_nfr_dep_03_dry_run_sends_no_writes(capsys):
    fresh = FakeProxy()
    assert run_main(fresh, "--dry-run") == 0
    out = capsys.readouterr().out
    later = seeded()
    assert run_main(later, "--dry-run") == 0
    later_out = capsys.readouterr().out

    for proxy in (fresh, later):
        assert proxy.writes() == []
        assert {s.method for s in proxy.sent} == {"GET", "POST"}
    assert "Dry run" in out
    assert "would create  line 10" in out
    assert 'would create  passenger "Demo Passenger"' in out
    assert "Summary: 40 would create, 0 exists, 8 would publish" in out
    assert "Summary: 0 would create, 32 exists, 0 would publish, 8 skipped" in later_out
    assert "exists        subscription to line 10" in later_out


def test_nfr_dep_03_api_error_exits_1_with_code_and_correlation_id(capsys):
    proxy = FakeProxy()
    proxy.canned[("POST", f"{CORE}/admin/stops")] = [
        (503, json.loads(error_body("DEPENDENCY_UNAVAILABLE", "core-correlation-id")))
    ]

    assert run_main(proxy) == 1

    err = capsys.readouterr().err
    assert "POST /api/core/api/v1/admin/stops" in err
    assert "status 503" in err
    assert "code DEPENDENCY_UNAVAILABLE" in err
    assert "correlation_id core-correlation-id" in err
    assert len(proxy.writes()) == 1  # stopped at the first error, without retrying


def test_nfr_dep_03_unreachable_proxy_exits_1_with_run_correlation_id(capsys):
    def unreachable(request, timeout):
        raise urllib.error.URLError(ConnectionRefusedError())

    assert main([], environ=ENVIRON, clock=lambda: NOW, opener=unreachable) == 1

    captured = capsys.readouterr()
    run_id = re.search(r"Correlation id: (\S+)", captured.out)[1]
    assert f"code CONNECTION_FAILED, correlation_id {run_id}" in captured.err


def test_nfr_dep_03_configuration_error_exits_2(capsys):
    proxy = FakeProxy()

    assert run_main(proxy, environ={}) == 2

    assert "DEMO_BASE_URL" in capsys.readouterr().err
    assert proxy.sent == []


def test_nfr_dep_03_second_run_creates_nothing(capsys):
    proxy = FakeProxy()
    assert run_main(proxy) == 0
    state = copy.deepcopy((proxy.stops, proxy.lines, proxy.schedules, proxy.ticket_types))
    capsys.readouterr()

    assert run_main(proxy) == 0

    out = capsys.readouterr().out
    assert "Summary: 0 created, 32 exists, 0 published, 8 skipped, 1 replaced, 0 warning" in out
    assert (proxy.stops, proxy.lines, proxy.schedules, proxy.ticket_types) == state
    assert len(proxy.subscriptions) == 2


def test_nfr_dat_03_service_day_is_the_date_in_lisbon():
    proxy = FakeProxy()

    # 23:30 UTC on 30 June is 00:30 on 1 July in Lisbon (summer time, UTC+1).
    assert run_main(proxy, now=datetime(2027, 6, 30, 23, 30, tzinfo=timezone.utc)) == 0

    assert {s["valid_from"] for s in proxy.schedules} == {"2027-07-01"}


def test_nfr_sec_02_output_never_contains_password_or_token(capsys):
    proxy = FakeProxy()
    assert run_main(proxy, "--dry-run") == 0
    assert run_main(proxy) == 0
    assert run_main(proxy) == 0
    proxy.canned[("PUT", f"{NOTIFICATION}/notification-preferences")] = [
        (500, json.loads(error_body("INTERNAL_ERROR")))
    ]
    assert run_main(proxy) == 1

    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert proxy.tokens
    for secret in [*proxy.tokens, ENVIRON["STAFF_BOOTSTRAP_PASSWORD"]]:
        assert secret not in output
    assert ENVIRON["DEMO_PASSENGER_PASSWORD"] not in output
    assert ENVIRON["DEMO_PASSENGER_EMAIL"] not in output
