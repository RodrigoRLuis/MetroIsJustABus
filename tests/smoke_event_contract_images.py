import subprocess

SERVICES = ("core", "ticketing", "notification")
VALIDATION_COMMAND = """
import json
from pathlib import Path

from platform_common.events import CONTRACTS_DIR, EventContractValidator

assert CONTRACTS_DIR == Path("/app/contracts"), CONTRACTS_DIR
schema = CONTRACTS_DIR / "events" / "core.trip.cancelled-v1.schema.json"
event = json.loads(schema.read_text(encoding="utf-8"))["examples"][0]
EventContractValidator().validate(event)
print(f"Validated {schema.name}")
"""


def main() -> None:
    for service in SERVICES:
        subprocess.run(
            [
                "docker",
                "compose",
                "--env-file",
                ".env.example",
                "run",
                "--rm",
                "--no-deps",
                "--entrypoint",
                "python",
                service,
                "-c",
                VALIDATION_COMMAND,
            ],
            check=True,
        )


if __name__ == "__main__":
    main()
