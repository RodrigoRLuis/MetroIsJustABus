import json
import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Callable

from flask import Flask, g, jsonify, request

from platform_common.metrics import install_metrics


class ConfigurationError(RuntimeError):
    """Raised when required environment configuration is missing."""


def required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise ConfigurationError(f"Required environment variable {name} is missing")
    return value


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def utc_instant(value: datetime) -> str:
    """An aware instant as UTC ISO 8601 with `Z`, the `utc_instant` format of the contracts."""
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": utc_now(),
            "level": record.levelname,
            "component": getattr(record, "component", "unknown"),
            "correlation_id": getattr(record, "correlation_id", ""),
            "message": record.getMessage(),
        }
        return json.dumps(payload, separators=(",", ":"))


def configure_logging(component: str) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    logging.LoggerAdapter(root, {"component": component})


def install_runtime(app: Flask, component: str, version: str, commit: str) -> None:
    configure_logging(component)
    logger = logging.getLogger(component)

    @app.before_request
    def set_correlation_id() -> None:
        g.correlation_id = request.headers.get("X-Correlation-Id") or str(uuid.uuid4())
        request.environ["X-Correlation-Id"] = g.correlation_id

    @app.after_request
    def add_response_headers(response: Any) -> Any:
        response.headers["X-Correlation-Id"] = g.correlation_id
        return response

    # After the correlation hook, so a metrics error is logged with the request's correlation ID.
    install_metrics(app, component)

    @app.get("/health")
    def health() -> Any:
        return jsonify({"status": "ready", "component": component})

    @app.get("/version")
    def version_info() -> Any:
        return jsonify({"version": version, "commit": commit, "component": component})

    @app.errorhandler(ConfigurationError)
    def configuration_error(error: ConfigurationError) -> Any:
        correlation_id = getattr(g, "correlation_id", "")
        logger.error(
            str(error),
            extra={"component": component, "correlation_id": correlation_id},
        )
        return (
            jsonify(
                {
                    "error": {
                        "code": "CONFIGURATION_ERROR",
                        "message": str(error),
                        "correlation_id": correlation_id,
                    }
                }
            ),
            500,
        )


def error_response(code: str, message: str, status: int) -> Any:
    return (
        jsonify(
            {
                "error": {
                    "code": code,
                    "message": message,
                    "correlation_id": getattr(g, "correlation_id", ""),
                }
            }
        ),
        status,
    )


def retry(
    operation: Callable[[], Any],
    attempts: int = 3,
    delays: tuple[float, ...] = (0.05, 0.1),
    retry_on: tuple[type[Exception], ...] = (Exception,),
    sleep: Callable[[float], None] | None = None,
) -> Any:
    """Run operation, retrying only the given errors; any other error propagates at once."""
    import time

    pause = sleep or time.sleep
    last_error: Exception | None = None
    for index in range(attempts):
        try:
            return operation()
        except retry_on as error:
            last_error = error
            if index < attempts - 1:
                pause(delays[min(index, len(delays) - 1)])
    raise last_error or RuntimeError("retry failed")
