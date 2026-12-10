"""Create the demo data through the public APIs; a second run creates nothing.

Run from the repository root: `make demo-seed`, or `make demo-seed ARGS=--dry-run` to print the plan
and write nothing. Change: seed-demo-data (issue #148).

Requirements: NFR-DEP-03, NFR-SEC-02, NFR-DAT-03.
"""

from __future__ import annotations

import argparse
import os
import sys
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from infra.demo.client import (
    ApiClient,
    ApiError,
    Config,
    ConfigError,
    Opener,
    load_config,
    sign_in,
    sign_in_staff,
)

LISBON = ZoneInfo("Europe/Lisbon")
WEEKDAYS = (1, 2, 3, 4, 5)
WEEKENDS = (6, 7)
SCHEDULE_DAYS = 30  # TD-002: valid_from is the run's service day, valid_to 29 days later.
EVENT_TYPES = ("delay", "cancellation", "diversion", "schedule_change")
# nginx's default proxy_read_timeout: waiting longer would only end in the proxy's 504 (TD-010).
PUBLICATION_TIMEOUT = 60.0

# The demo network, ticket types and passenger (TD-011). Names are fictional. Interchanges: Central
# Square (lines 10, 20, 40), Riverside Station (10, 30) and Market Hall (20, 30). Stops placed about
# 100-150 m from a stop of another line, so that a diversion can name them as alternatives (#149):
# Library Corner (10) and Library Gardens (40), Clock Tower (10) and Museum Steps (20), Pine Street
# (20) and Chapel Hill (40). Departures are (first, last, every minutes) of the service day.
DEMO_DATA = {
    "stops": {
        "Northfield": (38.7420, -9.1460),
        "Oak Avenue": (38.7350, -9.1440),
        "Library Corner": (38.7270, -9.1420),
        "Central Square": (38.7200, -9.1400),
        "Clock Tower": (38.7150, -9.1330),
        "Mill Lane": (38.7110, -9.1260),
        "Riverside Station": (38.7080, -9.1180),
        "Hillcrest": (38.7380, -9.1650),
        "Pine Street": (38.7290, -9.1530),
        "Museum Steps": (38.7158, -9.1344),
        "Market Hall": (38.7090, -9.1380),
        "Fisher's Wharf": (38.7040, -9.1450),
        "Lighthouse Road": (38.6990, -9.1530),
        "Harbour Point": (38.6950, -9.1600),
        "Old Bridge": (38.7060, -9.1230),
        "Tannery Row": (38.7050, -9.1290),
        "Weavers Yard": (38.7070, -9.1340),
        "Eastwood Depot": (38.7230, -9.1080),
        "Kingsway": (38.7215, -9.1240),
        "Library Gardens": (38.7262, -9.1432),
        "Chapel Hill": (38.7298, -9.1541),
        "Westbrook": (38.7330, -9.1700),
    },
    "lines": [
        {
            "code": "10",
            "name": "Northfield - Riverside Station",
            "capacity": 60,
            "stops": [
                ("Northfield", 0),
                ("Oak Avenue", 4),
                ("Library Corner", 9),
                ("Central Square", 13),
                ("Clock Tower", 18),
                ("Mill Lane", 23),
                ("Riverside Station", 28),
            ],
            "weekdays": [("06:00", "23:50", 10)],
            "weekends": [("07:00", "23:45", 15)],
        },
        {
            "code": "20",
            "name": "Hillcrest - Harbour Point",
            "capacity": 60,
            "stops": [
                ("Hillcrest", 0),
                ("Pine Street", 6),
                ("Central Square", 12),
                ("Museum Steps", 18),
                ("Market Hall", 24),
                ("Fisher's Wharf", 31),
                ("Lighthouse Road", 38),
                ("Harbour Point", 44),
            ],
            "weekdays": [("06:00", "23:45", 15)],
            "weekends": [("07:00", "23:40", 20)],
        },
        {
            # Small buses: occupancy fills after ten validations (FR-OCC-05).
            "code": "30",
            "name": "Riverside Station - Market Hall",
            "capacity": 10,
            "stops": [
                ("Riverside Station", 0),
                ("Old Bridge", 4),
                ("Tannery Row", 8),
                ("Weavers Yard", 12),
                ("Market Hall", 16),
            ],
            "weekdays": [("07:00", "23:45", 15)],
            "weekends": [("07:00", "23:40", 20)],
        },
        {
            # Runs all night: with 40 min of travel and a departure at least every 30 min, a trip is
            # under way at any hour (TD-004).
            "code": "40",
            "name": "Eastwood Depot - Westbrook",
            "capacity": 60,
            "stops": [
                ("Eastwood Depot", 0),
                ("Kingsway", 9),
                ("Central Square", 17),
                ("Library Gardens", 23),
                ("Chapel Hill", 31),
                ("Westbrook", 40),
            ],
            "weekdays": [("00:00", "05:30", 30), ("06:00", "23:45", 15)],
            "weekends": [("00:00", "05:30", 30), ("06:00", "23:45", 15)],
        },
    ],
    "ticket_types": [
        {
            "name": "Single journey",
            "price_cents": 160,
            "validity_minutes": 90,
            "permitted_journeys": 1,
            "conditions": "One journey on any line within 90 minutes.",
        },
        {
            "name": "10 journeys",
            "price_cents": 1400,
            "validity_minutes": 30 * 24 * 60,
            "permitted_journeys": 10,
            "conditions": "Ten journeys on any line within 30 days.",
        },
        {
            # permitted_journeys is required (at least 1), so the pass gets more than any demo uses.
            "name": "24-hour pass",
            "price_cents": 650,
            "validity_minutes": 24 * 60,
            "permitted_journeys": 50,
            "conditions": "Up to 50 journeys on any line within 24 hours.",
        },
    ],
    "passenger": {"display_name": "Demo Passenger", "lines": ["10"], "stops": ["Market Hall"]},
}


