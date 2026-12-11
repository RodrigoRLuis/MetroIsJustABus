from pathlib import Path
from urllib.parse import urlsplit

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def _env_example() -> dict[str, str]:
    values = {}
    for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            name, _, value = line.partition("=")
            values[name.strip()] = value.strip()
    return values


def test_nfr_dep_03_declarative_topology_configuration():
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    integration = yaml.safe_load(
        (ROOT / "docker-compose.integration.yml").read_text(encoding="utf-8")
    )
    env = _env_example()
    rabbitmq = compose["services"]["rabbitmq"]
    worker_environment = compose["services"]["core-worker"]["environment"]

    assert env["RABBITMQ_PASSWORD"]
    # Every client connects as its own user (test_nfr_sec_02_each_client_url_uses_its_own_password).
    assert "RABBITMQ_URL" not in env
    assert worker_environment["RABBITMQ_URL"].endswith("@rabbitmq:5672/")
    assert "RABBITMQ_MANAGEMENT_URL" not in worker_environment
    assert rabbitmq["environment"]["RABBITMQ_DEFAULT_PASS"] == (
        "${RABBITMQ_PASSWORD:?set RABBITMQ_PASSWORD in the env file}"
    )
    # Definitions imported at boot stop RabbitMQ from creating the user from the environment, so
    # the broker gets only its data volume and a one-off step loads the topology once it is healthy.
    # The JSON logging config (add-broker-observability TD-005) is the only other mount, and it
    # loads no definitions.
    logging_conf = "./infra/rabbitmq/conf.d/20-logging.conf"
    assert rabbitmq["volumes"] == [
        "rabbitmq-data:/var/lib/rabbitmq",
        f"{logging_conf}:/etc/rabbitmq/conf.d/20-logging.conf:ro",
    ]
    assert "definitions" not in (ROOT / logging_conf).read_text(encoding="utf-8")
    assert "ports" not in rabbitmq
    assert "command" not in rabbitmq
    assert "127.0.0.1:15673:15672" in integration["services"]["rabbitmq"]["ports"]

    loader = compose["services"]["rabbitmq-definitions"]
    assert loader["image"] == rabbitmq["image"]
    assert loader["depends_on"] == {"rabbitmq": {"condition": "service_healthy"}}
    for credential in ("RABBITMQ_DEFAULT_USER", "RABBITMQ_DEFAULT_PASS"):
        assert loader["environment"][credential] == rabbitmq["environment"][credential]
    assert urlsplit(env["RABBITMQ_MANAGEMENT_URL"]).hostname == "rabbitmq"
    assert (
        "./infra/rabbitmq/definitions.json:/etc/rabbitmq/definitions.json:ro" in loader["volumes"]
    )
    for consumer in ("core-worker", "notification-worker"):
        assert compose["services"][consumer]["depends_on"]["rabbitmq-definitions"] == {
            "condition": "service_completed_successfully"
        }
    # Neither API uses the broker, so a broker outage must not keep it from starting.
    for api in ("core", "notification"):
        assert "rabbitmq-definitions" not in compose["services"][api]["depends_on"], api
        assert "RABBITMQ_URL" not in compose["services"][api]["environment"], api


def test_nfr_dep_03_ci_broker_loads_declarative_definitions():
    workflow = yaml.safe_load(
        (ROOT / ".github" / "workflows" / "ci-cd.yml").read_text(encoding="utf-8")
    )
    job = workflow["jobs"]["backend-quality-and-tests"]
    rabbitmq = job["services"]["rabbitmq"]

    assert rabbitmq["image"] == "rabbitmq:4-management-alpine"
    assert "15672:15672" in rabbitmq["ports"]
    assert job["env"]["CI"] == "true"
    assert job["env"]["RABBITMQ_URL"] == job["env"]["TEST_RABBITMQ_URL"]
    steps = {step.get("name"): step for step in job["steps"]}
    load_step = steps["Load declarative RabbitMQ definitions"]
    assert load_step["run"].rstrip().endswith("sh infra/rabbitmq/load-definitions.sh")
    # The loader refuses to run without the client passwords: each gets a throwaway value.
    from testsupport.broker import CLIENT_PASSWORD_VARIABLES

    for variable in CLIENT_PASSWORD_VARIABLES.values():
        assert variable in load_step["run"], variable
    assert 'export "$variable=$(openssl rand -hex 16)"' in load_step["run"]


DEFINITIONS = ROOT / "infra" / "rabbitmq" / "definitions.json"


def _definitions() -> dict:
    import json

    return json.loads(DEFINITIONS.read_text(encoding="utf-8"))


# secure-broker-access TD-001 (ADR-016): what each client may write (publish to, bind into) and
# read (consume, purge, bind from). RabbitMQ checks the default exchange as `amq.default`.
EXPECTED_RIGHTS = {
    "core": {"write": {"core.events.v1"}, "read": set()},
    "ticketing": {"write": set(), "read": {"ticketing.core-events.v1"}},
    "notification": {"write": {"notification.retry"}, "read": {"notification.core-events.v1"}},
    "dlq-replay": {
        "write": {"amq.default"},
        "read": {"ticketing.core-events.v1.dlq", "notification.core-events.v1.dlq"},
    },
}


