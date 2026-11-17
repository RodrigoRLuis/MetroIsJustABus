import json
import os
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest

from ticketing.tests.acceptance.test_catalogue import compose_command, http, seed
from ticketing.tests.conftest import required_test_environment

pytestmark = pytest.mark.acceptance


def test_nfr_dep_08_previous_image_works_after_upgrade(deployed, definition_payload, request):
    repository, base_url = deployed
    original = seed(repository, definition_payload)
    event_id = uuid4()
    with repository.connection() as connection:
        connection.execute("INSERT INTO processed_events(event_id) VALUES (%s)", (event_id,))
    command = compose_command(request)
    previous = required_test_environment(request.config, "TICKETING_TEST_PREVIOUS_IMAGE")
    reports = Path(required_test_environment(request.config, "TICKETING_TEST_REPORTS"))
    override = reports / "previous-image.override.json"
    override.write_text(json.dumps({"services": {"api": {"image": previous}}}), encoding="utf-8")
    try:
        subprocess.run(
            command
            + [
                "-f",
                str(override),
                "up",
                "--no-build",
                "-d",
                "--wait",
                "--wait-timeout",
                "45",
                "api",
            ],
            check=True,
            timeout=60,
            capture_output=True,
            env=os.environ.copy(),
        )
        assert http(base_url, "/health").json["component"] == "ticketing"
        assert http(base_url, "/version").json["component"] == "ticketing"
        with repository.connection() as connection:
            assert (
                connection.execute(
                    "SELECT event_id FROM processed_events WHERE event_id=%s", (event_id,)
                ).fetchone()["event_id"]
                == event_id
            )
            assert (
                connection.execute("SELECT count(*) AS n FROM schema_migrations").fetchone()["n"]
                == 2
            )
        assert repository.get(original["id"]) == original
    finally:
        subprocess.run(
            command + ["up", "--no-build", "-d", "--wait", "--wait-timeout", "45", "api"],
            check=True,
            timeout=60,
            capture_output=True,
            env=os.environ.copy(),
        )
    assert http(base_url, "/api/v1/ticket-types/" + original["id"]).json == original
