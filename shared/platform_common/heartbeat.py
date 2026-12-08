"""Liveness of a process without an HTTP port: a file it touches while it makes progress.

The container healthcheck runs the same program with `--healthcheck`, which only asks whether
the file changed recently (add-core-event-consumer TD-007, add-event-delivery-retries TD-001).
"""

import time
from collections.abc import Callable
from pathlib import Path

# Stale after 15 s means no progress: longer than one idle poll, shorter than a full backoff cycle.
MAX_AGE_SECONDS = 15


def touch(path: Path | None) -> None:
    if path is not None:
        path.touch()


def healthy(
    path: Path,
    now: Callable[[], float] = time.time,
    max_age: float = MAX_AGE_SECONDS,
) -> bool:
    try:
        return now() - path.stat().st_mtime < max_age
    except FileNotFoundError:
        return False