@dataclass(frozen=True)
class Stop:
    name: str
    latitude: float
    longitude: float


@dataclass(frozen=True)
class Line:
    code: str
    name: str
    stops: tuple[tuple[str, int], ...]  # (stop name, travel minutes from the first stop)


@dataclass(frozen=True)
class Schedule:
    line_code: str
    name: str
    days_of_week: tuple[int, ...]
    valid_from: date
    valid_to: date
    departures: tuple[str, ...]
    capacity: int


@dataclass(frozen=True)
class TicketType:
    name: str
    price_cents: int
    validity_minutes: int
    permitted_journeys: int
    conditions: str


@dataclass(frozen=True)
class Passenger:
    display_name: str
    line_codes: tuple[str, ...]
    stop_names: tuple[str, ...]


@dataclass(frozen=True)
class Plan:
    service_day: date
    stops: tuple[Stop, ...]
    lines: tuple[Line, ...]
    schedules: tuple[Schedule, ...]
    ticket_types: tuple[TicketType, ...]
    passenger: Passenger


def minutes(clock: str) -> int:
    hours, mins = clock.split(":")
    return int(hours) * 60 + int(mins)


def departures(ranges: list[tuple[str, str, int]]) -> tuple[str, ...]:
    times = []
    for first, last, every in ranges:
        times += range(minutes(first), minutes(last) + 1, every)
    return tuple(f"{time // 60:02d}:{time % 60:02d}" for time in times)


def build_plan(service_day: date, data: dict = DEMO_DATA) -> Plan:
    valid_to = service_day + timedelta(days=SCHEDULE_DAYS - 1)
    schedules = []
    for line in data["lines"]:
        for name, days, key in (
            ("Demo weekdays", WEEKDAYS, "weekdays"),
            ("Demo weekends", WEEKENDS, "weekends"),
        ):
            schedules.append(
                Schedule(
                    line_code=line["code"],
                    name=name,
                    days_of_week=days,
                    valid_from=service_day,
                    valid_to=valid_to,
                    departures=departures(line[key]),
                    capacity=line["capacity"],
                )
            )
    passenger = data["passenger"]
    return Plan(
        service_day=service_day,
        stops=tuple(Stop(name, *position) for name, position in data["stops"].items()),
        lines=tuple(
            Line(line["code"], line["name"], tuple(line["stops"])) for line in data["lines"]
        ),
        schedules=tuple(schedules),
        ticket_types=tuple(TicketType(**ticket_type) for ticket_type in data["ticket_types"]),
        passenger=Passenger(
            passenger["display_name"], tuple(passenger["lines"]), tuple(passenger["stops"])
        ),
    )


