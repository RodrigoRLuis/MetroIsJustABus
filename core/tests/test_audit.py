"""The audit writer and the anonymisation, without a database.

Requirements: FR-HIS-03, NFR-DAT-01, NFR-SEC-06; decisions TD-001, TD-004, TD-005 and TD-006 of
add-history-and-audit.
"""

import logging
import re
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest

from core.audit.anonymise import AuditAnonymisation, cutoff
from core.audit.log import AuditLog
from core.database import DependencyUnavailable

ACTOR = uuid.UUID("0b7f3d52-6c1e-4f0a-9d8b-2e4c6a8f1b3d")
STOP_ID = uuid.UUID("738985b6-f41c-4484-8e96-2bc80d79c5bf")
NOW = datetime(2026, 12, 8, 9, 0, tzinfo=timezone.utc)
SNAPSHOT = {"stop_id": str(STOP_ID), "name": "Rato", "status": "active"}


class RecordingConnection:
    def __init__(self, error: Exception | None = None):
        self.error = error
        self.statements: list[tuple[str, tuple]] = []

    def execute(self, statement: str, params: tuple) -> None:
        if self.error is not None:
            raise self.error
        self.statements.append((statement, params))


def test_fr_his_03_record_stores_actor_snapshot_and_correlation():
    connection = RecordingConnection()

    AuditLog(connection, ACTOR).record("stop", STOP_ID, "created", SNAPSHOT, NOW, "cid-1")

    ((statement, params),) = connection.statements
    assert "INSERT INTO audit_entries" in statement
    occurred_at, actor, entity_type, entity_id, action, correlation_id, snapshot = params
    assert (occurred_at, actor, entity_type, entity_id, action, correlation_id) == (
        NOW, str(ACTOR), "stop", str(STOP_ID), "created", "cid-1",
    )
    assert snapshot.obj == SNAPSHOT


@pytest.mark.parametrize(
    "error",
    [psycopg.errors.InsufficientPrivilege("permission denied"), psycopg.OperationalError("gone")],
    ids=["privilege", "connection"],
)
def test_fr_his_03_record_failure_is_dependency_unavailable(error):
    connection = RecordingConnection(error)

    with pytest.raises(DependencyUnavailable):
        AuditLog(connection, ACTOR).record("stop", STOP_ID, "created", SNAPSHOT, NOW, "cid-1")


CORE = Path(__file__).resolve().parents[1]
UPDATE_AUDIT = re.compile(r"\bUPDATE\s+audit_entries\b", re.IGNORECASE)
ANONYMISATION = CORE / "audit" / "anonymise.py"


def test_fr_his_03_only_anonymisation_updates_audit_entries():
    """TD-004: the column grant would let core_app set the actor to any value, so the only
    statement in core's code that updates audit_entries is the anonymisation, and it sets the
    actor to null and nothing else. Tests are left out: they update it to prove the privileges."""
    found = {
        path.relative_to(CORE).as_posix(): len(UPDATE_AUDIT.findall(path.read_text()))
        for path in sorted(CORE.rglob("*"))
        if path.suffix in {".py", ".sql"} and "tests" not in path.relative_to(CORE).parts
        and UPDATE_AUDIT.search(path.read_text())
    }
    assert found == {"audit/anonymise.py": 1}, found
    statement = ANONYMISATION.read_text()
    assignment = re.search(r"UPDATE\s+audit_entries\s+SET\s+(.*?)\s+WHERE", statement, re.S)
    assert assignment and assignment.group(1) == "actor_account_id = NULL"


