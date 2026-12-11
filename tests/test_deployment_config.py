"""Deployment configuration checks that need no running containers.

Requirements: NFR-DEP-08, NFR-ARC-04, NFR-SEC-01, NFR-SEC-02, NFR-DEP-05.
"""

import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import pytest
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
    # Every env-file variable it uses is in .env.example: its broker URL is built from its own
    # password (secure-broker-access TD-003).
    used = set(re.findall(r"\$\{([A-Z_]+)", str(worker["environment"])))
    assert used == {"APP_VERSION", "GIT_COMMIT", "CORE_DATABASE_URL", "RABBITMQ_CORE_PASSWORD"}
    assert used <= set(env_example())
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
    # Join continued lines and split `a || b` and `a && b`, so each command reads as one.
    commands = [
        command.strip()
        for line in script.replace("\\\n", " ").splitlines()
        for command in re.split(r"\|\||&&", line)
        # The rollback runs Compose through an array that adds its hostname override.
        if " up " in command and ("docker compose" in command or "${rollback[@]}" in command)
    ]

    # The production `up`, the two rollback `up`s, and the Alertmanager recreate after each
    # (link-alert-emails-to-grafana TD-005).
    assert len(commands) == 5
    for command in commands:
        assert "--remove-orphans" in command, command


def test_nfr_obs_05_ci_checks_alertmanager_config():
    """link-alert-emails-to-grafana TD-004: the rendered Alertmanager configuration and its
    templates are parsed by amtool, right after the Prometheus checks."""
    workflow = REPO_ROOT / ".github" / "workflows" / "ci-cd.yml"
    job = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"]["backend-quality-and-tests"]
    names = [step.get("name") for step in job["steps"]]
    promtool = names.index("Check Prometheus config and test alert rules (promtool)")
    step = job["steps"][promtool + 1]
    assert step["name"] == "Check Alertmanager config and templates (amtool)"
    script = step["run"]
    assert "docker compose --env-file .env.example config --format json" in script
    assert "configs['alertmanager-config']['content']" in script
    assert "configs['alertmanager-grafana-url']['content']" in script
    assert "cp infra/observability/alertmanager/email.tmpl" in script
    assert "['services']['alertmanager']['image']" in script
    assert "check-config /etc/alertmanager/alertmanager.yml" in script


def test_nfr_dep_06_deploy_recreates_alertmanager():
    """TD-005: `up` keeps a running Alertmanager on its old rendered configuration, so the deploy
    recreates it after `up` and before the probes, and the rollback does so without failing."""
    workflow = REPO_ROOT / ".github" / "workflows" / "ci-cd.yml"
    job = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"]["deploy-production"]
    script = job["steps"][0]["run"].replace("\\\n", " ")
    recreate = "up -d --no-deps --force-recreate --remove-orphans alertmanager"
    release = re.search(r"if (docker compose .*?); then", script).group(1)
    parts = [part.strip() for part in release.split("&&")]
    assert parts[0] == "docker compose --env-file .env up --build -d --remove-orphans"
    assert parts[1] == f"docker compose --env-file .env {recreate}"
    assert parts[2] == 'probe "$commit"'
    rollback_up = script.index('"${rollback[@]}" up -d --no-build --remove-orphans')
    rollback_recreate = script.index(f'"${{rollback[@]}}" {recreate} || true')
    assert rollback_up < rollback_recreate < script.index('if probe "$previous_short"')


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
    assert copy < script.index('probe "$commit"; then')
    assert 'checker="$RUNNER_TEMP/check-containers.sh"' in script
    assert "config --services" in script

    # Observability is reported after a healthy deploy and never fails it.
    assert "containers --report prometheus alertmanager grafana loki alloy || true" in script
    healthy = script[script.index('probe "$commit"; then') : script.index("exit 0")]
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


BROKER_STEP = "Generate throwaway broker passwords"


