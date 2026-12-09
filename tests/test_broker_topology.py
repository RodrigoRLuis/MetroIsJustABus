from pathlib import Path
from urllib.parse import urlsplit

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
    assert env["RABBITMQ_URL"].endswith("@rabbitmq:5672/")
    assert urlsplit(env["RABBITMQ_URL"]).password == env["RABBITMQ_PASSWORD"]
    assert worker_environment["RABBITMQ_URL"] == "${RABBITMQ_URL}"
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
    assert load_step["run"] == "sh infra/rabbitmq/load-definitions.sh"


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
