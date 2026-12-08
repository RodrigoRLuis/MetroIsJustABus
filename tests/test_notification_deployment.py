"""Deployment configuration of notification's event worker, checked without running containers
(NFR-AVL-01, NFR-OBS-04, NFR-AVL-04; TD-001, TD-007 of add-core-event-consumer)."""

from pathlib import Path

import yaml

from notification.worker import BACKOFF_SECONDS

REPO_ROOT = Path(__file__).resolve().parents[1]


def compose_services() -> dict:
    document = yaml.safe_load((REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    return document["services"]


def test_nfr_obs_04_worker_runs_notification_image_with_healthcheck():
    services = compose_services()
    worker, api = services["notification-worker"], services["notification"]

    # The same image as the API, so both run the same code and contracts at the same commit.
    assert worker["image"] == api["image"]
    assert worker["build"] == api["build"]
    assert worker["command"] == ["python", "-m", "notification.worker"]
    assert worker["healthcheck"]["test"] == [
        "CMD", "python", "-m", "notification.worker", "--healthcheck"
    ]
    assert worker["restart"] == "unless-stopped"
    assert worker["depends_on"] == {
        "notification-migrate": {"condition": "service_completed_successfully"},
        # Broker healthy and declarative topology loaded (migrate-declarative-broker-topology).
        "rabbitmq-definitions": {"condition": "service_completed_successfully"},
    }
    # Only what it uses: no signing key, no port, no migration credentials.
    assert set(worker["environment"]) == {
        "APP_VERSION",
        "GIT_COMMIT",
        "NOTIFICATION_DATABASE_URL",
        "RABBITMQ_URL",
    }
    assert "ports" not in worker


def test_nfr_obs_04_worker_turns_unhealthy_within_one_failing_run():
    healthcheck = compose_services()["notification-worker"]["healthcheck"]
    interval = int(healthcheck["interval"].removesuffix("s"))

    # Docker resets the health status on every restart, and a run that cannot reach its database
    # exits after the retries' waits. The failed checks that mark it unhealthy must fit in that run,
    # with no start period, which would begin again on each restart.
    assert interval * healthcheck["retries"] < sum(BACKOFF_SECONDS)
    assert "start_period" not in healthcheck


def test_nfr_avl_01_notification_api_does_not_depend_on_broker():
    api = compose_services()["notification"]

    assert set(api["depends_on"]) == {"notification-migrate"}
    assert "RABBITMQ_URL" not in api["environment"]
    # Only the worker talks to the broker; the API's code never imports a broker client.
    for path in (REPO_ROOT / "notification").rglob("*.py"):
        if path.name == "worker.py" or "tests" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        assert "pika" not in text and "RABBITMQ_URL" not in text, path