def test_nfr_sec_02_dev_deploy_generates_broker_passwords(tmp_path):
    """secure-broker-access TD-007: the development stack's broker passwords exist only for the run,
    are masked before anything can print them, and replace the placeholders of .env.example."""
    import os
    import shutil

    steps = deploy_job()["steps"]
    names = [step.get("name") for step in steps]
    # Generated before Compose first reads the configuration.
    assert names.index(BROKER_STEP) < names.index("Validate Compose configuration")
    step = steps[names.index(BROKER_STEP)]
    github_env = tmp_path / "github_env"
    result = subprocess.run(
        # A full path: on Windows a bare `bash` resolves to System32's WSL launcher first.
        [shutil.which("bash"), "-c", step["run"]],
        env={"PATH": os.environ["PATH"], "GITHUB_ENV": str(github_env)},
        capture_output=True, text=True, check=True,
    )

    written = dict(
        line.split("=", 1) for line in github_env.read_text(encoding="utf-8").splitlines()
    )
    assert set(written) == {
        "RABBITMQ_PASSWORD",
        "RABBITMQ_CORE_PASSWORD",
        "RABBITMQ_TICKETING_PASSWORD",
        "RABBITMQ_NOTIFICATION_PASSWORD",
        "RABBITMQ_DLQ_REPLAY_PASSWORD",
    }
    assert len(set(written.values())) == 5
    for value in written.values():
        # Accepted by the broker's loader: long enough, and safe in an amqp:// URL.
        assert re.fullmatch(r"[0-9a-f]{32}", value)
        # The only line showing a value is the mask command GitHub consumes.
        assert [line for line in result.stdout.splitlines() if value in line] == [
            f"::add-mask::{value}"
        ]


def test_nfr_sec_05_dev_deploy_checks_broker_access():
    """secure-broker-access TD-008: once the stack is healthy, the deploy proves the broker is
    isolated and its users limited, with the same Compose command as the deployment."""
    steps = deploy_job()["steps"]
    names = [step.get("name") for step in steps]
    check = steps[names.index("Check broker isolation and permissions")]

    assert check["run"] == (
        "bash infra/deploy/check-broker-access.sh docker compose --env-file .env.example"
    )
    assert names.index("Verify service readiness and health probes") < names.index(check["name"])
    assert names.index(check["name"]) < names.index("Teardown deployment")
    # The isolation check runs inside notification: a step that stops it first starts it again.
    for step in steps[: names.index(check["name"])]:
        run = step.get("run", "")
        if "stop notification" in run:
            restart = run.index("up -d --wait notification")
            assert run.index("stop notification") < restart, step["name"]
    script = (REPO_ROOT / "infra" / "deploy" / "check-broker-access.sh").read_text(encoding="utf-8")
    for port in ("5672", "15672", "15692"):
        assert port in script
    for check_text in ("getaddrinfo('rabbitmq'", "notification.core-events.v1", "/api/overview",
                       'up%7Bjob%3D%22rabbitmq%22%7D'):
        assert check_text in script


# Stand-ins for the production runner's tools: git keeps the checked-out commit in a file, docker
# fails every Compose command of the broken commit as a missing .env variable does, and curl answers
# like a healthy stack running the checked-out commit.
STUB_GIT = """#!/bin/bash
case "$1" in
  reset) echo "$3" > "$STUB_STATE/head" ;;
  rev-parse) [ "$2" = "--short" ] && cut -c1-7 "$STUB_STATE/head" || cat "$STUB_STATE/head" ;;
esac
"""
STUB_DOCKER = """#!/bin/bash
echo "docker $*" >> "$STUB_STATE/calls"
[ "$1" = compose ] || exit 0
if [ "$(cat "$STUB_STATE/head")" = "$BROKEN_SHA" ]; then
  echo "required variable RABBITMQ_CORE_PASSWORD is missing a value" >&2
  exit 1
fi
case "$*" in
  *"config --services"*) echo "rabbitmq rabbitmq-definitions core-worker notification-worker" ;;
  *"ps -a --format"*) printf '%s\n' "rabbitmq|running|healthy|0" "rabbitmq-definitions|exited||0" \
      "core-worker|running|healthy|0" "notification-worker|running|healthy|0" ;;
esac
"""
STUB_CURL = """#!/bin/bash
for url; do :; done
case "$url" in
  */version) printf '{"commit":"%s"}' "$(cut -c1-7 "$STUB_STATE/head")" ;;
  *) printf '{"status":"ready"}' ;;
esac
"""