def test_nfr_sec_05_definitions_grant_least_privilege():
    import re

    definitions = _definitions()
    # Every exchange and queue of the topology, plus the default exchange: what a pattern can reach.
    resources = (
        {exchange["name"] for exchange in definitions["exchanges"]}
        | {queue["name"] for queue in definitions["queues"]}
        | {"amq.default"}
    )
    permissions = {entry["user"]: entry for entry in definitions["permissions"]}

    assert set(permissions) == set(EXPECTED_RIGHTS)
    for user, entry in permissions.items():
        assert entry["vhost"] == "/", user
        # No client may declare, delete or change any part of the topology.
        assert entry["configure"] == "^$", user
        for right in ("write", "read"):
            # RabbitMQ matches the whole pattern against the resource name.
            granted = {name for name in resources if re.search(entry[right], name)}
            assert granted == EXPECTED_RIGHTS[user][right], (user, right)

    # Passwords come only from the environment (TD-002): no user, password or hash is committed.
    assert "users" not in definitions
    assert "password" not in DEFINITIONS.read_text(encoding="utf-8")


def test_nfr_com_05_retry_policy_returns_to_own_primary_queue():
    """add-event-delivery-retries TD-005: an expired retry goes back to its own consumer only."""
    import json
    import re

    definitions = json.loads(
        (ROOT / "infra" / "rabbitmq" / "definitions.json").read_text(encoding="utf-8")
    )
    queues = {queue["name"] for queue in definitions["queues"]}
    policies = {policy["name"]: policy for policy in definitions["policies"]}

    for consumer in ("ticketing", "notification"):
        primary = f"{consumer}.core-events.v1"
        policy = policies[f"{consumer}-retry"]
        assert policy["apply-to"] == "queues"
        # The pattern matches the retry queue and no other queue of the topology.
        assert {name for name in queues if re.search(policy["pattern"], name)} == {
            f"{primary}.retry"
        }
        assert policy["definition"] == {
            # A ceiling for a message without its own expiration; the longest delay is 8 s.
            "message-ttl": 8000,
            # The default exchange routes by queue name: back through core.events.v1 a trip
            # event would reach the other consumer again.
            "dead-letter-exchange": "",
            "dead-letter-routing-key": primary,
        }
        # No other policy reaches the retry queue, whatever its priority.
        others = [
            name
            for name, other in policies.items()
            if name != policy["name"] and re.search(other["pattern"], f"{primary}.retry")
        ]
        assert others == []


def _run_loader(**overrides: str):
    """Run the loader against a management URL nobody listens on: validation must stop it first."""
    import subprocess

    from testsupport.broker import CLIENT_PASSWORD_VARIABLES, LOADER, loader_environment

    env = loader_environment(
        "amqp://admin:admin-password@127.0.0.1:1/",
        "http://127.0.0.1:1/api",
        {user: f"valid-{user}-password-0123" for user in CLIENT_PASSWORD_VARIABLES},
    )
    env.update(overrides)
    return subprocess.run(
        ["sh", str(LOADER)], env=env, capture_output=True, text=True, timeout=30
    )


@pytest.mark.parametrize(
    ("variable", "value", "reason"),
    [
        ("RABBITMQ_CORE_PASSWORD", "", "is not set"),
        ("RABBITMQ_TICKETING_PASSWORD", "replace-with-ticketing-password", "placeholder"),
        ("RABBITMQ_NOTIFICATION_PASSWORD", "short-but-ok", "at least 16"),
        ("RABBITMQ_DLQ_REPLAY_PASSWORD", "has@sign/and:colon-0123456789", "may hold only"),
        ("RABBITMQ_CORE_PASSWORD", 'quote"breaks-json-0123456', "may hold only"),
        ("RABBITMQ_DEFAULT_PASS", "replace-with-broker-admin-password", "placeholder"),
    ],
)
def test_nfr_sec_02_provisioning_rejects_placeholder_or_unsafe_password(variable, value, reason):
    """TD-002: refused before any request, naming the variable but never its value."""
    result = _run_loader(**{variable: value})

    assert result.returncode == 1
    assert variable in result.stderr
    assert reason in result.stderr
    if value:
        assert value not in result.stdout + result.stderr
    # It never reached the request stage.
    assert "not loaded" not in result.stderr


def test_nfr_sec_02_provisioning_accepts_valid_passwords_without_printing_them():
    """Valid values pass validation (the unreachable API then fails the run), unprinted."""
    result = _run_loader(RABBITMQ_DEFINITIONS_ATTEMPTS="1")

    assert result.returncode == 1
    assert "not loaded after 1 attempts" in result.stderr
    assert "password-0123" not in result.stdout + result.stderr


def test_nfr_sec_05_loader_users_match_definitions_permissions():
    """A user with permissions but no password, or the reverse, fails every import."""
    import re

    from testsupport.broker import CLIENT_PASSWORD_VARIABLES, LOADER

    clients = re.search(r'^clients="([^"]+)"$', LOADER.read_text(encoding="utf-8"), re.M).group(1)
    pairs = dict(client.split(":") for client in clients.split())
    assert pairs == CLIENT_PASSWORD_VARIABLES
    assert set(pairs) == {entry["user"] for entry in _definitions()["permissions"]}


