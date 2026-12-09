"""The audit writer, without a database.

Requirements: FR-HIS-03; decisions TD-001, TD-004 and TD-005 of add-history-and-audit.
"""

import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

import psycopg
import pytest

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
    assert set(found) <= {"audit/anonymise.py"}, found
    if found:
        assert found["audit/anonymise.py"] == 1
        statement = ANONYMISATION.read_text()
        assignment = re.search(r"UPDATE\s+audit_entries\s+SET\s+(.*?)\s+WHERE", statement, re.S)
        assert assignment and assignment.group(1) == "actor_account_id = NULL"
