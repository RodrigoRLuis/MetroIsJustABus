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


def test_nfr_dep_03_runtime_topology_configuration():
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    integration = yaml.safe_load(
        (ROOT / "docker-compose.integration.yml").read_text(encoding="utf-8")
    )
    env = _env_example()
    rabbitmq = compose["services"]["rabbitmq"]
    core_environment = compose["services"]["core"]["environment"]

    assert env["RABBITMQ_PASSWORD"]
    assert env["RABBITMQ_URL"].endswith("@rabbitmq:5672/")
    assert urlsplit(env["RABBITMQ_URL"]).password == env["RABBITMQ_PASSWORD"]
    assert env["RABBITMQ_MANAGEMENT_URL"] == "http://rabbitmq:15672/api"
    assert core_environment["RABBITMQ_URL"] == "${RABBITMQ_URL}"
    assert (
        core_environment["RABBITMQ_MANAGEMENT_URL"]
        == "${RABBITMQ_MANAGEMENT_URL:?set RABBITMQ_MANAGEMENT_URL in the env file}"
    )
    assert rabbitmq["environment"]["RABBITMQ_DEFAULT_PASS"] == (
        "${RABBITMQ_PASSWORD:?set RABBITMQ_PASSWORD in the env file}"
    )
    assert "rabbitmq-data:/var/lib/rabbitmq" in rabbitmq["volumes"]
    assert "ports" not in rabbitmq
    assert not any("definitions.json" in volume for volume in rabbitmq["volumes"])
    assert not any("start-with-user.sh" in volume for volume in rabbitmq["volumes"])
    assert "command" not in rabbitmq
    assert "127.0.0.1:15673:15672" in integration["services"]["rabbitmq"]["ports"]


def test_nfr_dep_03_ci_broker_provides_management_api():
    workflow = yaml.safe_load(
        (ROOT / ".github" / "workflows" / "ci-cd.yml").read_text(encoding="utf-8")
    )
    job = workflow["jobs"]["backend-quality-and-tests"]
    rabbitmq = job["services"]["rabbitmq"]

    assert rabbitmq["image"] == "rabbitmq:4-management-alpine"
    assert "15672:15672" in rabbitmq["ports"]
    assert job["env"]["CI"] == "true"
    assert job["env"]["RABBITMQ_URL"] == job["env"]["TEST_RABBITMQ_URL"]
    assert job["env"]["RABBITMQ_MANAGEMENT_URL"] == "http://localhost:15672/api"
