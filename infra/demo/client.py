"""Configuration, HTTP client and staff sign-in shared by the demo scripts.

seed.py and #149's disrupt.py import this module. Change: seed-demo-data TD-005, TD-008, TD-009,
TD-010. Standard library only, so the scripts run on any machine with Python and no extra install.

Requirements: NFR-SEC-02, NFR-DEP-03, NFR-COM-05.
"""

from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

DEFAULT_TIMEOUT = 10.0
# The prefix of every placeholder in .env.example: a public placeholder must never become a real
# password in a deployed environment (TD-009).
PLACEHOLDER_PREFIX = "replace-with-"
# Every backend is reached through the web container's proxy, the only address that is public in
# every environment (TD-001).
BACKENDS = {"core": "/api/core", "ticketing": "/api/ticketing", "notification": "/api/notification"}

Opener = Callable[[urllib.request.Request, float], Any]


class ConfigError(Exception):
    """A variable is missing or holds a placeholder. The message names variables, never values."""


class ApiError(Exception):
    """A request failed, with what the operator needs to find it in the services' logs."""

    def __init__(
        self, method: str, path: str, status: int | None, code: str, correlation_id: str
    ) -> None:
        self.method = method
        self.path = path
        self.status = status
        self.code = code
        self.correlation_id = correlation_id
        super().__init__(
            f"{method} {path} failed: status {status if status is not None else 'none'}, "
            f"code {code}, correlation_id {correlation_id}"
        )


@dataclass(frozen=True)
class Config:
    base_url: str
    staff_email: str
    staff_password: str = field(repr=False)
    passenger_email: str | None = None
    passenger_password: str | None = field(default=None, repr=False)


def load_config(environ: Mapping[str, str], *, passenger: bool) -> Config:
    names = ["DEMO_BASE_URL", "STAFF_BOOTSTRAP_EMAIL", "STAFF_BOOTSTRAP_PASSWORD"]
    if passenger:
        names += ["DEMO_PASSENGER_EMAIL", "DEMO_PASSENGER_PASSWORD"]
    values = {name: environ.get(name, "").strip() for name in names}
    missing = [name for name in names if not values[name]]
    if missing:
        raise ConfigError(f"Missing environment variable(s): {', '.join(missing)}.")
    placeholders = [
        name
        for name in names
        if name.endswith("_PASSWORD") and values[name].startswith(PLACEHOLDER_PREFIX)
    ]
    if placeholders:
        raise ConfigError(
            f"{', '.join(placeholders)} still hold(s) the placeholder of .env.example; "
            "set a real value."
        )
    return Config(
        base_url=values["DEMO_BASE_URL"].rstrip("/"),
        staff_email=values["STAFF_BOOTSTRAP_EMAIL"],
        staff_password=values["STAFF_BOOTSTRAP_PASSWORD"],
        passenger_email=values.get("DEMO_PASSENGER_EMAIL"),
        passenger_password=values.get("DEMO_PASSENGER_PASSWORD"),
    )


def default_opener(request: urllib.request.Request, timeout: float) -> Any:
    return urllib.request.urlopen(request, timeout=timeout)


class ApiClient:
    """JSON over HTTP to the backends behind the proxy.

    No retries: a failed run is simply run again (TD-010).
    """

    def __init__(self, base_url: str, correlation_id: str, opener: Opener | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.correlation_id = correlation_id
        self.opener = opener or default_opener

    def get(self, backend: str, path: str, **options: Any) -> Any:
        return self.request("GET", backend, path, **options)

    def post(self, backend: str, path: str, **options: Any) -> Any:
        return self.request("POST", backend, path, **options)

    def put(self, backend: str, path: str, **options: Any) -> Any:
        return self.request("PUT", backend, path, **options)

    def request(
        self,
        method: str,
        backend: str,
        path: str,
        *,
        body: Any = None,
        token: str | None = None,
        idempotency_key: str | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        with_status: bool = False,
    ) -> Any:
        """The decoded body, or `(status, body)` with `with_status`, for callers that check the
        success code itself (verify-broker-failure-recovery TD-001)."""
        full_path = BACKENDS[backend] + path
        headers = {"Accept": "application/json", "X-Correlation-Id": self.correlation_id}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        if idempotency_key is not None:
            headers["Idempotency-Key"] = idempotency_key
        request = urllib.request.Request(
            self.base_url + full_path, data=data, headers=headers, method=method
        )

        def failure(status: int | None, code: str) -> ApiError:
            # Without a response body from the service, only the run's own id links the logs.
            return ApiError(method, full_path, status, code, self.correlation_id)

        try:
            with self.opener(request, timeout) as response:
                status = response.status
                raw = response.read()
        except urllib.error.HTTPError as error:
            raise self.error_from_body(method, full_path, error.code, error.read()) from None
        except TimeoutError:
            raise failure(None, "TIMEOUT") from None
        except urllib.error.URLError as error:
            code = "TIMEOUT" if isinstance(error.reason, TimeoutError) else "CONNECTION_FAILED"
            raise failure(None, code) from None
        except (OSError, http.client.HTTPException):
            raise failure(None, "CONNECTION_FAILED") from None
        if not raw:
            body = None
        else:
            try:
                body = json.loads(raw)
            except ValueError:
                raise failure(status, "INVALID_RESPONSE") from None
        return (status, body) if with_status else body

    def error_from_body(self, method: str, path: str, status: int, raw: bytes) -> ApiError:
        try:
            error = json.loads(raw)["error"]
            return ApiError(method, path, status, error["code"], error["correlation_id"])
        except (ValueError, TypeError, KeyError):
            # The proxy's own 502 or 504 is an HTML page, not the services' error body.
            return ApiError(method, path, status, "INVALID_RESPONSE", self.correlation_id)


def sign_in(client: ApiClient, email: str, password: str) -> str:
    session = client.post("core", "/api/v1/sessions", body={"email": email, "password": password})
    return session["access_token"]


def sign_in_staff(client: ApiClient, config: Config) -> str:
    return sign_in(client, config.staff_email, config.staff_password)