def run_production_deploy(tmp_path, env_text):
    """Runs deploy-production's script with stub git, docker and curl: the last healthy commit is
    good, and the pushed one fails every Compose command."""
    import os
    import shutil

    good, broken = "a" * 40, "b" * 40
    workflow = REPO_ROOT / ".github" / "workflows" / "ci-cd.yml"
    script = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"]["deploy-production"][
        "steps"
    ][0]["run"]
    stubs, state, work = tmp_path / "bin", tmp_path / "state", tmp_path / "work"
    for directory in (stubs, state, work / "infra" / "deploy"):
        directory.mkdir(parents=True)
    for name, text in (("git", STUB_GIT), ("docker", STUB_DOCKER), ("curl", STUB_CURL),
                       ("sleep", "#!/bin/bash\n")):
        (stubs / name).write_text(text, encoding="utf-8", newline="\n")
        (stubs / name).chmod(0o755)
    shutil.copy(REPO_ROOT / "infra" / "deploy" / "check-containers.sh", work / "infra" / "deploy")
    (state / "head").write_text(good + "\n", encoding="utf-8")
    (work / ".env").write_text(env_text + f"GIT_COMMIT={good[:7]}\n", encoding="utf-8")
    (work / ".last-healthy-commit").write_text(good + "\n", encoding="utf-8")

    result = subprocess.run(
        [shutil.which("bash"), "-c", script],
        cwd=work,
        env={
            "PATH": f"{stubs}{os.pathsep}{os.environ['PATH']}",
            "STUB_STATE": str(state),
            "BROKEN_SHA": broken,
            "GITHUB_SHA": broken,
            "RUNNER_TEMP": str(tmp_path),
        },
        capture_output=True, text=True, timeout=60,
    )
    calls_file = state / "calls"
    calls = calls_file.read_text(encoding="utf-8").splitlines() if calls_file.exists() else []
    return result, calls, work, good


PINNED = "RABBITMQ_HOSTNAME=4f2a9c1d7e3b\n"


def test_nfr_dep_06_failed_compose_up_rolls_back(tmp_path):
    """secure-broker-access TD-008: a release whose `docker compose up` fails, as it does when the
    VM's .env lacks a new broker password, is rolled back like one that fails its probes."""
    result, calls, work, good = run_production_deploy(tmp_path, PINNED)

    # The run fails, because the pushed commit is not live, but only after rolling back.
    assert result.returncode == 1, result.stderr
    assert f"Rolled back production to the last healthy commit {good[:7]}" in result.stdout
    ups = [call for call in calls if " up " in call]
    assert ups[0].endswith("up --build -d --remove-orphans")
    # The rollback target may predate the broker's fixed hostname: an override keeps its node name,
    # so the broker still reads its queued events (TD-009).
    pin = tmp_path / "broker-hostname.override.yml"
    assert ups[1].startswith("docker compose --env-file .env -f docker-compose.yml -f ")
    assert ups[1].endswith("broker-hostname.override.yml up -d --no-build --remove-orphans")
    assert yaml.safe_load(pin.read_text(encoding="utf-8")) == {
        "services": {"rabbitmq": {"hostname": "${RABBITMQ_HOSTNAME}"}}
    }
    assert (work / ".env").read_text(encoding="utf-8") == PINNED + f"GIT_COMMIT={good[:7]}\n"
    assert (work / ".last-healthy-commit").read_text(encoding="utf-8").strip() == good


def test_nfr_rel_04_production_deploy_needs_broker_hostname(tmp_path):
    """secure-broker-access TD-009: without a pinned node name the broker would start empty and
    still pass every probe, so production refuses to change anything."""
    result, calls, work, good = run_production_deploy(tmp_path, "")

    assert result.returncode == 1
    assert "RABBITMQ_HOSTNAME is not set in .env" in result.stdout
    assert calls == []
    assert (work / ".env").read_text(encoding="utf-8") == f"GIT_COMMIT={good[:7]}\n"


def test_nfr_dep_02_environments_use_separate_broker_credentials():
    """secure-broker-access TD-007: development runs on .env.example plus passwords generated for
    the run and leaves nothing behind; production reads only the VM's .env."""
    workflow = REPO_ROOT / ".github" / "workflows" / "ci-cd.yml"
    jobs = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"]

    def env_files(job: str) -> set[str]:
        runs = "\n".join(step.get("run", "") for step in jobs[job]["steps"])
        calls = re.findall(r"docker compose\b[^\n]*", runs)
        assert calls, job
        # Every Compose call names its env file, so none falls back to a stray .env.
        assert all("--env-file " in call for call in calls), job
        return set(re.findall(r"--env-file (\S+)", runs))

    development = jobs["container-build-and-deploy-check"]["steps"]
    names = [step.get("name") for step in development]
    assert env_files("container-build-and-deploy-check") == {".env.example"}
    assert names.index(BROKER_STEP) < min(
        index for index, step in enumerate(development) if "docker compose" in step.get("run", "")
    )
    assert development[-1]["run"].strip() == "docker compose --env-file .env.example down -v"
    assert development[-1].get("if") == "always()"

    assert env_files("deploy-production") == {".env"}
    assert ".env.example" not in yaml.safe_dump(jobs["deploy-production"])


