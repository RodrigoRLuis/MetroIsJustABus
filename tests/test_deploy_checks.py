"""Deployment container checks (add-broker-observability TD-007).

Run against fixture `docker compose ps` output.

Requirements: NFR-OBS-04, NFR-DEP-06, NFR-AVL-02.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "infra" / "deploy" / "check-containers.sh"
GATED = ("rabbitmq", "rabbitmq-definitions", "core-worker", "notification-worker")
DEFINED = " ".join((*GATED, "core", "web", "prometheus", "loki", "grafana"))
HEALTHY = {
    "rabbitmq": "running|healthy|0",
    "rabbitmq-definitions": "exited||0",
    "core-worker": "running|healthy|0",
    "notification-worker": "running|healthy|0",
    "core": "running|healthy|0",
    "prometheus": "running|healthy|0",
    "loki": "running||0",
    "grafana": "running|healthy|0",
}

pytestmark = pytest.mark.skipif(shutil.which("sh") is None, reason="needs a POSIX sh")


def check(states: dict[str, str], *services: str, defined: str = DEFINED, report=False):
    stdin = "".join(f"{name}|{state}\n" for name, state in states.items())
    args = ["sh", str(SCRIPT), *(["--report"] if report else []), "--defined", defined, *services]
    return subprocess.run(args, input=stdin, capture_output=True, text=True, check=False)


def test_nfr_obs_04_healthy_stack_passes():
    result = check(HEALTHY, *GATED)
    assert result.returncode == 0, result.stderr
    assert result.stdout.count("ok: ") == len(GATED)


def test_nfr_obs_04_unhealthy_broker_fails_container_check():
    result = check({**HEALTHY, "rabbitmq": "running|unhealthy|0"}, *GATED)
    assert result.returncode == 1
    assert "unhealthy: rabbitmq (state=running health=unhealthy exit=0)" in result.stderr


def test_nfr_obs_04_broker_still_starting_fails_container_check():
    result = check({**HEALTHY, "rabbitmq": "running|starting|0"}, *GATED)
    assert result.returncode == 1
    assert "unhealthy: rabbitmq" in result.stderr


def test_nfr_obs_04_failed_topology_load_fails_container_check():
    result = check({**HEALTHY, "rabbitmq-definitions": "exited||1"}, *GATED)
    assert result.returncode == 1
    assert "unhealthy: rabbitmq-definitions (state=exited health=none exit=1)" in result.stderr


def test_nfr_obs_04_unhealthy_worker_named():
    states = {
        **HEALTHY,
        "core-worker": "restarting||1",
        "notification-worker": "running|unhealthy|0",
    }
    result = check(states, *GATED)
    assert result.returncode == 1
    assert "unhealthy: core-worker (state=restarting health=none exit=1)" in result.stderr
    assert "unhealthy: notification-worker" in result.stderr
    assert "unhealthy: rabbitmq" not in result.stderr


def test_nfr_obs_04_missing_container_fails():
    states = {name: state for name, state in HEALTHY.items() if name != "notification-worker"}
    result = check(states, *GATED)
    assert result.returncode == 1
    assert "unhealthy: notification-worker (no container)" in result.stderr


def test_nfr_obs_04_service_missing_from_older_commit_skipped():
    older = "rabbitmq rabbitmq-definitions notification-worker core web"
    states = {name: state for name, state in HEALTHY.items() if name != "core-worker"}
    result = check(states, *GATED, defined=older)
    assert result.returncode == 0, result.stderr
    assert "skip: core-worker (not defined by this commit)" in result.stdout


def test_nfr_avl_02_unhealthy_observability_service_only_warns():
    states = {**HEALTHY, "grafana": "running|unhealthy|0", "loki": "exited||137"}
    result = check(states, "prometheus", "grafana", "loki", report=True)
    assert result.returncode == 0
    assert "::warning::Observability service grafana is not healthy" in result.stdout
    assert "::warning::Observability service loki is not healthy (state=exited" in result.stdout
    assert "ok: prometheus" in result.stdout
    assert "Observability service prometheus" not in result.stdout
