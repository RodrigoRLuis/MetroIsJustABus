"""Core's background worker with fake tasks (add-event-publishing TD-001). No real sleep or clock:
the tests drive `run_once` with the times they choose.

Requirements: NFR-AVL-02, NFR-AVL-04, NFR-OBS-04, NFR-COM-05.
"""

import json
import logging
import os
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from pika.exceptions import AMQPConnectionError

from core import worker as worker_module
from core.audit.anonymise import AuditAnonymisation
from core.database import DependencyUnavailable
from core.network.model import ConcurrentChange
from core.trip_window import TripWindow
from core.worker import Worker, main
from platform_common.runtime import JsonFormatter
from testsupport.worker import drive

T0 = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
OUTAGES = (DependencyUnavailable, AMQPConnectionError)


class FakeTask:
    """Its runs follow a script: True or False is the run's answer, an exception its failure.
    Once the script is used up, every run answers `default`."""

    def __init__(self, name, interval, script=(), default=False):
        self.name = name
        self.interval = interval
        self.expected_errors = OUTAGES
        self.script = list(script)
        self.default = default
        self.runs: list[datetime] = []

    def run_once(self, now):
        self.runs.append(now)
        outcome = self.script.pop(0) if self.script else self.default
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


class AlwaysFailing(FakeTask):
    def run_once(self, now):
        self.runs.append(now)
        raise AMQPConnectionError("amqp://core:secret@rabbitmq:5672/")


def relay(**kwargs):
    return FakeTask("outbox-relay", 1, **kwargs)


def purge(**kwargs):
    return FakeTask("outbox-purge", 3600, **kwargs)


def make(tasks, tmp_path, **kwargs) -> Worker:
    return Worker(tasks, lambda: T0, heartbeat_file=tmp_path / "alive", **kwargs)


def offsets(runs) -> list[float]:
    return [(run - T0).total_seconds() for run in runs]


def records(caplog) -> list[dict]:
    return [json.loads(JsonFormatter().format(record)) for record in caplog.records]


def touched(worker: Worker, now: datetime) -> bool:
    """Whether a pass at now touches the heartbeat."""
    os.utime(worker.heartbeat_file, (0, 0))
    worker.run_once(now)
    return worker.heartbeat_file.stat().st_mtime != 0


def test_nfr_avl_02_purge_runs_while_publishing_fails(tmp_path):
    publishing = AlwaysFailing("outbox-relay", 1)
    purging = purge()
    worker = make([publishing, purging], tmp_path)

    drive(worker, T0, until=T0 + timedelta(hours=2))

    # The purge runs on time, every hour, while every publish fails.
    assert offsets(purging.runs) == [0, 3600, 7200]
    # Publishing keeps retrying on its own backoff, every 8 s once it reaches it.
    gaps = [b - a for a, b in zip(offsets(publishing.runs), offsets(publishing.runs)[1:])]
    assert gaps[:4] == [1, 2, 4, 8]
    assert set(gaps[4:]) == {8}
    assert offsets(publishing.runs)[-1] > 7190


def test_nfr_avl_04_task_error_does_not_stop_other_tasks(tmp_path, caplog):
    purging = purge(script=[RuntimeError("row 42 holds secret data")])
    publishing = relay()
    worker = make([purging, publishing], tmp_path)

    with caplog.at_level(logging.INFO, logger="core.worker"):
        drive(worker, T0, until=T0 + timedelta(seconds=3))

    # A bug is logged at once at error level, with the task's name and the error's class only.
    [failure] = [
        record for record in records(caplog)
        if record["message"].startswith("Task outbox-purge failed")
    ]
    assert failure["level"] == "ERROR"
    assert failure["component"] == "core"
    assert "outbox-purge" in failure["message"]
    assert "RuntimeError" in failure["message"]
    assert "secret" not in caplog.text
    # Publishing kept running in the same passes, and the purge ran again after its backoff.
    assert offsets(publishing.runs) == [0, 1, 2, 3]
    assert offsets(purging.runs) == [0, 1]
    assert worker.healthy()