class SeedStopped(Exception):
    """The environment's data does not let the seed go on safely; nothing more is written."""


class Report:
    """Prints one line per entity, then the counts. A dry run reports its writes as intentions."""

    INTENTIONS = {
        "created": "would create",
        "published": "would publish",
        "replaced": "would replace",
    }
    OUTCOMES = ("created", "exists", "published", "skipped", "replaced", "warning")

    def __init__(self, dry_run: bool) -> None:
        self.dry_run = dry_run
        self.counts = {self.word(outcome): 0 for outcome in self.OUTCOMES}

    def word(self, outcome: str) -> str:
        return self.INTENTIONS.get(outcome, outcome) if self.dry_run else outcome

    def __call__(self, outcome: str, entity: str, note: str = "") -> None:
        word = self.word(outcome)
        self.counts[word] += 1
        print(f"{word:<13} {entity}" + (f": {note}" if note else ""))

    def summary(self) -> str:
        return "Summary: " + ", ".join(f"{count} {word}" for word, count in self.counts.items())


# A name may have schedules in several states; the one that decides what the seed does comes first.
SCHEDULE_STATUS_ORDER = {"published": 0, "draft": 1, "withdrawn": 2}


class Seeder:
    """Compares the plan with what exists and writes what is missing (TD-003, TD-011)."""

    def __init__(
        self, client: ApiClient, plan: Plan, staff: str, *, dry_run: bool, report: Report
    ) -> None:
        self.client = client
        self.plan = plan
        self.staff = staff
        self.dry_run = dry_run
        self.report = report
        # Ids of the seed's entities; missing for an entity that a dry run would create.
        self.stop_ids: dict[str, str] = {}
        self.line_ids: dict[str, str] = {}

    def staff_get(self, backend: str, path: str) -> object:
        return self.client.get(backend, path, token=self.staff)

    def staff_post(self, backend: str, path: str, body: object = None, **options: object) -> dict:
        return self.client.post(backend, path, body=body, token=self.staff, **options)

    def stops(self) -> None:
        active: dict[str, str] = {}
        for stop in self.staff_get("core", "/api/v1/admin/stops?status=active")["items"]:
            active.setdefault(stop["name"], stop["stop_id"])
        for stop in self.plan.stops:
            entity = f'stop "{stop.name}"'
            if stop.name in active:
                self.stop_ids[stop.name] = active[stop.name]
                self.report("exists", entity)
                continue
            if not self.dry_run:
                body = {"name": stop.name, "latitude": stop.latitude, "longitude": stop.longitude}
                self.stop_ids[stop.name] = self.staff_post("core", "/api/v1/admin/stops", body)[
                    "stop_id"
                ]
            self.report("created", entity)

    def existing_lines(self) -> dict[str, dict]:
        # Every status: a deactivated line keeps its code taken.
        lines = self.staff_get("core", "/api/v1/admin/lines")["items"]
        return {line["code"].casefold(): line for line in lines}

    def lines(self) -> None:
        existing = self.existing_lines()
        for line in self.plan.lines:
            entity = f"line {line.code}"
            current = existing.get(line.code.casefold())
            if current is None and self.dry_run:
                self.report("created", entity)
                continue
            if current is None:
                body = {
                    "code": line.code,
                    "name": line.name,
                    "stops": [
                        {"stop_id": self.stop_ids[name], "travel_minutes": travel}
                        for name, travel in line.stops
                    ],
                }
                try:
                    created = self.staff_post("core", "/api/v1/admin/lines", body)
                except ApiError as error:
                    # Created by someone else since the lookup: read again and treat it as existing.
                    if error.code != "LINE_CODE_TAKEN":
                        raise
                    current = self.existing_lines().get(line.code.casefold())
                    if current is None:
                        raise
                else:
                    self.line_ids[line.code] = created["line_id"]
                    self.report("created", entity)
                    continue
            if current["status"] != "active":
                raise SeedStopped(
                    f"line {line.code} exists but is deactivated. Its code stays taken, so the "
                    'seed cannot create the line again (README, "Demo data").'
                )
            self.line_ids[line.code] = current["line_id"]
            stops = sorted(current["stops"], key=lambda stop: stop["sequence"])
            wanted = [(self.stop_ids.get(name), travel) for name, travel in line.stops]
            if [(stop["stop_id"], stop["travel_minutes"]) for stop in stops] == wanted:
                self.report("exists", entity)
            else:
                # Staff may have edited it during a demo; patching would overwrite that (TD-006).
                self.report(
                    "warning", entity, "its stops or travel times differ from the seed's; unchanged"
                )

    def schedules(self) -> None:
        listed: dict[str, list[dict]] = {}
        for schedule in self.plan.schedules:
            entity = f'schedule "{schedule.name}" of line {schedule.line_code}'
            line_id = self.line_ids.get(schedule.line_code)
            if line_id is not None and line_id not in listed:
                path = f"/api/v1/admin/schedules?line_id={line_id}"
                listed[line_id] = self.staff_get("core", path)["items"]
            same_name = [s for s in listed.get(line_id, []) if s["name"] == schedule.name]
            current = min(same_name, key=lambda s: SCHEDULE_STATUS_ORDER[s["status"]], default=None)
            if current is None:
                if not self.dry_run:
                    current = self.staff_post(
                        "core", "/api/v1/admin/schedules", schedule_body(schedule, line_id)
                    )
                self.report("created", entity)
            elif current["status"] == "withdrawn":
                self.report("warning", entity, "withdrawn; not recreated")
                continue
            elif current["status"] == "published":
                if date.fromisoformat(current["valid_to"]) < self.plan.service_day:
                    self.report(
                        "warning",
                        entity,
                        f"published, but its window ended on {current['valid_to']}, so it "
                        "generates no more trips",
                    )
                else:
                    self.report("skipped", entity, "already published")
                continue
            # A draft, new or left by an earlier run: publish it, one schedule after another.
            if not self.dry_run:
                path = f"/api/v1/admin/schedules/{current['schedule_id']}/publication"
                self.staff_post("core", path, timeout=PUBLICATION_TIMEOUT)
            self.report("published", entity)

    def ticket_types(self) -> None:
        active = self.staff_get("ticketing", "/api/v1/admin/ticket-types?active=true")
        names = {ticket_type.get("name") for ticket_type in active}
        for ticket_type in self.plan.ticket_types:
            entity = f'ticket type "{ticket_type.name}"'
            if ticket_type.name in names:
                self.report("exists", entity)
                continue
            if not self.dry_run:
                body = {
                    "name": ticket_type.name,
                    "price": {"amount": ticket_type.price_cents, "currency": "EUR"},
                    "validity_minutes": ticket_type.validity_minutes,
                    "permitted_journeys": ticket_type.permitted_journeys,
                    "conditions": ticket_type.conditions,
                    "active": True,
                }
                # Ticketing requires a key; the lookup by name is what prevents a duplicate.
                path = "/api/v1/admin/ticket-types"
                self.staff_post("ticketing", path, body, idempotency_key=str(uuid.uuid4()))
            self.report("created", entity)

    def passenger(self, email: str, password: str) -> None:
        passenger = self.plan.passenger
        token = self.passenger_account(email, password)
        # Target -> active. A paused subscription still answers 409 on create, so only this read
        # tells it apart from an active one.
        subscribed: dict[tuple[str, str | None], bool] = {}
        if token is not None:
            items = self.client.get("notification", "/api/v1/subscriptions", token=token)["items"]
            subscribed = {(i["target_type"], i["target_id"]): i["active"] for i in items}
        targets = [
            ("line", f"line {code}", self.line_ids.get(code)) for code in passenger.line_codes
        ]
        targets += [
            ("stop", f'stop "{name}"', self.stop_ids.get(name)) for name in passenger.stop_names
        ]
        for target_type, label, target_id in targets:
            entity = f"subscription to {label}"
            active = subscribed.get((target_type, target_id))
            if active is True:
                self.report("exists", entity)
                continue
            if active is False:
                # Warn, don't resume: a pause is the passenger's own choice (as TD-006 for lines).
                self.report("warning", entity, "paused; not resumed")
                continue
            if self.dry_run:
                self.report("created", entity)
                continue
            try:
                body = {"target_type": target_type, "target_id": target_id}
                self.client.post("notification", "/api/v1/subscriptions", body=body, token=token)
                self.report("created", entity)
            except ApiError as error:
                if error.code != "SUBSCRIPTION_ALREADY_EXISTS":
                    raise
                self.report("exists", entity)
        if not self.dry_run:
            body = {"event_types": list(EVENT_TYPES)}
            self.client.put(
                "notification", "/api/v1/notification-preferences", body=body, token=token
            )
        self.report("replaced", "notification preferences", ", ".join(EVENT_TYPES))

    def passenger_account(self, email: str, password: str) -> str | None:
        """Registers the passenger when missing and signs in; None for a dry run's new account."""
        entity = f'passenger "{self.plan.passenger.display_name}"'
        if self.dry_run:
            try:
                token = sign_in(self.client, email, password)
            except ApiError as error:
                if error.status != 401:
                    raise
                self.report(
                    "created",
                    entity,
                    "sign-in refused: the account is new, or its password differs",
                )
                return None
            self.report("exists", entity)
            return token
        body = {
            "email": email,
            "password": password,
            "display_name": self.plan.passenger.display_name,
        }
        try:
            self.client.post("core", "/api/v1/accounts", body=body)
            self.report("created", entity)
        except ApiError as error:
            if error.code != "EMAIL_ALREADY_REGISTERED":
                raise
            self.report("exists", entity)
        return sign_in(self.client, email, password)


