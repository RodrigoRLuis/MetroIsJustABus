"""Deployment configuration checks that need no running containers.

Requirements: NFR-DEP-08, NFR-ARC-04, NFR-SEC-01, NFR-SEC-02, NFR-DEP-05.
"""

import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKENDS = ("core", "ticketing", "notification")


def compose_services() -> dict:
    document = yaml.safe_load((REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    return document["services"]


def env_example() -> dict[str, str]:
    values = {}
    for line in (REPO_ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            name, _, value = line.partition("=")
            values[name.strip()] = value.strip()
    return values


def test_nfr_dep_08_backend_waits_for_successful_migration():
    services = compose_services()
    env = env_example()
    for backend in BACKENDS:
        prefix = backend.upper()
        migrate = services[f"{backend}-migrate"]
        command = " ".join(migrate["command"])

        assert migrate["build"] == services[backend]["build"], backend
        assert "yoyo apply --batch" in command and f"{backend}/migrations" in command, backend
        assert set(migrate["environment"]) == {f"{prefix}_MIGRATION_DATABASE_URL"}, backend
        assert services[backend]["depends_on"][f"{backend}-migrate"] == {
            "condition": "service_completed_successfully"
        }, backend
        assert f"{prefix}_MIGRATION_DATABASE_URL" not in services[backend]["environment"], backend

        app_url = urlsplit(env[f"{prefix}_DATABASE_URL"])
        migration_url = urlsplit(env[f"{prefix}_MIGRATION_DATABASE_URL"])
        assert app_url.username == f"{backend}_app", backend
        assert migration_url.scheme == "postgresql+psycopg", backend
        assert migration_url.username != app_url.username, backend
        assert app_url.password == env[f"{prefix}_APP_DB_PASSWORD"], backend

        database = services[f"{backend}-db"]
        assert database["environment"]["APP_DB_USER"] == f"{backend}_app", backend
        assert any(
            volume.startswith("./infra/postgres/create-app-user.sh:/docker-entrypoint-initdb.d/")
            for volume in database["volumes"]
        ), backend


def test_nfr_arc_04_jwt_keys_come_from_configuration():
    services = compose_services()
    env = env_example()

    receivers = {
        key: {name for name, service in services.items() if key in service.get("environment", {})}
        for key in ("JWT_PRIVATE_KEY", "JWT_PUBLIC_KEY")
    }
    assert receivers["JWT_PRIVATE_KEY"] == {"core"}
    assert receivers["JWT_PUBLIC_KEY"] == {"ticketing", "notification"}

    for key in ("JWT_PRIVATE_KEY", "JWT_PUBLIC_KEY"):
        assert env[key].startswith("replace-with-"), f"{key} in .env.example must be a placeholder"
        assert "BEGIN" not in env[key]

    # No service is told where to fetch a key; notification has no route to core at all.
    for name, service in services.items():
        for variable in service.get("environment", {}):
            assert "JWKS" not in variable, name
    notification_values = services["notification"]["environment"].values()
    assert not any("CORE" in str(value).upper() for value in notification_values)


def deploy_job() -> dict:
    workflow = REPO_ROOT / ".github" / "workflows" / "ci-cd.yml"
    document = yaml.safe_load(workflow.read_text(encoding="utf-8"))
    return document["jobs"]["container-build-and-deploy-check"]


KEY_STEP = "Generate a throwaway access-token key pair"


def github_env_values(text: str) -> dict[str, str]:
    """Parse the NAME<<DELIMITER ... DELIMITER entries a step appends to $GITHUB_ENV."""
    values, lines = {}, iter(text.splitlines())
    for line in lines:
        name, delimiter = line.split("<<", 1)
        values[name] = "\n".join(iter(lambda: next(lines), delimiter))
    return values


def test_nfr_sec_02_deploy_job_generates_a_throwaway_key_pair():
    # ADR-008, TD-010: the stack is thrown away, and so is its key pair. No GitHub secret.
    job = deploy_job()

    assert "environment" not in job
    assert "secrets.JWT" not in yaml.safe_dump(job)
    names = [step.get("name") for step in job["steps"]]
    assert names.index(KEY_STEP) < names.index("Deploy to development environment")

    smoke = next(step for step in job["steps"] if step.get("name", "").startswith("Smoke-check"))
    assert names.index(smoke["name"]) > names.index("Probe backend health and version endpoints")
    for call in ("/api/v1/accounts", "/api/v1/sessions", "/api/v1/accounts/me"):
        assert call in smoke["run"], call
    assert "curl -f" in smoke["run"] and "set -euo pipefail" in smoke["run"]


def test_nfr_sec_02_key_step_exports_a_valid_pair_without_printing_it(tmp_path):
    from cryptography.hazmat.primitives import serialization

    from core.accounts.tokens import load_signing_key

    step = next(step for step in deploy_job()["steps"] if step.get("name") == KEY_STEP)
    github_env = tmp_path / "github_env"
    result = subprocess.run(
        ["bash", "-c", step["run"]], env={"PATH": "/usr/bin:/bin", "GITHUB_ENV": str(github_env)},
        capture_output=True, text=True, check=True,
    )

    # GitHub consumes `::add-mask::` workflow commands instead of showing them in the log.
    shown = [
        line for line in (result.stdout + result.stderr).splitlines()
        if not line.startswith("::add-mask::")
    ]
    assert not any("BEGIN" in line for line in shown)
    values = github_env_values(github_env.read_text(encoding="utf-8"))
    assert set(values) == {"JWT_PRIVATE_KEY", "JWT_PUBLIC_KEY"}
    private_key = load_signing_key(values["JWT_PRIVATE_KEY"])
    public_pem = private_key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    ).decode()
    assert values["JWT_PUBLIC_KEY"].strip() == public_pem.strip()


# A PEM private key header; the pattern is split so this file does not match itself.
PRIVATE_KEY = re.compile("-----BEGIN ([A-Z]+ )?" + "PRIVATE KEY-----")


def test_nfr_sec_02_no_key_material_committed():
    listed = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=REPO_ROOT, capture_output=True, check=True,
    ).stdout.decode().split("\0")
    offenders = []
    for name in filter(None, listed):
        path = REPO_ROOT / name
        if path.is_file() and PRIVATE_KEY.search(path.read_text(encoding="utf-8", errors="ignore")):
            offenders.append(name)
    assert offenders == []

    env = env_example()
    for key in ("JWT_PRIVATE_KEY", "JWT_PUBLIC_KEY", "STAFF_BOOTSTRAP_PASSWORD"):
        assert env[key].startswith("replace-with-"), key


def test_nfr_avl_04_core_worker_service_configured():
    """add-event-publishing TD-007: core-worker runs the core image as its own service, and
    replaces core-dispatcher."""
    from core.worker import BACKOFF_SECONDS

    services = compose_services()
    worker, api = services["core-worker"], services["core"]

    assert "core-dispatcher" not in services
    assert worker["image"] == api["image"]
    assert worker["build"] == api["build"]
    assert worker["command"] == ["python", "-m", "core.worker"]
    assert worker["restart"] == "unless-stopped"
    assert worker["depends_on"] == {
        "core-migrate": {"condition": "service_completed_successfully"},
        "rabbitmq-definitions": {"condition": "service_completed_successfully"},
    }
    # The application role, as the API: it reads, marks and purges outbox_events.
    assert set(worker["environment"]) == {
        "APP_VERSION",
        "GIT_COMMIT",
        "CORE_DATABASE_URL",
        "RABBITMQ_URL",
    }
    # Every variable it reads is listed in .env.example; it needs no new one.
    assert set(worker["environment"]) <= set(env_example())
    assert "ports" not in worker
    healthcheck = worker["healthcheck"]
    assert healthcheck["test"] == ["CMD", "python", "-m", "core.worker", "--healthcheck"]
    interval = int(healthcheck["interval"].removesuffix("s"))
    # Unhealthy within one failing run: the checks fit inside the backoff, with no start period.
    assert interval * healthcheck["retries"] < sum(BACKOFF_SECONDS)
    assert "start_period" not in healthcheck


def test_nfr_obs_04_production_deploy_removes_renamed_services():
    """add-event-publishing TD-007: the production `up` and both rollback `up`s remove orphans, so
    an old core-dispatcher never keeps running next to core-worker."""
    workflow = REPO_ROOT / ".github" / "workflows" / "ci-cd.yml"
    job = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"]["deploy-production"]
    script = "\n".join(step.get("run", "") for step in job["steps"])
    # Join continued lines and split `a || b`, so each command reads as one.
    commands = [
        command.strip()
        for line in script.replace("\\\n", " ").splitlines()
        for command in line.split("||")
        if "docker compose" in command and " up " in command
    ]

    assert len(commands) == 3
    for command in commands:
        assert "--remove-orphans" in command, command


def test_nfr_dep_06_production_probe_checks_broker_and_workers():
    """add-broker-observability TD-007: the APIs do not use the broker, so the probe checks it."""
    workflow = REPO_ROOT / ".github" / "workflows" / "ci-cd.yml"
    jobs = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"]
    script = jobs["deploy-production"]["steps"][0]["run"]

    probe = script[script.index("probe() {") : script.index("report_observability() {")]
    gated = "containers rabbitmq rabbitmq-definitions core-worker notification-worker"
    assert f"{gated} > /dev/null 2>&1 || ok=false" in probe
    assert "logs --tail 50" in probe

    # The checker is copied out of the checkout before the first probe, so a rollback to a commit
    # that predates it still runs it; services that commit does not define are skipped.
    copy = script.index('cp infra/deploy/check-containers.sh "$checker"')
    assert copy < script.index('if probe "$commit"')
    assert 'checker="$RUNNER_TEMP/check-containers.sh"' in script
    assert "config --services" in script

    # Observability is reported after a healthy deploy and never fails it.
    assert "containers --report prometheus alertmanager grafana loki alloy || true" in script
    healthy = script[script.index('if probe "$commit"') : script.index("exit 0")]
    assert "report_observability" in healthy

    # Development waits for every container healthcheck, now including Grafana's ~90 s first start.
    readiness = next(
        step["run"]
        for step in deploy_job()["steps"]
        if step.get("name") == "Verify service readiness and health probes"
    )
    assert "TIMEOUT=180" in readiness


def test_nfr_sec_05_web_proxy_blocks_backend_metrics():
    # add-service-request-metrics TD-004: /metrics is for Prometheus on the internal network only.
    config = (REPO_ROOT / "web" / "nginx.conf").read_text(encoding="utf-8")
    blocks = re.findall(r"location ~ (\S+) \{\s*return (\d+);\s*\}", config)
    pattern = next(regex for regex, status in blocks if status == "404" and "metrics" in regex)
    blocked = re.compile(pattern)

    for component in ("core", "ticketing", "notification"):
        assert blocked.search(f"/api/{component}/metrics"), component
        assert blocked.search(f"/api/{component}/metrics/"), component
        # Every other backend route is still proxied.
        assert not blocked.search(f"/api/{component}/health"), component
        assert not blocked.search(f"/api/{component}/api/v1/metrics-report"), component
        assert f"location /api/{component}/ {{" in config, component
