"""Core's outbox purge with an in-memory outbox (add-event-publishing TD-004). No real clock: each
run gets the instant the test chooses.

Requirements: NFR-DAT-01, NFR-DAT-03.
"""

import logging
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pytest

from core.database import DependencyUnavailable
from core.outbox import Outbox
from core.outbox_purge import RETENTION, OutboxPurge

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)


class FakeOutbox:
    """outbox_events as {event_id: published_at}; each DELETE is a transaction that commits on its
    own, applying the purge's predicate (published_at < cutoff, NULL never older)."""

    def __init__(self, rows):
        self.rows = dict(rows)
        self.batches: list[int] = []
        self.statements: list[str] = []
        self.fail_on_batch: int | None = None

    @contextmanager
    def connect(self):
        yield FakeConnection(self)


class FakeConnection:
    def __init__(self, outbox: FakeOutbox):
        self.outbox = outbox

    def execute(self, sql, params):
        outbox = self.outbox
        outbox.statements.append(" ".join(sql.split()))
        if outbox.fail_on_batch == len(outbox.batches):
            raise DependencyUnavailable("The core database did not answer in time.")
        cutoff, limit = params
        expired = sorted(
            (published_at, event_id)
            for event_id, published_at in outbox.rows.items()
            if published_at is not None and published_at < cutoff
        )[:limit]
        for _, event_id in expired:
            del outbox.rows[event_id]
        outbox.batches.append(len(expired))
        return FakeCursor(len(expired))


class FakeCursor:
    def __init__(self, rowcount):
        self.rowcount = rowcount


def test_nfr_dat_03_retention_counts_elapsed_time_across_clock_change():
    # 13:00 in Lisbon on 18 October, purged at 12:30 in Lisbon on 25 October, after the clocks went
    # back: the wall clock shows less than 7 days, but 7 days and 30 minutes have elapsed.
    published = datetime(2026, 10, 18, 12, 0, tzinfo=timezone.utc)
    outbox = FakeOutbox({"event": published})

    OutboxPurge(outbox.connect).run_once(datetime(2026, 10, 25, 12, 30, tzinfo=timezone.utc))

    assert outbox.rows == {}


def test_nfr_dat_01_pending_event_never_in_delete_predicate():
    outbox = FakeOutbox(
        {"pending-for-30-days": None, "expired": NOW - timedelta(days=8)}
    )

    OutboxPurge(outbox.connect).run_once(NOW)

    assert outbox.rows == {"pending-for-30-days": None}
    # The only predicate is published_at < cutoff: a pending row's NULL never satisfies it, and
    # no OR or IS NULL could widen it.
    [statement] = outbox.statements
    # The inner SELECT's WHERE: the outer one only matches the ids it chose.
    where = statement.rsplit("WHERE", 1)[1].split("ORDER BY")[0].strip()
    assert where == "published_at < %s"


def test_nfr_dat_01_purge_keeps_events_inside_retention():
    outbox = FakeOutbox(
        {
            "8-days": NOW - timedelta(days=8),
            "exactly-7-days": NOW - RETENTION,
            "6-days": NOW - timedelta(days=6),
        }
    )

    OutboxPurge(outbox.connect).run_once(NOW)

    assert set(outbox.rows) == {"exactly-7-days", "6-days"}


def test_nfr_dat_01_purge_deletes_in_batches_until_short(caplog):
    outbox = FakeOutbox(
        {f"event-{index}": NOW - timedelta(days=8, minutes=index) for index in range(12)}
    )

    with caplog.at_level(logging.INFO, logger="core.outbox_purge"):
        more = OutboxPurge(outbox.connect, batch_size=5).run_once(NOW)

    # One transaction per batch, until a short one; nothing left for another run.
    assert outbox.batches == [5, 5, 2]
    assert outbox.rows == {}
    assert more is False
    [line] = caplog.records
    assert line.levelno == logging.INFO
    assert line.getMessage() == (
        "Purged 12 outbox events published before 2026-12-02T12:00:00Z."
    )


def test_nfr_dat_01_purge_failure_keeps_committed_batches():
    outbox = FakeOutbox(
        {f"event-{index}": NOW - timedelta(days=8, minutes=index) for index in range(12)}
    )
    outbox.fail_on_batch = 1

    with pytest.raises(DependencyUnavailable):
        OutboxPurge(outbox.connect, batch_size=5).run_once(NOW)

    # The first batch committed; the run raised to the worker, which retries it on its backoff.
    assert outbox.batches == [5]
    assert len(outbox.rows) == 7


def test_nfr_avl_04_purge_stops_between_batches():
    outbox = FakeOutbox(
        {f"event-{index}": NOW - timedelta(days=8, minutes=index) for index in range(12)}
    )
    calls = []

    def stopping():
        calls.append(None)
        return len(calls) > 1  # SIGTERM after the first batch

    OutboxPurge(outbox.connect, stopping=stopping, batch_size=5).run_once(NOW)

    assert outbox.batches == [5]


def test_nfr_dat_01_outbox_purge_statement_is_bounded():
    # The real statement, as a sanity check of what the fakes above stand for.
    class Recorder:
        def execute(self, sql, params):
            self.sql, self.params = " ".join(sql.split()), params
            return FakeCursor(0)

    recorder = Recorder()
    cutoff = NOW - RETENTION

    assert Outbox(recorder).purge_published(cutoff, 500) == 0
    assert recorder.params == (cutoff, 500)
    assert "ORDER BY published_at LIMIT %s" in recorder.sql
    assert recorder.sql.startswith("DELETE FROM outbox_events WHERE event_id IN (")
