import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2] / "shared"))
from ticketing.app import create_app


def test_ticketing_health_propagates_correlation_id():
    response = create_app().test_client().get(
        "/health",
        headers={"X-Correlation-Id": "test-correlation"},
    )
    assert response.json["status"] == "ready"
    assert response.headers["X-Correlation-Id"] == "test-correlation"


def test_nfr_obs_02_ticketing_exposes_request_metrics():
    client = create_app().test_client()

    assert client.get("/api/v1/tickets").status_code == 401

    metrics = client.get("/metrics").get_data(as_text=True)
    assert 'http_requests_total{method="GET",route="/api/v1/tickets",status="401"} 1.0' in metrics
