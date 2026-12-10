import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2] / "shared"))
from notification.app import create_app


def test_notification_version():
    assert create_app().test_client().get("/version").json["component"] == "notification"


def test_nfr_obs_02_notification_exposes_request_metrics():
    client = create_app().test_client()

    assert client.get("/api/v1/subscriptions").status_code == 401

    metrics = client.get("/metrics").get_data(as_text=True)
    assert (
        'http_requests_total{method="GET",route="/api/v1/subscriptions",status="401"} 1.0'
        in metrics
    )
