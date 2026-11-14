import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2] / "shared"))
from notification.app import create_app


def test_notification_version():
    assert create_app().test_client().get("/version").json["component"] == "notification"
