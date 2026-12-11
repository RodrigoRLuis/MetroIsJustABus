"""Unit tests for the system tests' support: guard, Compose, waiting and the client's status.

Change: verify-broker-failure-recovery TD-001, TD-002, TD-003, TD-004, TD-005, TD-006.

Requirements: NFR-TST-06, NFR-DEP-02, NFR-DAT-03.
"""

import json
import subprocess
from datetime import date, datetime, timezone

import pytest

from infra.demo.client import ApiClient
from testsupport.system import (
    DEFAULT_BASE_URL,
    LISBON,
    Compose,
    ComposeError,
    WaitTimeout,
    load_stack,
    plan_departures,
    unhealthy_services,
    wait_until,
)

STAFF_PASSWORD = "staff-secret-password"
ENVIRON = {
    "SYSTEM_TEST_COMPOSE": "docker compose --env-file .env -p metro-system",
    "SYSTEM_TEST_DISPOSABLE_STACK": "yes",
    "SYSTEM_TEST_STAFF_EMAIL": "staff@system.test",
    "SYSTEM_TEST_STAFF_PASSWORD": STAFF_PASSWORD,
}


# --- guard (TD-002) ---------------------------------------------------------------------------


@pytest.mark.parametrize("compose", [None, "", "   "])
def test_nfr_tst_06_system_tests_skip_without_stack(compose):
    environ = {name: value for name, value in ENVIRON.items() if name != "SYSTEM_TEST_COMPOSE"}
    if compose is not None:
        environ["SYSTEM_TEST_COMPOSE"] = compose

    with pytest.raises(pytest.skip.Exception, match="SYSTEM_TEST_COMPOSE"):
        load_stack(environ)


@pytest.mark.parametrize(
    "change, variable",
    [
        ({"SYSTEM_TEST_DISPOSABLE_STACK": None}, "SYSTEM_TEST_DISPOSABLE_STACK"),
        ({"SYSTEM_TEST_DISPOSABLE_STACK": "true"}, "SYSTEM_TEST_DISPOSABLE_STACK"),
        ({"SYSTEM_TEST_BASE_URL": "https://metro.example.org"}, "SYSTEM_TEST_BASE_URL"),
        ({"SYSTEM_TEST_BASE_URL": "http://10.0.0.5:8080"}, "SYSTEM_TEST_BASE_URL"),
        ({"SYSTEM_TEST_STAFF_PASSWORD": None}, "SYSTEM_TEST_STAFF_PASSWORD"),
    ],
)
def test_nfr_tst_06_system_tests_refuse_non_disposable_stack(change, variable):
    environ = dict(ENVIRON)
    for name, value in change.items():
        if value is None:
            environ.pop(name)
        else:
            environ[name] = value

    with pytest.raises(pytest.fail.Exception) as failed:
        load_stack(environ)

    assert variable in str(failed.value)
    assert STAFF_PASSWORD not in str(failed.value)


def test_nfr_tst_06_system_stack_defaults_to_local_proxy():
    stack = load_stack(ENVIRON)

    assert stack.compose == ("docker", "compose", "--env-file", ".env", "-p", "metro-system")
    assert stack.base_url == DEFAULT_BASE_URL
    assert STAFF_PASSWORD not in repr(stack)


def test_nfr_tst_06_system_stack_accepts_localhost_base_url():
    stack = load_stack(dict(ENVIRON, SYSTEM_TEST_BASE_URL="http://localhost:18080/"))

    assert stack.base_url == "http://localhost:18080"


# --- Compose wrapper (TD-001, TD-005) ---------------------------------------------------------


class RecordingRunner:
    def __init__(self, stdout: str = "") -> None:
        self.calls = []
        self.stdout = stdout

    def __call__(self, args, **options):
        self.calls.append((args, options))
        return subprocess.CompletedProcess(args, 0, stdout=self.stdout, stderr="")


