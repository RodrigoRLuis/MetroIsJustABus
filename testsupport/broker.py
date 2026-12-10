"""Load the broker definitions and provision its client users, as `rabbitmq-definitions` does."""

import os
import secrets
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
LOADER = ROOT / "infra" / "rabbitmq" / "load-definitions.sh"
DEFINITIONS = ROOT / "infra" / "rabbitmq" / "definitions.json"

# Broker client user -> the variable holding its password (secure-broker-access TD-002, ADR-016).
CLIENT_PASSWORD_VARIABLES = {
    "core": "RABBITMQ_CORE_PASSWORD",
    "ticketing": "RABBITMQ_TICKETING_PASSWORD",
    "notification": "RABBITMQ_NOTIFICATION_PASSWORD",
    "dlq-replay": "RABBITMQ_DLQ_REPLAY_PASSWORD",
}


def fresh_passwords() -> dict[str, str]:
    """A throwaway password per client user, never a committed value."""
    return {user: secrets.token_hex(16) for user in CLIENT_PASSWORD_VARIABLES}


def loader_environment(
    admin_url: str, management_url: str, passwords: dict[str, str]
) -> dict[str, str]:
    admin = urlsplit(admin_url)
    return {
        **os.environ,
        "RABBITMQ_DEFAULT_USER": unquote(admin.username or ""),
        "RABBITMQ_DEFAULT_PASS": unquote(admin.password or ""),
        "RABBITMQ_MANAGEMENT_URL": management_url,
        "RABBITMQ_DEFINITIONS_FILE": str(DEFINITIONS),
        "RABBITMQ_DEFINITIONS_ATTEMPTS": "1",
        **{CLIENT_PASSWORD_VARIABLES[user]: value for user, value in passwords.items()},
    }


def load_definitions(
    admin_url: str, management_url: str, passwords: dict[str, str] | None = None
) -> dict[str, str]:
    """Run the loader as the administrator; return the client passwords it provisioned."""
    passwords = passwords or fresh_passwords()
    subprocess.run(
        ["sh", str(LOADER)],
        env=loader_environment(admin_url, management_url, passwords),
        check=True,
        timeout=30,
    )
    return passwords


def client_url(admin_url: str, user: str, password: str) -> str:
    """The admin URL's host and port, with a client user's credentials."""
    broker = urlsplit(admin_url)
    return f"amqp://{user}:{password}@{broker.hostname}:{broker.port or 5672}/"
