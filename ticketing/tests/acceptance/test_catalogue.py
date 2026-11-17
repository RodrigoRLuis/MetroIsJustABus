import json
import subprocess
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from ticketing.domain.ticket_types import Definition
from ticketing.tests.conftest import required_test_environment
from ticketing.tests.contract.test_ticket_types import assert_response

pytestmark = pytest.mark.acceptance


def http(base_url, path):
    try:
        response = urllib.request.urlopen(base_url + path, timeout=3)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        return SimpleNamespace(
            status_code=response.status, json=json.load(response), headers=response.headers
        )


def seed(repository, payload):
    unique = uuid4().hex
    return repository.create(
        Definition.from_payload({**payload, "name": "Acceptance " + unique}),
        "test-harness-not-an-auth-principal",
        unique,
        datetime(2026, 11, 17, 12, tzinfo=timezone.utc),
    )[0]


def test_fr_tkt_02_passenger_consults_available_terms_acceptance(deployed, definition_payload):
    repository, base_url = deployed
    # Direct Ticketing-owned fixture setup does not claim to exercise staff HTTP auth.
    body = seed(repository, definition_payload)
    response = http(base_url, "/api/v1/ticket-types/" + body["id"])
    assert response.status_code == 200 and response.json == body
    assert_response("/api/v1/ticket-types/{ticket_type_id}", "get", response)
    page = http(base_url, "/api/v1/ticket-types?limit=100")
    assert_response("/api/v1/ticket-types", "get", page)
    assert body in page.json["items"]


def test_fr_tkt_02_inactive_and_unknown_not_disclosed_acceptance(deployed, definition_payload):
    repository, base_url = deployed
    body = seed(repository, {**definition_payload, "is_active": False})
    for type_id in (body["id"], str(uuid4())):
        response = http(base_url, "/api/v1/ticket-types/" + type_id)
        assert response.status_code == 404
        assert response.json["error"]["code"] == "TICKET_TYPE_NOT_FOUND"
    response = http(base_url, "/api/v1/ticket-types?is_active=false")
    assert response.status_code == 400


def test_fr_tkt_09_pinned_terms_survive_maintenance_acceptance(
    deployed, definition_payload, request
):
    repository, base_url = deployed
    original = seed(repository, definition_payload)
    with repository.connection() as connection:
        pinned = connection.execute(
            "SELECT * FROM ticket_type_revisions WHERE id=%s", (original["revision_id"],)
        ).fetchone()
    updated = repository.replace(
        original["id"],
        1,
        Definition.from_payload(
            {
                **definition_payload,
                "name": "Updated " + uuid4().hex,
                "is_active": False,
                "price": {"amount": 300, "currency": "USD"},
                "validity_duration_seconds": 60,
                "conditions_of_use": "New conditions",
                "permitted_journeys": 1,
            }
        ),
        datetime(2026, 11, 18, tzinfo=timezone.utc),
    )
    assert updated["version"] == 2
    command = compose_command(request)
    subprocess.run(command + ["restart", "db"], check=True, timeout=45, capture_output=True)
    subprocess.run(
        command + ["up", "-d", "--wait", "--wait-timeout", "45", "db"],
        check=True,
        timeout=60,
        capture_output=True,
    )
    subprocess.run(command + ["restart", "api"], check=True, timeout=45, capture_output=True)
    subprocess.run(
        command + ["up", "-d", "--wait", "--wait-timeout", "45"],
        check=True,
        timeout=60,
        capture_output=True,
    )
    assert http(base_url, "/api/v1/ticket-types/" + original["id"]).status_code == 404
    with repository.connection() as connection:
        assert (
            connection.execute(
                "SELECT * FROM ticket_type_revisions WHERE id=%s", (original["revision_id"],)
            ).fetchone()
            == pinned
        )


def compose_command(request):
    project = required_test_environment(request.config, "TICKETING_TEST_COMPOSE_PROJECT")
    if not project.startswith("ticket-types-test-"):
        pytest.fail("Recovery tests require the isolated runner project")
    return [
        "docker",
        "compose",
        "-p",
        project,
        "-f",
        str(Path(__file__).resolve().parents[1] / "docker-compose.yml"),
    ]


def test_nfr_rel_04_catalogue_and_retry_state_survive_restart(
    deployed, definition_payload, request
):
    repository, base_url = deployed
    original = seed(repository, definition_payload)
    command = compose_command(request)
    subprocess.run(command + ["restart", "db"], check=True, timeout=45, capture_output=True)
    subprocess.run(
        command + ["up", "-d", "--wait", "--wait-timeout", "45", "db"],
        check=True,
        timeout=60,
        capture_output=True,
    )
    subprocess.run(command + ["restart", "api"], check=True, timeout=45, capture_output=True)
    subprocess.run(
        command + ["up", "-d", "--wait", "--wait-timeout", "45"],
        check=True,
        timeout=60,
        capture_output=True,
    )
    assert http(base_url, "/api/v1/ticket-types/" + original["id"]).json == original
    with repository.connection() as connection:
        saved = connection.execute(
            "SELECT response FROM ticket_type_creation_requests " "WHERE ticket_type_id=%s",
            (original["id"],),
        ).fetchone()
    assert saved["response"] == original


def test_fr_tkt_02_database_outage_and_recovery_acceptance(deployed, request):
    _, base_url = deployed
    command = compose_command(request)
    subprocess.run(command + ["stop", "db"], check=True, timeout=30, capture_output=True)
    try:
        response = http(base_url, "/api/v1/ticket-types")
        assert response.status_code == 503
        assert_response("/api/v1/ticket-types", "get", response)
    finally:
        subprocess.run(
            command + ["up", "-d", "--wait", "--wait-timeout", "45", "db"],
            check=True,
            timeout=60,
            capture_output=True,
        )
    assert http(base_url, "/api/v1/ticket-types").status_code == 200


def test_fr_tkt_02_catalogue_has_no_supporting_service_dependency(deployed, request):
    _, base_url = deployed
    command = compose_command(request)
    result = subprocess.run(
        command + ["ps", "--services"], check=True, timeout=10, capture_output=True, text=True
    )
    assert set(result.stdout.split()) == {"db", "api"}
    assert http(base_url, "/api/v1/ticket-types").status_code == 200
    assert http(base_url, "/version").json["component"] == "ticketing"
