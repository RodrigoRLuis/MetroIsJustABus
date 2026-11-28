"""Ticketing's only call to core: backfill a trip it does not hold (TD-014, NFR-COM-05).

Policy of the validation path: 250 ms per attempt, 3 attempts, 50 ms and 100 ms backoff. Only
dependency failures are retried; a trip core does not know is a distinct, final answer.
"""

import json
import urllib.error
import urllib.request
from typing import Any, Callable

from platform_common.runtime import retry

TRIP_PATH = "/api/v1/trips/{trip_id}"


class DependencyUnavailable(RuntimeError):
    """Raised when core cannot satisfy a backfill request."""


class TripNotFound(LookupError):
    """Raised when core answers 404 TRIP_NOT_FOUND; retrying would not change the answer."""


class _Transient(Exception):
    """A failure worth retrying: no answer, a timeout or a 5xx from core."""


class CoreBackfillClient:
    def __init__(
        self,
        base_url: str,
        timeout: float = 0.25,
        attempts: int = 3,
        delays: tuple[float, ...] = (0.05, 0.1),
        sleep: Callable[[float], None] | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.attempts = attempts
        self.delays = delays
        self.sleep = sleep

    def get_trip(self, trip_id: str, correlation_id: str) -> dict[str, Any]:
        """Return core's Trip snapshot (contracts/schemas/trip-v1.schema.json)."""

        def request_trip() -> dict[str, Any]:
            request = urllib.request.Request(
                f"{self.base_url}{TRIP_PATH.format(trip_id=trip_id)}",
                headers={"X-Correlation-Id": correlation_id, "Accept": "application/json"},
            )
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    return json.loads(response.read())
            except urllib.error.HTTPError as error:
                if error.code == 404 and error_code(error) == "TRIP_NOT_FOUND":
                    raise TripNotFound(trip_id) from error
                if error.code >= 500:
                    raise _Transient(f"core returned {error.code}") from error
                # Any other answer means the request itself is wrong; repeating it cannot help.
                raise DependencyUnavailable(f"core rejected the request ({error.code})") from error
            except (urllib.error.URLError, TimeoutError, ValueError) as error:
                raise _Transient("core is unavailable") from error

        try:
            return retry(
                request_trip,
                attempts=self.attempts,
                delays=self.delays,
                retry_on=(_Transient,),
                sleep=self.sleep,
            )
        except _Transient as error:
            raise DependencyUnavailable(f"core backfill retries exhausted: {error}") from error


def error_code(error: urllib.error.HTTPError) -> str | None:
    try:
        return json.loads(error.read())["error"]["code"]
    except (ValueError, KeyError, TypeError):
        return None
