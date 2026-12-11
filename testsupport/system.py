"""Support for the system tests, which stop and start the real containers of a Compose stack.

Change: verify-broker-failure-recovery TD-001 (public APIs through the web proxy, Compose CLI),
TD-002 (opt-in, only on a disposable local stack), TD-003 (waiting with deadlines), TD-004 (each
test seeds its own data through the public APIs), TD-006 (the stack is healthy before and after).

Requirements: NFR-TST-06, NFR-TST-02, NFR-DEP-02, NFR-DAT-03.
"""

from __future__ import annotations

import json
import shlex
import subprocess
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, TypeVar
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import pytest

from infra.demo.client import ApiClient, sign_in

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASE_URL = "http://127.0.0.1:8080"
LOCAL_HOSTS = {"localhost", "127.0.0.1"}
# An event's effect after recovery (NFR-PRF-03's notification target), and a container becoming
# healthy (the deployment job's readiness timeout) (TD-003).
EVENT_DEADLINE = 60.0
HEALTHY_DEADLINE = 180.0
POLL_INTERVAL = 1.0
# The services of the event path, which the tests stop and start (TD-006).
EVENT_PATH_SERVICES = (
    "web",
    "core",
    "core-worker",
    "rabbitmq",
    "ticketing",
    "notification",
    "notification-worker",
)
LISBON = ZoneInfo("Europe/Lisbon")
# The next departure must still lie ahead when the publication generates trips, since core generates
# none that has started; the later one is for the capacity override, which needs a trip not started
# (TD-004).
NEXT_DEPARTURE_LEAD = timedelta(minutes=2)
LATER_DEPARTURE_GAP = timedelta(minutes=60)
SCHEDULE_DAYS = 7
TRAVEL_MINUTES = (0, 10, 20)
CAPACITY = 50
# Publishing generates the trips in the request; the proxy waits 60 s (seed-demo-data TD-010).
PUBLICATION_TIMEOUT = 60.0

T = TypeVar("T")


@dataclass(frozen=True)
class Stack:
    compose: tuple[str, ...]
    base_url: str
    staff_email: str
    staff_password: str = field(repr=False)


def load_stack(environ: Mapping[str, str]) -> Stack:
    """The stack the tests may stop containers of; skip without one, fail on an unsafe one (TD-002).

    Messages name variables, never their values.
    """
    compose = environ.get("SYSTEM_TEST_COMPOSE", "").strip()
    if not compose:
        pytest.skip(
            "SYSTEM_TEST_COMPOSE is not set; the system tests run only against a disposable stack "
            "(`make test-system`)"
        )
    if environ.get("SYSTEM_TEST_DISPOSABLE_STACK") != "yes":
        pytest.fail(
            "SYSTEM_TEST_DISPOSABLE_STACK must be `yes`: the system tests stop and restart the "
            "stack's containers",
            pytrace=False,
        )
    base_url = environ.get("SYSTEM_TEST_BASE_URL", "").strip() or DEFAULT_BASE_URL
    if urlsplit(base_url).hostname not in LOCAL_HOSTS:
        pytest.fail(
            "SYSTEM_TEST_BASE_URL must point at localhost or 127.0.0.1: the system tests run only "
            "against a stack on this machine",
            pytrace=False,
        )
    names = ("SYSTEM_TEST_STAFF_EMAIL", "SYSTEM_TEST_STAFF_PASSWORD")
    missing = [name for name in names if not environ.get(name, "").strip()]
    if missing:
        pytest.fail(f"Missing environment variable(s): {', '.join(missing)}", pytrace=False)
    return Stack(
        compose=tuple(shlex.split(compose)),
        base_url=base_url.rstrip("/"),
        staff_email=environ["SYSTEM_TEST_STAFF_EMAIL"].strip(),
        staff_password=environ["SYSTEM_TEST_STAFF_PASSWORD"].strip(),
    )


