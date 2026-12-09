"""Helpers for core's endpoint tests against a real database: requests that build the network,
reading the outbox, and running two core transactions in a fixed order (TD-007 race tests)."""

import threading
from collections.abc import Callable
from typing import Any

import psycopg
import pytest

from platform_common.runtime import utc_instant
from testsupport import contracts

STOPS = "/api/v1/admin/stops"
LINES = "/api/v1/admin/lines"
CORRELATION_ID = "3c0a6f9e-2b7d-4e51-8a3f-9d6c1b2e4f70"
# The actor of staff writes that tests call on a service directly, without a request.
TEST_ACTOR = "5e0f9a1b-3c2d-4e6f-8a7b-9c0d1e2f3a4b"
AUDIT_ENTRY_SCHEMA = contracts.uri(contracts.CONTRACTS / "schemas" / "audit-entry-v1.schema.json")


def event_schema(event_type: str) -> str:
    """Schema of the version core writes, which is the latest one (network events are at v2)."""
    paths = (contracts.CONTRACTS / "events").glob(f"{event_type}-v*.schema.json")
    return contracts.uri(max(paths, key=_schema_version))


def _schema_version(path) -> int:
    return int(path.name.removesuffix(".schema.json").rsplit("-v", 1)[1])


def assert_error(response, status: int, code: str) -> None:
    assert response.status_code == status, response.get_data(as_text=True)
    assert response.json["error"]["code"] == code


def events(owner, event_type: str | None = None) -> list[dict]:
    rows = owner.execute(
        "SELECT event_id, event_type, event_version, occurred_at, producer, correlation_id, data"
        " FROM outbox_events"
        + (" WHERE event_type = %s" if event_type else "")
        + " ORDER BY occurred_at, event_type",
        (event_type,) if event_type else (),
    ).fetchall()
    return [
        {
            "event_id": str(row[0]),
            "event_type": row[1],
            "event_version": row[2],
            "occurred_at": utc_instant(row[3]),
            "producer": row[4],
            "correlation_id": row[5],
            "data": row[6],
        }
        for row in rows
    ]


def audit_entries(owner, entity_id: str | None = None) -> list[dict]:
    """Stored audit entries in the shape of audit-entry-v1, oldest first; each is checked against
    the schema here, so no test can forget it."""
    rows = owner.execute(
        "SELECT audit_entry_id, occurred_at, actor_account_id, entity_type, entity_id, action,"
        " correlation_id, snapshot FROM audit_entries"
        + (" WHERE entity_id = %s" if entity_id else "")
        + " ORDER BY occurred_at, audit_entry_id",
        (entity_id,) if entity_id else (),
    ).fetchall()
    entries = [
        {
            "audit_entry_id": str(row[0]),
            "occurred_at": utc_instant(row[1]),
            "actor_account_id": str(row[2]) if row[2] else None,
            "entity_type": row[3],
            "entity_id": str(row[4]),
            "action": row[5],
            "correlation_id": row[6],
            "snapshot": row[7],
        }
        for row in rows
    ]
    for entry in entries:
        assert not contracts.errors(AUDIT_ENTRY_SCHEMA, entry), entry
    return entries


def count(owner, table: str) -> int:
    return owner.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def timed(stop_ids, minutes=None) -> list[dict]:
    """Stops of a line request, 5 minutes apart unless travel times are given."""
    minutes = minutes or [5 * index for index in range(len(stop_ids))]
    return [
        {"stop_id": stop_id, "travel_minutes": value} for stop_id, value in zip(stop_ids, minutes)
    ]


def new_stop(client, headers, name="Rossio", latitude=38.714, longitude=-9.139) -> str:
    response = client.post(
        STOPS, json={"name": name, "latitude": latitude, "longitude": longitude}, headers=headers
    )
    assert response.status_code == 201, response.json
    return response.json["stop_id"]


def new_stops(client, headers, count: int) -> list[str]:
    return [new_stop(client, headers, f"Stop {index}") for index in range(count)]


def new_line(
    client, headers, stop_ids, code="15E", name="Praça do Comércio - Algés", minutes=None
) -> str:
    response = client.post(
        LINES, json={"code": code, "name": name, "stops": timed(stop_ids, minutes)}, headers=headers
    )
    assert response.status_code == 201, response.json
    return response.json["line_id"]


def wait_until_blocked(owner, pid: int) -> None:
    """Poll, without sleeping, until the backend waits for a lock another transaction holds."""
    for _ in range(100_000):
        state = owner.execute(
            "SELECT wait_event_type FROM pg_stat_activity WHERE pid = %s", (pid,)
        ).fetchone()
        if state and state[0] == "Lock":
            return
    pytest.fail("the second transaction never waited for the first one's lock")


def race(
    core_db,
    owner,
    build: Callable[[psycopg.Connection], Any],
    first: Callable[[Any], Any],
    second: Callable[[Any], Any],
) -> tuple[str, str]:
    """Run `first` in an open transaction, start `second` on another connection, and commit
    `first` only once `second` waits for its lock. `build` makes the service of a connection.
    Returns each outcome: "ok" or the error name.

    Plain connections without core's statement timeout, so the wait cannot turn into a 503.
    """
    outcomes = {}

    def run(name, call, connection):
        try:
            call(build(connection))
            connection.commit()
            outcomes[name] = "ok"
        except Exception as error:  # noqa: BLE001 - the outcome is what the test compares
            connection.rollback()
            outcomes[name] = type(error).__name__

    with psycopg.connect(core_db.app_url) as holder, psycopg.connect(core_db.app_url) as racer:
        barrier = threading.Barrier(2)

        def second_side():
            barrier.wait()
            run("second", second, racer)

        thread = threading.Thread(target=second_side)
        thread.start()
        try:
            first(build(holder))
        finally:
            barrier.wait()
        wait_until_blocked(owner, racer.info.backend_pid)
        holder.commit()
        outcomes["first"] = "ok"
        thread.join(timeout=30)
        assert not thread.is_alive()
    return outcomes["first"], outcomes["second"]