# Anonymisation after two years (NFR-DAT-01, NFR-SEC-06; TD-006) ----------------------------------


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        ("2026-12-09T03:00:00+00:00", "2024-12-09T03:00:00+00:00"),
        # Leap day: 2026 has no 29 February, so two calendar years back is the 28th.
        ("2028-02-29T12:00:00+00:00", "2026-02-28T12:00:00+00:00"),
        # The day after the leap day maps to the same date.
        ("2028-03-01T00:00:00+00:00", "2026-03-01T00:00:00+00:00"),
        ("2030-02-28T23:00:00+00:00", "2028-02-28T23:00:00+00:00"),
        # An instant with an offset is converted to UTC first: 00:30+01:00 on 1 January is
        # 31 December 23:30Z, in the year before.
        ("2027-01-01T00:30:00+01:00", "2024-12-31T23:30:00+00:00"),
    ],
)
def test_nfr_dat_01_cutoff_two_calendar_years_utc(now, expected):
    result = cutoff(datetime.fromisoformat(now))

    assert result == datetime.fromisoformat(expected)
    assert result.utcoffset() == timedelta(0)


class FakeAuditTable:
    """audit_entries as {id: (occurred_at, actor)}; each connection is a transaction that commits
    on its own, and runs the batch statement's predicate."""

    def __init__(self, rows):
        self.rows = dict(rows)
        self.batches: list[int] = []
        self.fail_on_batch: int | None = None

    @contextmanager
    def connect(self):
        yield self

    def execute(self, statement, params):
        if self.fail_on_batch == len(self.batches):
            raise DependencyUnavailable("The core database did not answer in time.")
        due = sorted(
            (occurred_at, entry_id)
            for entry_id, (occurred_at, actor) in self.rows.items()
            if occurred_at < params["cutoff"] and actor is not None
        )[: params["limit"]]
        for occurred_at, entry_id in due:
            self.rows[entry_id] = (occurred_at, None)
        self.batches.append(len(due))
        return SimpleNamespace(rowcount=len(due))


def old_entries(count: int, now: datetime) -> dict:
    two_years = cutoff(now)
    return {index: (two_years - timedelta(minutes=index + 1), ACTOR) for index in range(count)}


def test_nfr_dat_01_anonymise_batches_until_done(caplog):
    now = datetime(2026, 12, 9, 3, 0, tzinfo=timezone.utc)
    table = FakeAuditTable(old_entries(12, now))
    table.rows["recent"] = (now - timedelta(days=1), ACTOR)

    with caplog.at_level(logging.INFO, logger="core.audit.anonymise"):
        more = AuditAnonymisation(table.connect, batch_size=5).run_once(now)

    # One transaction per batch, until a short one; nothing left for another run.
    assert table.batches == [5, 5, 2]
    assert more is False
    assert table.rows.pop("recent") == (now - timedelta(days=1), ACTOR)
    assert {actor for _, actor in table.rows.values()} == {None}
    [line] = caplog.records
    assert line.getMessage() == (
        "Anonymised the actor of 12 audit entries before 2024-12-09T03:00:00Z."
    )

    # A second run finds nothing: entries already null no longer match.
    AuditAnonymisation(table.connect, batch_size=5).run_once(now)
    assert table.batches[3:] == [0]


def test_nfr_dat_01_anonymise_failure_keeps_committed_batches():
    now = datetime(2026, 12, 9, 3, 0, tzinfo=timezone.utc)
    table = FakeAuditTable(old_entries(12, now))
    table.fail_on_batch = 1
    task = AuditAnonymisation(table.connect, batch_size=5)

    with pytest.raises(DependencyUnavailable):
        task.run_once(now)
    assert sum(actor is None for _, actor in table.rows.values()) == 5

    table.fail_on_batch = None
    task.run_once(now)
    assert {actor for _, actor in table.rows.values()} == {None}


def test_nfr_dat_01_anonymise_stops_between_batches():
    now = datetime(2026, 12, 9, 3, 0, tzinfo=timezone.utc)
    table = FakeAuditTable(old_entries(12, now))
    stop_after_first = iter([False, True])

    AuditAnonymisation(
        table.connect, batch_size=5, stopping=lambda: next(stop_after_first)
    ).run_once(now)

    assert table.batches == [5]
