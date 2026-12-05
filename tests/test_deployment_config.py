"""Deployment configuration checks that need no running containers.

Requirements: NFR-DEP-08, NFR-ARC-04, NFR-SEC-01.
"""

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
