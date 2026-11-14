import json
import urllib.error
import urllib.request
from typing import Any

from platform_common.runtime import retry


class DependencyUnavailable(RuntimeError):
    """Raised when core cannot satisfy a backfill request."""


class CoreBackfillClient:
    def __init__(self, base_url: str, timeout: float = 0.25, attempts: int = 3):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.attempts = attempts

    def get_trip(self, trip_id: str, correlation_id: str) -> dict[str, Any]:
        def request_trip() -> dict[str, Any]:
            request = urllib.request.Request(
                f"{self.base_url}/internal/v1/trips/{trip_id}",
                headers={"X-Correlation-Id": correlation_id},
            )
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    if response.status != 200:
                        raise DependencyUnavailable(f"core returned {response.status}")
                    return json.loads(response.read())
            except (urllib.error.URLError, TimeoutError) as error:
                raise DependencyUnavailable("core is unavailable") from error

        try:
            return retry(request_trip, attempts=self.attempts)
        except DependencyUnavailable:
            raise
        except Exception as error:
            raise DependencyUnavailable("core backfill retries exhausted") from error
