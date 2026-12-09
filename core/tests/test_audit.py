"""The audit writer, without a database.

Requirements: FR-HIS-03; decisions TD-001 and TD-005 of add-history-and-audit.
"""

import uuid
from datetime import datetime, timezone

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
