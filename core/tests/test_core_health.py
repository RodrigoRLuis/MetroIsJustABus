import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2] / "shared"))
from core.app import create_app


def test_core_health_and_version():
    client = create_app().test_client()
    assert client.get("/health").json["status"] == "ready"
    assert client.get("/version").json["component"] == "core"


def test_nfr_obs_02_core_exposes_request_metrics():
    client = create_app().test_client()

    assert client.get("/api/v1/accounts/me").status_code == 401

    metrics = client.get("/metrics").get_data(as_text=True)
    assert (
        'http_requests_total{method="GET",route="/api/v1/accounts/me",status="401"} 1.0'
        in metrics
    )