def test_nfr_com_05_relay_retries_every_8_s_after_backoff(tmp_path, caplog):
    failure = AMQPConnectionError("refused")
    publishing = relay(script=[failure] * 7 + [False])
    worker = make([publishing], tmp_path)

    with caplog.at_level(logging.INFO, logger="core.worker"):
        drive(worker, T0, until=T0 + timedelta(seconds=40))

    runs = offsets(publishing.runs)
    assert runs[:8] == [0, 1, 3, 7, 15, 23, 31, 39]
    # After the success, back to its 1 s interval.
    assert runs[8:] == [40]
    levels = [
        record["level"] for record in records(caplog)
        if record["message"].startswith("Task outbox-relay failed")
    ]
    # An expected outage is a warning until the task is stuck, then an error.
    assert levels == ["WARNING"] * 4 + ["ERROR"] * 3
    assert "secret" not in caplog.text and "amqp://" not in caplog.text
    assert any("succeeded after 7 failed runs" in record.getMessage() for record in caplog.records)


def test_nfr_obs_04_worker_unhealthy_after_5_failed_runs(tmp_path):
    heartbeat_file = tmp_path / "alive"
    publishing = AlwaysFailing("outbox-relay", 1)
    worker = make([publishing, purge()], tmp_path)

    # The first four failed runs still touch the heartbeat: a short outage is not a stuck worker.
    worker.run_once(T0)
    for at in (1, 3, 7):
        assert touched(worker, T0 + timedelta(seconds=at))
    assert worker.healthy()
    last_touch = heartbeat_file.stat().st_mtime

    # From the 5th, no pass touches it: the healthcheck fails once it is 15 s old.
    assert not touched(worker, T0 + timedelta(seconds=15))
    assert not touched(worker, T0 + timedelta(seconds=23))
    assert not worker.healthy()
    os.utime(heartbeat_file, (last_touch, last_touch))
    assert worker_module.healthy(heartbeat_file, now=lambda: last_touch + 14)
    assert not worker_module.healthy(heartbeat_file, now=lambda: last_touch + 15)
    # The worker keeps running and retrying.
    assert offsets(publishing.runs) == [0, 1, 3, 7, 15, 23]


def test_nfr_obs_04_worker_healthy_again_after_success(tmp_path, monkeypatch):
    heartbeat_file = tmp_path / "alive"
    monkeypatch.setattr(worker_module, "HEARTBEAT_FILE", heartbeat_file)
    publishing = relay(script=[AMQPConnectionError("refused")] * 5 + [False])
    worker = make([publishing], tmp_path)
    for at in (0, 1, 3, 7):
        worker.run_once(T0 + timedelta(seconds=at))
    assert not touched(worker, T0 + timedelta(seconds=15))
    os.utime(heartbeat_file, (0, 0))
    assert main(["--healthcheck"]) == 1

    # The broker is back: the next run publishes and the heartbeat is fresh again.
    worker.run_once(T0 + timedelta(seconds=23))

    assert worker.healthy()
    assert main(["--healthcheck"]) == 0


def test_nfr_obs_04_worker_healthcheck_reports_stale_heartbeat(tmp_path, monkeypatch):
    heartbeat_file = tmp_path / "alive"
    monkeypatch.setattr(worker_module, "HEARTBEAT_FILE", heartbeat_file)
    assert main(["--healthcheck"]) == 1

    # A pass with nothing due is progress too: the heartbeat changes.
    worker = make([purge()], tmp_path)
    worker.run_once(T0)
    worker.run_once(T0 + timedelta(seconds=1))

    assert main(["--healthcheck"]) == 0
    touched_at = heartbeat_file.stat().st_mtime
    assert worker_module.healthy(heartbeat_file, now=lambda: touched_at + 14)
    assert not worker_module.healthy(heartbeat_file, now=lambda: touched_at + 15)


def test_nfr_avl_04_worker_needs_its_configuration(monkeypatch, capsys):
    # main() configures logging on the root logger; give it a copy of the handlers to replace.
    root = logging.getLogger()
    monkeypatch.setattr(root, "handlers", list(root.handlers))
    monkeypatch.delenv("CORE_DATABASE_URL", raising=False)
    monkeypatch.setenv("RABBITMQ_URL", "amqp://core:secret@rabbitmq:5672/")
    assert main([]) == 1
    first = capsys.readouterr().err

    monkeypatch.setenv("CORE_DATABASE_URL", "postgresql://core:secret@core-db/core_db")
    monkeypatch.delenv("RABBITMQ_URL")
    assert main([]) == 1
    second = capsys.readouterr().err

    assert json.loads(first)["level"] == "ERROR"
    assert "CORE_DATABASE_URL" in first
    assert "RABBITMQ_URL" in second
    # The variable is named, never a value.
    assert "secret" not in first + second