def schedule_body(schedule: Schedule, line_id: str) -> dict:
    return {
        "line_id": line_id,
        "name": schedule.name,
        "days_of_week": list(schedule.days_of_week),
        "valid_from": schedule.valid_from.isoformat(),
        "valid_to": schedule.valid_to.isoformat(),
        "priority": 0,
        "trips": [
            {"departure": departure, "capacity": schedule.capacity}
            for departure in schedule.departures
        ],
    }


def reconcile(
    client: ApiClient, plan: Plan, config: Config, *, dry_run: bool, report: Report
) -> None:
    """Staff part first, then the passenger, each entity in order; stops at the first error."""
    seeder = Seeder(client, plan, sign_in_staff(client, config), dry_run=dry_run, report=report)
    seeder.stops()
    seeder.lines()
    seeder.schedules()
    seeder.ticket_types()
    seeder.passenger(config.passenger_email, config.passenger_password)


def main(
    argv: list[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    clock: Callable[[], datetime] | None = None,
    opener: Opener | None = None,
) -> int:
    """The only place that reads the environment and the clock (TD-011)."""
    parser = argparse.ArgumentParser(
        prog="python -m infra.demo.seed",
        description="Create the demo data through the public APIs. A second run creates nothing.",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="print what would be written and write nothing"
    )
    args = parser.parse_args(argv)
    try:
        config = load_config(os.environ if environ is None else environ, passenger=True)
    except ConfigError as error:
        print(f"Configuration error: {error}", file=sys.stderr)
        return 2
    now = clock() if clock is not None else datetime.now(timezone.utc)
    plan = build_plan(now.astimezone(LISBON).date())
    correlation_id = str(uuid.uuid4())
    print(f"Correlation id: {correlation_id}")
    if args.dry_run:
        print("Dry run: nothing is created, published or replaced.")
    report = Report(args.dry_run)
    client = ApiClient(config.base_url, correlation_id, opener)
    try:
        reconcile(client, plan, config, dry_run=args.dry_run, report=report)
    except (ApiError, SeedStopped) as error:
        # Flushed first, so that captured output keeps its order when stdout is a pipe.
        print(report.summary(), flush=True)
        print(f"Stopped: {error}", file=sys.stderr)
        print(
            "Fix the cause and run the seed again; it continues where it stopped.", file=sys.stderr
        )
        return 1
    print(report.summary())
    return 0


if __name__ == "__main__":
    sys.exit(main())