# The broker clients in docker-compose.yml and the user each connects as (TD-003).
CLIENT_SERVICES = {
    "core-worker": "core",
    "ticketing": "ticketing",
    "notification-worker": "notification",
}


def test_nfr_sec_02_each_client_url_uses_its_own_password():
    """secure-broker-access TD-003: one variable per secret, so the URL and the provisioned password
    always agree, and Compose refuses to start without it."""
    from testsupport.broker import CLIENT_PASSWORD_VARIABLES

    services = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))["services"]
    for service, user in CLIENT_SERVICES.items():
        variable = CLIENT_PASSWORD_VARIABLES[user]
        assert services[service]["environment"]["RABBITMQ_URL"] == (
            f"amqp://{user}:${{{variable}:?set {variable} in the env file}}@rabbitmq:5672/"
        ), service
    # The loader provisions every client user with the same variables.
    loader = services["rabbitmq-definitions"]["environment"]
    for variable in CLIENT_PASSWORD_VARIABLES.values():
        assert loader[variable] == f"${{{variable}:?set {variable} in the env file}}", variable
    # Only the broker and its loader know the administrator's password.
    for name, service in services.items():
        if name not in {"rabbitmq", "rabbitmq-definitions"}:
            assert "RABBITMQ_PASSWORD" not in str(service.get("environment", {})), name


def test_nfr_sec_02_no_broker_password_committed():
    """No broker password in the example configuration, the Compose file or the definitions."""
    import re

    from testsupport.broker import CLIENT_PASSWORD_VARIABLES

    env = _env_example()
    for variable in ("RABBITMQ_PASSWORD", *CLIENT_PASSWORD_VARIABLES.values()):
        assert env[variable].startswith("replace-with-"), variable
    assert not any("RABBITMQ_URL" in name for name in env)
    # Every amqp:// URL in Compose takes its password from a variable, never a literal.
    compose_text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    for credentials in re.findall(r"amqp://([^@\s]+)@", compose_text):
        assert re.fullmatch(r"[a-z-]+:\$\{RABBITMQ_[A-Z_]+_PASSWORD:\?[^}]+\}", credentials)
    assert "metro_dev_password" not in compose_text + DEFINITIONS.read_text(encoding="utf-8")


def test_nfr_sec_05_broker_only_on_internal_network():
    """TD-006: the broker answers only its loader, its clients and Prometheus."""
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    services = compose["services"]

    assert compose["networks"]["broker"]["internal"] is True
    # Without an address on the network, the host cannot reach the broker's container IP either.
    inhibit = "com.docker.network.bridge.inhibit_ipv4"
    assert compose["networks"]["broker"]["driver_opts"] == {inhibit: "true"}
    assert "ports" not in services["rabbitmq"]
    assert services["rabbitmq"]["networks"] == ["broker"]
    assert services["rabbitmq-definitions"]["networks"] == ["broker"]
    on_broker = {name for name, service in services.items() if "broker" in service["networks"]}
    assert on_broker == {
        "rabbitmq",
        "rabbitmq-definitions",
        "core-worker",
        "ticketing",
        "notification-worker",
        "dlq-replay",
        "prometheus",
    }
    # Web, the APIs without a broker client, the databases and the other observability services
    # cannot even resolve the broker's name.
    for name in ("web", "core", "notification", "grafana", "core-db"):
        assert services[name]["networks"] == ["app"], name

    # Host-run tests lift the restriction in their own override only.
    integration = yaml.safe_load(
        (ROOT / "docker-compose.integration.yml").read_text(encoding="utf-8")
    )
    assert integration["networks"] == {
        "broker": {"internal": False, "driver_opts": {inhibit: "false"}}
    }


def test_nfr_dep_03_broker_healthcheck_waits_for_its_cookie():
    """verify-broker-failure-recovery TD-008: the healthcheck's CLI tools run as root and would
    create the Erlang cookie themselves if the broker had not yet, leaving a cookie the broker
    cannot read (eacces) in the volume. They run only once the broker's own cookie exists."""
    services = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))["services"]
    healthcheck = services["rabbitmq"]["healthcheck"]
    kind, command = healthcheck["test"]
    assert kind == "CMD-SHELL"
    assert command.startswith("[ -f /var/lib/rabbitmq/.erlang.cookie ] && ")
    assert "rabbitmq-diagnostics -q check_running" in command
    assert healthcheck["start_period"] == "60s"


def test_nfr_rel_04_broker_keeps_a_fixed_node_name():
    """secure-broker-access TD-009: RabbitMQ stores its data under rabbit@<hostname>, so a recreated
    container must keep the hostname, or it starts empty while the old data stays unread."""
    services = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))["services"]
    assert services["rabbitmq"]["hostname"] == "${RABBITMQ_HOSTNAME:-rabbitmq}"
    env_example = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    assert "RABBITMQ_HOSTNAME=rabbitmq" in env_example
