"""Core's outbox purge: the worker task that deletes published events after 7 days
(add-event-publishing TD-004, NFR-DAT-01).

The outbox is a delivery buffer, not history: FR-HIS-01's history lives in core's domain tables,
and each consumer keeps its own copy. A published row only answers "did core emit this event, and
when", which a week covers. Pending events are never deleted (NFR-REL-02).
"""

import logging
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime, timedelta
from typing import Any

from core.database import DependencyUnavailable
from core.outbox import Outbox
from platform_common.runtime import utc_instant

COMPONENT = "core"
# A weekend plus the time to notice a delivery incident and inspect the dead-letter queues. Elapsed
# time from an aware UTC instant, not Lisbon calendar days, so a change of clocks moves nothing.
RETENTION = timedelta(days=7)
# Each batch is its own transaction and must fit core's 150 ms statement timeout; measured against
# real PostgreSQL by test_nfr_dat_01_purge_deletes_2500_expired_events_in_batches.
BATCH_SIZE = 500

logger = logging.getLogger("core.outbox_purge")


def log(level: int, message: str) -> None:
    logger.log(level, message, extra={"component": COMPONENT, "correlation_id": ""})


class OutboxPurge:
    name = "outbox-purge"
    # The spec asks for a check at least every hour; one run deletes everything expired.
    interval = 3600.0
    # The database unavailable or a batch over the statement timeout: nothing is lost, since each
    # batch commits on its own, and the next run continues.
    expected_errors = (DependencyUnavailable,)

    def __init__(
        self,
        connect_database: Callable[[], AbstractContextManager[Any]],
        *,
        stopping: Callable[[], bool] = lambda: False,
        batch_size: int = BATCH_SIZE,
    ):
        self.connect_database = connect_database
        # The worker's stop flag: a stop ends the run between two batches.
        self.stopping = stopping
        self.batch_size = batch_size

    def run_once(self, now: datetime) -> bool:
        """Delete every event published before now - RETENTION, a batch per transaction. Never
        more work waiting: the run goes on until a batch comes back short."""
        cutoff = now - RETENTION
        deleted = 0
        while not self.stopping():
            with self.connect_database() as connection:
                batch = Outbox(connection).purge_published(cutoff, self.batch_size)
            deleted += batch
            if batch < self.batch_size:
                break
        log(
            logging.INFO,
            f"Purged {deleted} outbox events published before {utc_instant(cutoff)}.",
        )
        return False
