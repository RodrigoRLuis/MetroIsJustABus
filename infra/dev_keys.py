"""Write a fresh RS256 key pair for access tokens into a git-ignored env file (ADR-005, ADR-008),
and fill the broker passwords it still lacks (ADR-016).

Used for a local `.env` and, on the production VM, for `/opt/metroisjustabus/.env`. CI development
deployments generate throwaway values in the deploy job instead (ADR-008). Usage:
    python infra/dev_keys.py .env
The file is created from .env.example when missing. JWT_PRIVATE_KEY and JWT_PUBLIC_KEY are replaced
on every run. A broker password is written only when it is missing, empty or still a `replace-with-`
placeholder, so rerunning the script to rotate the key pair never changes a broker password: the
broker keeps its administrator password from its first start, and a client password changes only
with a redeploy.
"""

import secrets
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = REPO_ROOT / ".env.example"
BROKER_PASSWORDS = (
    "RABBITMQ_PASSWORD",
    "RABBITMQ_CORE_PASSWORD",
    "RABBITMQ_TICKETING_PASSWORD",
    "RABBITMQ_NOTIFICATION_PASSWORD",
    "RABBITMQ_DLQ_REPLAY_PASSWORD",
)
PLACEHOLDER = "replace-with-"


def generate_key_pair() -> tuple[str, str]:
    private = subprocess.run(
        ["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048"],
        capture_output=True, text=True, check=True,
    ).stdout
    public = subprocess.run(
        ["openssl", "pkey", "-pubout"], input=private, capture_output=True, text=True, check=True
    ).stdout
    return private, public


def env_value(pem: str) -> str:
    # One line with \n escapes inside double quotes, which docker compose expands to newlines.
    return '"' + pem.strip().replace("\n", "\\n") + '"'


def current_values(lines: list[str]) -> dict[str, str]:
    values = {}
    for line in lines:
        if "=" in line and not line.lstrip().startswith("#"):
            name, _, value = line.partition("=")
            values[name.strip()] = value.strip()
    return values


def write_keys(target: Path) -> None:
    if target.resolve() == EXAMPLE.resolve():
        raise SystemExit(".env.example is committed and must hold placeholders only")
    source = target if target.exists() else EXAMPLE
    source_lines = source.read_text(encoding="utf-8").splitlines()
    private, public = generate_key_pair()
    values = {"JWT_PRIVATE_KEY": env_value(private), "JWT_PUBLIC_KEY": env_value(public)}
    existing = current_values(source_lines)
    # 32 hex characters: long enough for the broker's checks, and safe in an amqp:// URL unescaped.
    filled = [
        name
        for name in BROKER_PASSWORDS
        if not existing.get(name) or existing[name].startswith(PLACEHOLDER)
    ]
    values.update({name: secrets.token_hex(16) for name in filled})

    lines, written = [], set()
    for line in source_lines:
        name = line.split("=", 1)[0].strip()
        if name in values and not line.lstrip().startswith("#"):
            lines.append(f"{name}={values[name]}")
            written.add(name)
        else:
            lines.append(line)
    lines.extend(f"{name}={value}" for name, value in values.items() if name not in written)

    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    target.chmod(0o600)
    print(f"Wrote JWT_PRIVATE_KEY and JWT_PUBLIC_KEY to {target}")
    if filled:
        print(f"Filled {', '.join(filled)} (never printed)")


if __name__ == "__main__":
    write_keys(Path(sys.argv[1] if len(sys.argv) > 1 else ".env"))
