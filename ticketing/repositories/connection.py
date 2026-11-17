"""Bound the entire connect attempt, including DNS outside libpq's timeout."""

from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore

import psycopg

CONNECTORS = ThreadPoolExecutor(max_workers=4, thread_name_prefix="ticketing-db-connect")
SLOTS = BoundedSemaphore(4)


def close_late_connection(future):
    if not future.cancelled() and future.exception() is None:
        future.result().close()


def connect(database_url, *, executor=CONNECTORS, slots=SLOTS, **kwargs):
    # Bound outstanding attempts as well as response latency during DNS outages.
    if not slots.acquire(blocking=False):
        raise psycopg.OperationalError("Database connection capacity unavailable")
    try:
        future = executor.submit(psycopg.connect, database_url, **kwargs)
    except BaseException:
        slots.release()
        raise
    future.add_done_callback(lambda completed: slots.release())
    try:
        return future.result(timeout=1)
    except TimeoutError:
        future.cancel()
        future.add_done_callback(close_late_connection)
        raise psycopg.OperationalError("Database connection deadline exceeded") from None