def test_nfr_avl_04_worker_stops_after_current_task(tmp_path):
    stop = threading.Event()
    waits: list[float] = []

    class StopsDuringRun(FakeTask):
        def run_once(self, now):
            if len(self.runs) == 2:
                stop.set()  # SIGTERM while this task runs
            return super().run_once(now)

    first = StopsDuringRun("first", 1)
    second = FakeTask("second", 1)
    worker = Worker(
        [first, second],
        lambda: T0 + timedelta(seconds=sum(waits)),
        stop=stop,
        wait=waits.append,
        heartbeat_file=tmp_path / "alive",
    )

    assert worker.run() == 0

    assert waits == [1.0, 1.0]
    # The running task finished its run; the next task of that pass was not started.
    assert len(first.runs) == 3
    assert len(second.runs) == 2


def test_nfr_avl_02_task_with_more_work_runs_again_without_waiting(tmp_path):
    publishing = relay(script=[True, True, False])
    worker = make([publishing], tmp_path)

    worker.run_once(T0)
    assert worker.seconds_to_wait(T0) == 0
    worker.run_once(T0)
    worker.run_once(T0)

    assert worker.seconds_to_wait(T0) == 1.0
    assert len(publishing.runs) == 3


def test_nfr_obs_04_worker_waits_at_most_1_s(tmp_path):
    # The heartbeat stays fresh and a stop is seen although the only task is due in an hour.
    worker = make([purge()], tmp_path)
    worker.run_once(T0)

    assert worker.next_due(T0) == T0 + timedelta(hours=1)
    assert worker.seconds_to_wait(T0) == 1.0


# The audit anonymisation (add-history-and-audit TD-006) ------------------------------------------


def test_nfr_dat_01_anonymise_failure_does_not_stop_other_tasks(tmp_path, caplog):
    attempts: list[str] = []

    @contextmanager
    def database_down():
        attempts.append("connect")
        raise DependencyUnavailable("The core database is unavailable.")
        yield  # pragma: no cover

    anonymising = AuditAnonymisation(database_down)
    publishing, purging = relay(), purge()
    worker = make([publishing, purging, anonymising], tmp_path)

    with caplog.at_level(logging.INFO, logger="core.worker"):
        drive(worker, T0, until=T0 + timedelta(seconds=14))

    # An outage the task expects: a warning, and a retry on its own 1, 2, 4 s backoff (at 0, 1,
    # 3 and 7 s), not a day later.
    assert len(attempts) == 4
    failures = [r for r in records(caplog) if r["message"].startswith("Task audit-anonymise")]
    assert [record["level"] for record in failures] == ["WARNING"] * 4
    # Publishing ran every second all the while, and the purge on time.
    assert offsets(publishing.runs) == list(range(15))
    assert offsets(purging.runs) == [0]


def built_tasks(monkeypatch) -> list:
    """The tasks `main` hands the worker, without starting it."""
    built: list[list] = []

    class CapturingWorker:
        def __init__(self, tasks, clock, **kwargs):
            built.append(list(tasks))

        def run(self):
            return 0

    monkeypatch.setattr(worker_module, "Worker", CapturingWorker)
    monkeypatch.setattr(worker_module, "install_signal_handlers", lambda stop: None)
    monkeypatch.setattr(worker_module, "configure_logging", lambda component: None)
    monkeypatch.setenv("CORE_DATABASE_URL", "postgresql://core:secret@core-db/core_db")
    monkeypatch.setenv("RABBITMQ_URL", "amqp://core:secret@rabbitmq:5672/")

    assert main([]) == 0

    [tasks] = built
    return tasks


def test_nfr_dat_01_worker_runs_the_anonymisation_daily(monkeypatch):
    tasks = built_tasks(monkeypatch)

    assert tasks[-1].name == "audit-anonymise"
    assert tasks[-1].interval == 24 * 3600


def test_worker_runs_trip_window_after_relay(monkeypatch):
    # FR-NET-03, NFR-PRF-03 (add-rolling-trip-generation TD-002): right after the relay, so the
    # relay runs between two lines and publishes the generated trips' events at once.
    tasks = built_tasks(monkeypatch)

    assert [task.name for task in tasks] == [
        "outbox-relay", "trip-window", "outbox-purge", "audit-anonymise"
    ]
    window = tasks[1]
    assert isinstance(window, TripWindow)
    assert window.interval == 3600
    assert set(window.expected_errors) == {DependencyUnavailable, ConcurrentChange}