def test_nfr_tst_06_compose_waits_for_healthy_services():
    runner = RecordingRunner()
    compose = Compose(("docker", "compose", "-p", "metro-system"), runner)

    compose.stop("notification-worker")
    compose.up("notification-worker")

    assert [args for args, _ in runner.calls] == [
        ["docker", "compose", "-p", "metro-system", "stop", "notification-worker"],
        [
            "docker",
            "compose",
            "-p",
            "metro-system",
            "up",
            "-d",
            "--no-deps",
            "--wait",
            "--wait-timeout",
            "180",
            "notification-worker",
        ],
    ]


def test_nfr_tst_06_failed_compose_command_reports_its_output():
    def failing(args, **options):
        return subprocess.CompletedProcess(args, 1, stdout="", stderr="container x is unhealthy\n")

    compose = Compose(("docker", "compose", "--env-file", ".env"), failing)

    with pytest.raises(ComposeError) as failed:
        compose.stop("rabbitmq")

    message = str(failed.value)
    assert "exited with 1" in message
    assert "container x is unhealthy" in message
    assert ".env" not in message


def test_nfr_tst_06_compose_up_repeats_while_a_container_is_briefly_unhealthy():
    time = FakeTime()
    exit_codes = iter([1, 1, 0])

    def runner(args, **options):
        code = next(exit_codes)
        return subprocess.CompletedProcess(args, code, stdout="", stderr="worker is unhealthy\n")

    Compose(("docker", "compose"), runner, clock=time.clock, sleep=time.sleep).up("core-worker")

    assert time.sleeps == [1.0, 1.0]


def test_nfr_tst_06_compose_up_gives_up_at_the_deadline_with_compose_error():
    time = FakeTime()

    def runner(args, **options):
        return subprocess.CompletedProcess(args, 1, stdout="", stderr="worker is unhealthy\n")

    compose = Compose(("docker", "compose"), runner, clock=time.clock, sleep=time.sleep)

    with pytest.raises(WaitTimeout, match="worker is unhealthy") as timed_out:
        compose.up("notification-worker")

    assert "within 180 s" in str(timed_out.value)


def test_nfr_tst_06_queue_messages_read_inside_broker_container():
    runner = RecordingRunner("notification.core-events.v1\t1\nticketing.core-events.v1\t0\n")
    compose = Compose(("docker", "compose"), runner)

    queues = compose.queue_messages()

    assert queues == {"notification.core-events.v1": 1, "ticketing.core-events.v1": 0}
    assert runner.calls[0][0] == [
        "docker",
        "compose",
        "exec",
        "-T",
        "rabbitmq",
        "rabbitmqctl",
        "-q",
        "list_queues",
        "name",
        "messages",
    ]


# --- waiting with a deadline (TD-003) ---------------------------------------------------------


