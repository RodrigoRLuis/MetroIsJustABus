"""Core's outbox purge against real PostgreSQL, with core's 150 ms statement timeout
(add-event-publishing TD-004, TD-006).

Requirements: NFR-DAT-01, NFR-AVL-02.
"""

import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from functools import partial

import pytest

from core.database import DependencyUnavailable, connect
from core.outbox import Outbox
from core.outbox_purge import BATCH_SIZE, OutboxPurge
from core.worker import Worker
from testsupport.core_events import core_event
from testsupport.worker import drive

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def core_db(database_factory):
    return database_factory("core")


def append(core_db, event, published_at: datetime | None) -> str:
    with core_db.connect_app() as connection:
        Outbox(connection).append(event)
        connection.execute(
            "UPDATE outbox_events SET published_at = %s WHERE event_id = %s",
            (published_at, event["event_id"]),
        )
    return event["event_id"]


def remaining(core_db) -> set[str]:
    with core_db.connect_owner() as connection:
        return {str(row[0]) for row in connection.execute("SELECT event_id FROM outbox_events")}


def test_nfr_dat_01_purge_keeps_pending_and_recent_events(core_db):
    expired = append(core_db, core_event("core.trip.delayed"), NOW - timedelta(days=8))
    recent = append(core_db, core_event("core.trip.delayed"), NOW - timedelta(days=6))
    pending = append(
        core_db,
        core_event("core.trip.delayed", occurred_at=NOW - timedelta(days=30)),
        None,
    )

    OutboxPurge(partial(connect, core_db.app_url)).run_once(NOW)

    assert expired not in remaining(core_db)
    assert remaining(core_db) == {recent, pending}


@contextmanager
def timed(url: str, durations: list[float]):
    """core.database.connect, timing each statement it runs."""
    with connect(url) as connection:
        execute = connection.execute

        def timed_execute(*args, **kwargs):
            started = time.perf_counter()
            try:
                return execute(*args, **kwargs)
            finally:
                durations.append(time.perf_counter() - started)

        connection.execute = timed_execute
        yield connection


def test_nfr_dat_01_purge_deletes_2500_expired_events_in_batches(core_db):
    with core_db.connect_owner(autocommit=True) as connection:
        connection.execute(
            """
            INSERT INTO outbox_events (event_id, event_type, event_version, occurred_at,
                                       producer, correlation_id, data, published_at)
            SELECT gen_random_uuid(), 'core.trip.cancelled', 1, %(at)s - n * interval '1 second',
                   'core', 'bulk', '{}'::jsonb, %(at)s - n * interval '1 second'
            FROM generate_series(1, 2500) AS n
            """,
            {"at": NOW - timedelta(days=8)},
        )
    pending = append(
        core_db, core_event("core.trip.cancelled", occurred_at=NOW - timedelta(hours=1)), None
    )
    later = core_event("core.trip.cancelled", occurred_at=NOW)
    durations: list[float] = []
    claimed: list[str] = []

    def stopping() -> bool:
        # Between two batches, core commits a change and the relay claims and marks the oldest
        # pending event: neither waits on the purge, which never locks a pending row.
        if len(durations) == 1:
            with core_db.connect_app() as connection:
                connection.execute("SET lock_timeout = '100ms'")
                Outbox(connection).append(later)
            with core_db.connect_app() as connection:
                connection.execute("SET lock_timeout = '100ms'")
                outbox = Outbox(connection)
                event = outbox.claim_next()
                outbox.mark_published(event["event_id"], NOW)
                claimed.append(event["event_id"])
        return False

    purge = OutboxPurge(partial(timed, core_db.app_url, durations), stopping=stopping)
    purge.run_once(NOW)

    # 2,500 in batches of 500, the last one short, all in the one run.
    assert len(durations) == 2500 // BATCH_SIZE + 1
    # Published while the purge ran, and kept: published now, not 7 days ago.
    assert claimed == [pending]
    assert remaining(core_db) == {pending, later["event_id"]}
    slowest = max(durations)
    print(f"Purge of 2500 events: {len(durations)} batches, slowest {slowest * 1000:.1f} ms.")
    # Each batch is one statement under core's 150 ms statement timeout, with room to spare.
    assert slowest < 0.150


def test_nfr_dat_01_purge_with_database_down_deletes_nothing(core_db, tmp_path):
    expired = append(core_db, core_event("core.trip.delayed"), NOW - timedelta(days=8))
    pending = append(
        core_db,
        core_event("core.trip.delayed", occurred_at=NOW - timedelta(days=30)),
        None,
    )
    calls: list[str] = []

    @contextmanager
    def unavailable_first():
        # The first run finds the database unreachable (a refused port); the next one reaches it.
        calls.append("connect")
        url = "postgresql://core_app:unused@127.0.0.1:1/core_db" if len(calls) == 1 else None
        with connect(url or core_db.app_url) as connection:
            yield connection

    purge = OutboxPurge(unavailable_first)
    with pytest.raises(DependencyUnavailable):
        purge.run_once(NOW)
    assert remaining(core_db) == {expired, pending}

    # In the worker, the failed run is retried after its 1 s backoff and then deletes.
    worker = Worker([purge], lambda: NOW, heartbeat_file=tmp_path / "alive")
    calls.clear()
    drive(worker, NOW, NOW + timedelta(seconds=1))

    assert calls == ["connect", "connect"]
    assert remaining(core_db) == {pending}
