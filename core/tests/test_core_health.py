import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2] / "shared"))
from core.app import create_app


def test_core_health_and_version():
    client = create_app().test_client()
    assert client.get("/health").json["status"] == "ready"
    assert client.get("/version").json["component"] == "core"