class FakeTime:
    """A monotonic clock that only moves when the code under test sleeps."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def test_nfr_tst_06_wait_until_reports_last_value_on_deadline():
    time = FakeTime()
    values = iter(range(100))

    with pytest.raises(WaitTimeout) as timed_out:
        wait_until(
            lambda: next(values),
            5,
            done=lambda value: value > 50,
            description="notifications for the disruption",
            clock=time.clock,
            sleep=time.sleep,
        )

    message = str(timed_out.value)
    assert "notifications for the disruption" in message
    assert "within 5 s" in message
    assert "last observed: 5" in message
    assert time.sleeps == [1.0] * 5


def test_nfr_tst_06_wait_until_returns_once_done_and_polls_through_errors():
    time = FakeTime()
    outcomes = iter([ConnectionError("proxy 502"), 0, 1])

    def check():
        outcome = next(outcomes)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    result = wait_until(
        check, 60, done=lambda value: value == 1, clock=time.clock, sleep=time.sleep
    )

    assert result == 1
    assert time.now == 2.0


def test_nfr_tst_06_wait_until_reports_last_error():
    time = FakeTime()

    def check():
        raise ConnectionError("proxy 502")

    with pytest.raises(WaitTimeout, match="proxy 502"):
        wait_until(check, 2, clock=time.clock, sleep=time.sleep)


# --- the shared client's status codes (TD-001) ------------------------------------------------


class StubResponse:
    def __init__(self, status: int, body: bytes) -> None:
        self.status = status
        self.body = body

    def read(self) -> bytes:
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def test_nfr_tst_06_api_client_returns_status_on_request():
    responses = iter(
        [
            StubResponse(201, json.dumps({"ticket_id": "t-1"}).encode()),
            StubResponse(201, json.dumps({"ticket_id": "t-1"}).encode()),
            StubResponse(204, b""),
        ]
    )
    client = ApiClient("http://127.0.0.1:8080", "run-id", lambda request, timeout: next(responses))

    assert client.post("ticketing", "/api/v1/purchases", with_status=True) == (
        201,
        {"ticket_id": "t-1"},
    )
    assert client.post("ticketing", "/api/v1/purchases") == {"ticket_id": "t-1"}
    assert client.post("notification", "/api/v1/notifications/read", with_status=True) == (
        204,
        None,
    )


# --- healthy stack (TD-006) -------------------------------------------------------------------


def test_nfr_tst_06_stopped_or_starting_services_are_reported():
    rows = [
        {"Service": "web", "State": "running", "Health": "healthy"},
        {"Service": "core", "State": "running", "Health": "healthy"},
        {"Service": "core-worker", "State": "running", "Health": "healthy"},
        {"Service": "rabbitmq", "State": "running", "Health": "starting"},
        {"Service": "ticketing", "State": "running", "Health": "healthy"},
        {"Service": "notification", "State": "running", "Health": "healthy"},
        {"Service": "loki", "State": "running", "Health": ""},
    ]
    runner = RecordingRunner("\n".join(json.dumps(row) for row in rows))

    unhealthy = unhealthy_services(Compose(("docker", "compose"), runner))

    assert unhealthy == ["rabbitmq (running starting)", "notification-worker (missing)"]
    assert runner.calls[0][0] == ["docker", "compose", "ps", "--format", "json"]


# --- departures of the seeded schedule (TD-004) -----------------------------------------------


@pytest.mark.parametrize(
    "now, next_local, later_local, service_days",
    [
        # Winter, Lisbon on UTC: 23:58:30 plus two minutes is past midnight.
        (
            datetime(2026, 12, 10, 23, 58, 30, tzinfo=timezone.utc),
            "00:01",
            "01:01",
            (date(2026, 12, 11), date(2026, 12, 11)),
        ),
        # Summer, Lisbon on UTC+1: only the later departure crosses midnight.
        (
            datetime(2026, 7, 15, 22, 57, tzinfo=timezone.utc),
            "23:59",
            "00:59",
            (date(2026, 7, 15), date(2026, 7, 16)),
        ),
    ],
)
def test_nfr_dat_03_departures_roll_over_to_next_service_day(
    now, next_local, later_local, service_days
):
    departures = plan_departures(now)

    assert f"{departures.next.astimezone(LISBON):%H:%M}" == next_local
    assert f"{departures.later.astimezone(LISBON):%H:%M}" == later_local
    assert sorted(departures.local_times()) == sorted({next_local, later_local})
    days = (departures.next.astimezone(LISBON).date(), departures.later.astimezone(LISBON).date())
    assert days == service_days
    assert departures.valid_from == now.astimezone(LISBON).date()
    assert all(departures.valid_from <= day <= departures.valid_to for day in days)


def test_nfr_dat_03_next_departure_is_a_whole_minute_at_least_two_minutes_ahead():
    exact = plan_departures(datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc))
    rounded = plan_departures(datetime(2026, 12, 10, 10, 0, 0, 1, tzinfo=timezone.utc))

    assert exact.next == datetime(2026, 12, 10, 10, 2, tzinfo=timezone.utc)
    assert rounded.next == datetime(2026, 12, 10, 10, 3, tzinfo=timezone.utc)
    assert (rounded.later - rounded.next).total_seconds() == 3600


def test_nfr_dat_03_departures_need_an_aware_instant():
    with pytest.raises(ValueError):
        plan_departures(datetime(2026, 12, 10, 10, 0))
