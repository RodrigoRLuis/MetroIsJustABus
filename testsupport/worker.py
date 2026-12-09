"""Drive core's background worker through simulated time, so no test sleeps (add-event-publishing
TD-009)."""

from datetime import datetime, timedelta

from core.worker import Worker


def drive(worker: Worker, start: datetime, until: datetime) -> None:
    """Run every pass the real loop would run from start to until, jumping to each due time."""
    now = start
    while now <= until:
        worker.run_once(now)
        due = worker.next_due(now)
        now = due if due > now else now + timedelta(seconds=1)