Runner = Callable[..., subprocess.CompletedProcess]


class ComposeError(AssertionError):
    """A Compose command failed; the message carries the end of its output."""


class Compose:
    """The stack's Compose CLI, run from the repository root so relative paths resolve."""

    def __init__(
        self,
        command: Sequence[str],
        runner: Runner = subprocess.run,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.command = tuple(command)
        self.runner = runner
        self.clock = clock
        self.sleep = sleep

    def run(self, *args: str) -> str:
        completed = self.runner(
            [*self.command, *args], cwd=ROOT, check=False, capture_output=True, text=True
        )
        if completed.returncode != 0:
            # Compose's own messages name containers and states; the command line is left out,
            # since the Compose command may name an env file.
            tail = "\n".join(completed.stderr.strip().splitlines()[-15:])
            raise ComposeError(
                f"docker compose {' '.join(args)} exited with {completed.returncode}:\n{tail}"
            )
        return completed.stdout

    def stop(self, *services: str) -> None:
        self.run("stop", *services)

    def start(self, *services: str) -> None:
        self.run("start", *services)

    def restart(self, *services: str) -> None:
        self.run("restart", *services)

    def up(self, *services: str) -> None:
        """Start the services and return once they are healthy, so recovery starts from there.

        `--wait` fails at once when a container is unhealthy for a moment, as the workers are
        until they reconnect after the broker returns, so it is repeated until it succeeds within
        the deadline (TD-003). Without their dependencies: the one-off migrations and the broker's
        definitions loader are never stopped, and running them again would only slow tests down.
        """
        wait_timeout = str(int(HEALTHY_DEADLINE))
        wait_until(
            lambda: self.run(
                "up", "-d", "--no-deps", "--wait", "--wait-timeout", wait_timeout, *services
            ),
            HEALTHY_DEADLINE,
            done=lambda _: True,
            description=f"{', '.join(services)} up and healthy",
            clock=self.clock,
            sleep=self.sleep,
        )

    def exec(self, service: str, *args: str) -> str:
        return self.run("exec", "-T", service, *args)

    def queue_messages(self) -> dict[str, int]:
        """Messages waiting per queue, read in the broker container with no password (TD-005)."""
        output = self.exec("rabbitmq", "rabbitmqctl", "-q", "list_queues", "name", "messages")
        queues = {}
        for line in output.splitlines():
            name, _, messages = line.rpartition("\t")
            if name and messages.isdigit():
                queues[name] = int(messages)
        return queues


def api_client(stack: Stack) -> ApiClient:
    """A client of the backends behind the stack's web proxy, with one correlation id per client."""
    return ApiClient(stack.base_url, f"system-test-{uuid.uuid4()}")


class WaitTimeout(AssertionError):
    """The expected outcome did not happen in time; the message carries what was seen last."""


def wait_until(
    check: Callable[[], T],
    deadline: float,
    *,
    done: Callable[[T], bool] = bool,
    description: str = "condition",
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Polls `check` until `done` accepts its value, for at most `deadline` seconds (TD-003).

    A check that raises counts as not done, so a service still starting is polled again; the last
    error or value is reported when the deadline passes.
    """
    end = clock() + deadline
    last: Any = None
    while True:
        try:
            value = check()
        except Exception as error:  # reported below if it lasts, polled again
            last = error
        else:
            if done(value):
                return value
            last = value
        if clock() >= end:
            raise WaitTimeout(
                f"{description} not reached within {deadline:.0f} s; last observed: {last!r}"
            )
        sleep(POLL_INTERVAL)


def unhealthy_services(compose: Compose) -> list[str]:
    """The event path's services that are not running and healthy, each with its state."""
    output = compose.run("ps", "--format", "json").strip()
    # Compose prints one JSON object per line; older versions print one array.
    rows = (
        json.loads(output)
        if output.startswith("[")
        else [json.loads(line) for line in output.splitlines() if line.strip()]
    )
    states = {row["Service"]: (row["State"], row.get("Health", "")) for row in rows}
    return [
        f"{service} ({' '.join(filter(None, states.get(service, ('missing',))))})"
        for service in EVENT_PATH_SERVICES
        if states.get(service) != ("running", "healthy")
    ]


def wait_for_healthy_stack(compose: Compose, *, deadline: float = HEALTHY_DEADLINE) -> None:
    wait_until(
        lambda: unhealthy_services(compose),
        deadline,
        done=lambda unhealthy: not unhealthy,
        description="every service of the event path running and healthy",
    )


# --- seeding through the public APIs (TD-004) ---------------------------------------------------


@dataclass(frozen=True)
class Departures:
    """The two departures of a test's schedule, as UTC instants, and the schedule's window."""

    next: datetime
    later: datetime
    valid_from: date
    valid_to: date

    def local_times(self) -> list[str]:
        return sorted({f"{at.astimezone(LISBON):%H:%M}" for at in (self.next, self.later)})


def plan_departures(now: datetime) -> Departures:
    """The first whole minute at least NEXT_DEPARTURE_LEAD after `now`, and one an hour later.

    Near midnight either can fall on the next service day, which the window, from today in Lisbon
    for a week, covers; its trip then runs past midnight through travel time (NFR-DAT-03).
    """
    if now.tzinfo is None:
        raise ValueError("plan_departures needs an aware instant")
    earliest = (now + NEXT_DEPARTURE_LEAD).astimezone(timezone.utc)
    start = earliest.replace(second=0, microsecond=0)
    if start < earliest:
        start += timedelta(minutes=1)
    valid_from = now.astimezone(LISBON).date()
    return Departures(
        next=start,
        later=start + LATER_DEPARTURE_GAP,
        valid_from=valid_from,
        valid_to=valid_from + timedelta(days=SCHEDULE_DAYS - 1),
    )


def utc_instant(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def iso_utc(instant: datetime) -> str:
    return instant.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class Network:
    run_id: str
    stop_ids: tuple[str, ...]
    line_id: str
    schedule_id: str
    departures: Departures
    next_trip_id: str
    later_trip_id: str


@dataclass(frozen=True)
class Passenger:
    email: str
    password: str = field(repr=False)
    token: str = field(repr=False)


def sign_in_staff(client: ApiClient, stack: Stack) -> str:
    return sign_in(client, stack.staff_email, stack.staff_password)


def seed_network(
    client: ApiClient, staff: str, *, now: Callable[[], datetime] | None = None
) -> Network:
    """Three stops, a line through them and a published schedule with two departures (TD-004)."""
    run_id = uuid.uuid4().hex[:8]
    stop_ids = tuple(
        client.post(
            "core",
            "/api/v1/admin/stops",
            body={
                "name": f"System {run_id} stop {index + 1}",
                "latitude": 38.70 + index / 100,
                "longitude": -9.10 - index / 100,
            },
            token=staff,
        )["stop_id"]
        for index in range(len(TRAVEL_MINUTES))
    )
    line_id = client.post(
        "core",
        "/api/v1/admin/lines",
        body={
            "code": f"SYS-{run_id}",
            "name": f"System {run_id}",
            "stops": [
                {"stop_id": stop_id, "travel_minutes": travel}
                for stop_id, travel in zip(stop_ids, TRAVEL_MINUTES)
            ],
        },
        token=staff,
    )["line_id"]
    departures = plan_departures((now or (lambda: datetime.now(timezone.utc)))())
    schedule_id = client.post(
        "core",
        "/api/v1/admin/schedules",
        body={
            "line_id": line_id,
            "name": f"System {run_id}",
            "days_of_week": [1, 2, 3, 4, 5, 6, 7],
            "valid_from": departures.valid_from.isoformat(),
            "valid_to": departures.valid_to.isoformat(),
            "priority": 0,
            "trips": [
                {"departure": departure, "capacity": CAPACITY}
                for departure in departures.local_times()
            ],
        },
        token=staff,
    )["schedule_id"]
    client.post(
        "core",
        f"/api/v1/admin/schedules/{schedule_id}/publication",
        token=staff,
        timeout=PUBLICATION_TIMEOUT,
    )
    trips = line_trips(client, line_id)
    starts = {utc_instant(trip["stops"][0]["scheduled_at"]): trip["trip_id"] for trip in trips}
    missing = [f"{iso_utc(i)}" for i in (departures.next, departures.later) if i not in starts]
    if missing:
        raise AssertionError(
            f"the publication generated no trip departing at {', '.join(missing)}; "
            f"generated: {sorted(iso_utc(start) for start in starts)[:4]}"
        )
    return Network(
        run_id=run_id,
        stop_ids=stop_ids,
        line_id=line_id,
        schedule_id=schedule_id,
        departures=departures,
        next_trip_id=starts[departures.next],
        later_trip_id=starts[departures.later],
    )


def line_trips(client: ApiClient, line_id: str) -> list[dict]:
    trips: list[dict] = []
    path = f"/api/v1/trips?line_id={line_id}&limit=500"
    while True:
        page = client.get("core", path)
        trips += page["items"]
        if not page["next_cursor"]:
            return trips
        path = f"/api/v1/trips?line_id={line_id}&limit=500&cursor={page['next_cursor']}"


def register_passenger(client: ApiClient, run_id: str) -> Passenger:
    email = f"system-{run_id}-{uuid.uuid4().hex[:8]}@example.org"
    password = uuid.uuid4().hex
    client.post(
        "core",
        "/api/v1/accounts",
        body={"email": email, "password": password, "display_name": "System test"},
    )
    return Passenger(email=email, password=password, token=sign_in(client, email, password))


def follow_line(client: ApiClient, passenger: Passenger, line_id: str) -> None:
    """A passenger who never set preferences gets every event type (notification TD-003)."""
    client.post(
        "notification",
        "/api/v1/subscriptions",
        body={"target_type": "line", "target_id": line_id},
        token=passenger.token,
    )


def create_ticket_type(client: ApiClient, staff: str, run_id: str) -> str:
    ticket_type = client.post(
        "ticketing",
        "/api/v1/admin/ticket-types",
        body={
            "name": f"System {run_id}",
            "price": {"amount": 160, "currency": "EUR"},
            "validity_minutes": 90,
            "permitted_journeys": 1,
            "conditions": "System test ticket.",
            "active": True,
        },
        token=staff,
        idempotency_key=str(uuid.uuid4()),
    )
    return ticket_type["ticket_type_id"]


def register_disruption(
    client: ApiClient, staff: str, network: Network, *, with_status: bool = False
) -> Any:
    """A cancellation of the test's line in a window after its trips, so no trip changes.

    Returns the disruption, or `(status, disruption)` with `with_status`.
    """
    starts_at = network.departures.later + timedelta(hours=3)
    return client.post(
        "core",
        "/api/v1/admin/disruptions",
        body={
            "type": "cancellation",
            "description": f"System test {network.run_id}",
            "starts_at": iso_utc(starts_at),
            "ends_at": iso_utc(starts_at + timedelta(minutes=30)),
            "line_ids": [network.line_id],
        },
        token=staff,
        idempotency_key=str(uuid.uuid4()),
        with_status=with_status,
    )


def disruption_notifications(
    client: ApiClient, passenger: Passenger, disruption_id: str
) -> list[dict]:
    """The passenger's notifications of that disruption's registration (TD-005)."""
    items = client.get("notification", "/api/v1/notifications?limit=100", token=passenger.token)[
        "items"
    ]
    return [
        item
        for item in items
        if item["change_type"] == "core.disruption.registered"
        and item["snapshot"].get("disruption_id") == disruption_id
    ]
