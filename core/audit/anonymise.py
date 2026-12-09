"""The audit anonymisation: the worker task that clears the actor of audit entries older than two
calendar years (add-history-and-audit TD-006; NFR-DAT-01, NFR-SEC-06).

`actor_account_id` links to a staff account's email, so it is personal data, kept only as long as
"who did this?" needs an answer. The rest of the entry is the history FR-HIS-01 keeps, and stays.
This is the only UPDATE of audit_entries in core: migration 012 grants core_app nothing else.
"""

import logging
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime, timezone
from typing import Any

from core.database import DependencyUnavailable
from platform_common.runtime import utc_instant

COMPONENT = "core"
YEARS_KEPT = 2
# Each batch is its own transaction and must fit core's 150 ms statement timeout; measured against
# real PostgreSQL by test_nfr_dat_01_anonymise_2500_entries_in_batches.
BATCH_SIZE = 500

# Entries already null no longer match, so a repeat run or two workers at once change nothing more.
ANONYMISE_BATCH = """
UPDATE audit_entries SET actor_account_id = NULL
WHERE audit_entry_id IN (
  SELECT audit_entry_id FROM audit_entries
  WHERE occurred_at < %(cutoff)s AND actor_account_id IS NOT NULL
  ORDER BY occurred_at LIMIT %(limit)s)
"""

logger = logging.getLogger("core.audit.anonymise")


def log(level: int, message: str) -> None:
    logger.log(level, message, extra={"component": COMPONENT, "correlation_id": ""})


def cutoff(now: datetime) -> datetime:
    """Two calendar years before now, in UTC. 29 February has no such day two years earlier, so it
    maps to 28 February; entries before the cutoff lose their actor."""
    now = now.astimezone(timezone.utc)
    try:
        return now.replace(year=now.year - YEARS_KEPT)
    except ValueError:
        return now.replace(year=now.year - YEARS_KEPT, day=28)


class AuditAnonymisation:
    name = "audit-anonymise"
    # The spec asks for a run at least once a day; one run clears everything due.
    interval = 24 * 3600.0
    # The database unavailable or a batch over the statement timeout: the batches committed so far
    # stay anonymised, and the next run, after the worker's backoff, continues.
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
        """Clear the actor of every entry before the cutoff, a batch per transaction, until a batch
        comes back short. Never more work waiting after that."""
        before = cutoff(now)
        anonymised = 0
        while not self.stopping():
            with self.connect_database() as connection:
                batch = connection.execute(
                    ANONYMISE_BATCH, {"cutoff": before, "limit": self.batch_size}
                ).rowcount
            anonymised += batch
            if batch < self.batch_size:
                break
        log(
            logging.INFO,
            f"Anonymised the actor of {anonymised} audit entries before {utc_instant(before)}.",
        )
        return False
