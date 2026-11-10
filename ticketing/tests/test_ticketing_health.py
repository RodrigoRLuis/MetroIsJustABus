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
