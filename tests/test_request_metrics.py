"""Request metrics hook shared by every backend (add-service-request-metrics TD-001, TD-002).

Requirements: NFR-OBS-02.
"""

from flask import Flask
from prometheus_client.parser import text_string_to_metric_families

from platform_common.metrics import UNMATCHED, install_metrics
from platform_common.runtime import error_response, install_runtime


class FakeTimer:
    """Returns the queued instants in order, so durations need no real clock."""

    def __init__(self, *instants: float) -> None:
        self.instants = list(instants)

    def __call__(self) -> float:
        if not self.instants:
            raise RuntimeError("timer exhausted")
        return self.instants.pop(0)


def build_app(timer) -> Flask:
    app = Flask("metrics-test")
    install_metrics(app, "metrics-test", timer=timer)

    @app.get("/api/v1/tickets/<ticket_id>")
    def ticket(ticket_id):
        return {"ticket_id": ticket_id}

    @app.get("/api/v1/lines")
    def lines():
        return error_response("DEPENDENCY_UNAVAILABLE", "database unreachable", 503)

    @app.get("/api/v1/boom")
    def boom():
        raise RuntimeError("unhandled")

    @app.get("/health")
    def health():
        return {"status": "ready"}

    return app


def count(app: Flask, route: str, method: str, status: str) -> float:
    value = app.extensions["metrics"].get_sample_value(
        "http_requests_total", {"route": route, "method": method, "status": status}
    )
    return value or 0.0


def scraped(app: Flask) -> dict[tuple[str, tuple], float]:
    """Samples as Prometheus reads them from GET /metrics."""
    response = app.test_client().get("/metrics")
    assert response.status_code == 200
    assert response.content_type.startswith("text/plain")
    return {
        (sample.name, tuple(sorted(sample.labels.items()))): sample.value
        for family in text_string_to_metric_families(response.get_data(as_text=True))
        for sample in family.samples
    }


def test_nfr_obs_02_request_increments_counter_with_route_template():
    app = build_app(FakeTimer(0.0, 0.1, 1.0, 1.1))
    client = app.test_client()

    client.get("/api/v1/tickets/1b0c6a43-6d7e-4a0e-9a59-3f1d2f0d6e11")
    assert count(app, "/api/v1/tickets/<ticket_id>", "GET", "200") == 1
    client.get("/api/v1/tickets/2c1d7b54-7e8f-4b1f-8b6a-4a2e3a1e7f22")

    samples = scraped(app)
    labels = (("method", "GET"), ("route", "/api/v1/tickets/<ticket_id>"), ("status", "200"))
    key = ("http_requests_total", labels)
    assert samples[key] == 2
    # The ticket ids never become labels.
    assert not any("1b0c6a43" in str(labels) for _, labels in samples)


def test_nfr_obs_02_duration_observed_from_injected_timer():
    app = build_app(FakeTimer(10.0, 10.15))
    app.test_client().get("/api/v1/tickets/abc")

    registry = app.extensions["metrics"]
    labels = {"route": "/api/v1/tickets/<ticket_id>", "method": "GET", "status": "200"}
    assert registry.get_sample_value("http_request_duration_seconds_count", labels) == 1
    assert abs(registry.get_sample_value("http_request_duration_seconds_sum", labels) - 0.15) < 1e-9
    # 150 ms falls in the 200 ms bucket, not in the 100 ms one.
    bucket = "http_request_duration_seconds_bucket"
    assert registry.get_sample_value(bucket, {**labels, "le": "0.1"}) == 0
    assert registry.get_sample_value(bucket, {**labels, "le": "0.2"}) == 1


def test_nfr_obs_02_server_error_counted_with_status():
    app = build_app(FakeTimer(0.0, 0.1, 1.0, 1.1))
    client = app.test_client()

    assert client.get("/api/v1/lines").status_code == 503
    assert client.get("/api/v1/boom").status_code == 500

    assert count(app, "/api/v1/lines", "GET", "503") == 1
    assert count(app, "/api/v1/boom", "GET", "500") == 1


def test_nfr_obs_02_unknown_path_labelled_unmatched():
    app = build_app(FakeTimer(0.0, 0.1, 1.0, 1.1))
    client = app.test_client()

    assert client.get("/api/v1/no-such-thing/123").status_code == 404
    assert client.get("/api/v1/other-thing/456").status_code == 404

    assert count(app, UNMATCHED, "GET", "404") == 2
    assert not any("no-such-thing" in str(labels) for _, labels in scraped(app))


def test_nfr_obs_02_operational_endpoints_not_counted():
    app = build_app(FakeTimer(*[float(i) for i in range(20)]))
    client = app.test_client()

    for _ in range(3):
        client.get("/health")
        client.get("/metrics")

    assert not any(name == "http_requests_total" for name, _ in scraped(app))


def test_nfr_obs_02_recording_failure_keeps_response():
    # The timer fails when the duration is taken: the request is still answered unchanged.
    app = build_app(FakeTimer(0.0))

    response = app.test_client().get("/api/v1/tickets/abc")

    assert response.status_code == 200
    assert response.get_json() == {"ticket_id": "abc"}


def test_nfr_obs_02_timer_failure_at_start_keeps_response():
    app = build_app(FakeTimer())

    response = app.test_client().get("/api/v1/tickets/abc")

    assert response.status_code == 200
    assert response.get_json() == {"ticket_id": "abc"}
    # Still counted, only without a duration.
    assert count(app, "/api/v1/tickets/<ticket_id>", "GET", "200") == 1


def test_nfr_obs_02_two_apps_in_one_process_have_separate_counts():
    first = build_app(FakeTimer(0.0, 0.1))
    second = build_app(FakeTimer(0.0, 0.1))

    first.test_client().get("/api/v1/tickets/abc")

    assert count(first, "/api/v1/tickets/<ticket_id>", "GET", "200") == 1
    assert count(second, "/api/v1/tickets/<ticket_id>", "GET", "200") == 0


def test_nfr_obs_02_runtime_installs_metrics_endpoint():
    app = Flask("runtime-test")
    install_runtime(app, "runtime-test", "1.0.0", "abc123")
    client = app.test_client()

    client.get("/version")
    response = client.get("/metrics")

    assert response.status_code == 200
    assert "http_request_duration_seconds" in response.get_data(as_text=True)
