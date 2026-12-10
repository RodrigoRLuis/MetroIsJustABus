"""HTTP request metrics for every backend, served on GET /metrics.

Design: add-service-request-metrics TD-001, TD-002.

Requirements: NFR-OBS-02.
"""

import logging
import time
from typing import Any, Callable

from flask import Flask, Response, g, request
from prometheus_client import CollectorRegistry, Counter, Histogram, generate_latest
from prometheus_client.exposition import CONTENT_TYPE_PLAIN_0_0_4

# Healthchecks and scrapes would otherwise hide the real traffic.
NOT_COUNTED = frozenset({"/health", "/version", "/metrics"})
# A path that matches no route shares this label, so a scan of random URLs adds one series,
# not one per URL.
UNMATCHED = "unmatched"
# The method is client-controlled too: any other token shares one label instead of making a series.
METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"})
OTHER_METHOD = "other"
LABELS = ("route", "method", "status")
# Bounds at the per-attempt timeouts (200 ms, 250 ms) and the NFR-PRF-01/02 targets (500 ms, 1 s),
# where an accurate p95 matters most.
BUCKETS = (0.025, 0.05, 0.1, 0.2, 0.25, 0.5, 1.0, 2.5, 5.0)


def install_metrics(
    app: Flask, component: str, timer: Callable[[], float] = time.perf_counter
) -> None:
    # One registry per app (TD-002): tests build many apps in one process, and the global registry
    # would reject the second one and share counts between them.
    registry = CollectorRegistry()
    requests_total = Counter(
        "http_requests_total", "HTTP requests answered.", LABELS, registry=registry
    )
    duration = Histogram(
        "http_request_duration_seconds",
        "Time to answer an HTTP request.",
        LABELS,
        buckets=BUCKETS,
        registry=registry,
    )
    app.extensions["metrics"] = registry
    logger = logging.getLogger(component)

    def log_failure() -> None:
        logger.exception(
            "Could not record request metrics",
            extra={"component": component, "correlation_id": getattr(g, "correlation_id", "")},
        )

    # Metrics never change or fail a response (Invariant 7), so both hooks swallow their own errors.
    @app.before_request
    def start_timer() -> None:
        if request.path in NOT_COUNTED:
            return
        try:
            g.request_started = timer()
        except Exception:
            log_failure()

    @app.after_request
    def record_request(response: Any) -> Any:
        if request.path in NOT_COUNTED:
            return response
        try:
            route = request.url_rule.rule if request.url_rule else UNMATCHED
            method = request.method if request.method in METHODS else OTHER_METHOD
            labels = (route, method, str(response.status_code))
            requests_total.labels(*labels).inc()
            started = getattr(g, "request_started", None)
            if started is not None:
                duration.labels(*labels).observe(timer() - started)
        except Exception:
            log_failure()
        return response

    @app.get("/metrics")
    def metrics() -> Response:
        return Response(generate_latest(registry), content_type=CONTENT_TYPE_PLAIN_0_0_4)