STUB_COMPOSE = """#!/bin/bash
# Stands in for `docker compose ...`: `exec -T <service> ...` exits with $STATUS_<service>.
[ "$1" = exec ] || exit 1
service=${3//-/_}
variable="STATUS_$service"
exit "${!variable:-1}"
"""


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("3", "PASS: core cannot resolve the broker"),
        ("0", "FAIL: core, outside the broker network, resolves the broker"),
        ("1", "FAIL: core: the name lookup did not run (exit status 1)"),
        ("137", "FAIL: core: the name lookup did not run (exit status 137)"),
    ],
)
def test_nfr_sec_05_isolation_check_fails_when_lookup_cannot_run(tmp_path, status, expected):
    """secure-broker-access TD-008: only a failed name lookup proves isolation; a stopped container
    or a failing exec must not pass as one."""
    import os
    import shutil

    stubs = tmp_path / "stubs"
    stubs.mkdir()
    for name, text in (("compose", STUB_COMPOSE), ("sleep", "#!/bin/bash\n")):
        (stubs / name).write_text(text, encoding="utf-8", newline="\n")
        (stubs / name).chmod(0o755)
    result = subprocess.run(
        [shutil.which("bash"), str(REPO_ROOT / "infra" / "deploy" / "check-broker-access.sh"),
         str(stubs / "compose")],
        env={**os.environ, "PATH": f"{stubs}{os.pathsep}{os.environ['PATH']}",
             "STATUS_core": status, "STATUS_notification": "3"},
        capture_output=True, text=True,
    )

    output = result.stdout + result.stderr
    assert expected in output
    assert "PASS: notification cannot resolve the broker" in output
    # The stub fails every other check, so the script always exits non-zero here.
    assert result.returncode == 1


def test_nfr_tst_06_dev_deploy_runs_failure_recovery_tests():
    """verify-broker-failure-recovery TD-007: the failure tests run on every development deployment,
    on its own stack, after every check of the healthy stack and before teardown."""
    steps = deploy_job()["steps"]
    names = [step.get("name") for step in steps]
    step = steps[names.index("Run broker failure and recovery tests")]

    assert names.index("Check broker isolation and permissions") < names.index(step["name"])
    assert names.index("Set up Python for system tests") < names.index(step["name"])
    assert names.index(step["name"]) < names.index("Show service logs on failure")
    assert names.index(step["name"]) < names.index("Teardown deployment")
    assert "if" not in step
    assert step["env"] == {
        "SYSTEM_TEST_COMPOSE": "docker compose --env-file .env.example",
        "SYSTEM_TEST_DISPOSABLE_STACK": "yes",
        "SYSTEM_TEST_BASE_URL": "http://localhost:8080",
        "SYSTEM_TEST_STAFF_EMAIL": "${{ env.E2E_STAFF_EMAIL }}",
        "SYSTEM_TEST_STAFF_PASSWORD": "${{ env.E2E_STAFF_PASSWORD }}",
    }
    assert "python -m pytest -m system tests/system" in step["run"]
    assert names.index("Create the end-to-end staff account") < names.index(step["name"])

    logs = steps[names.index("Show service logs on failure")]
    assert logs["if"] == "failure()"
    for service in ("rabbitmq", "core-worker", "ticketing", "notification-worker"):
        assert service in logs["run"].split(), service


def test_nfr_tst_06_production_never_runs_system_tests():
    """TD-002: the tests stop containers, so production sets none of the variables enabling them."""
    workflow = REPO_ROOT / ".github" / "workflows" / "ci-cd.yml"
    job = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"]["deploy-production"]

    assert "SYSTEM_TEST_" not in yaml.safe_dump(job)
    assert "tests/system" not in yaml.safe_dump(job)
