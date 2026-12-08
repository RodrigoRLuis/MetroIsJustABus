"""The first staff account command against a real core database (FR-ACC-04, NFR-SEC-02; TD-007)."""

from datetime import datetime, timezone
from pathlib import Path

import jwt
import pytest

from core.accounts.bootstrap_staff import main
from core.app import create_app
from testsupport.clock import FixedClock

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
EMAIL = "staff@example.org"
PASSWORD = "staff-password-1"


@pytest.fixture
def core_db(database_factory):
    return database_factory("core")


@pytest.fixture
def environ(core_db) -> dict[str, str]:
    return {
        "STAFF_BOOTSTRAP_EMAIL": EMAIL,
        "STAFF_BOOTSTRAP_PASSWORD": PASSWORD,
        "CORE_DATABASE_URL": core_db.app_url,
    }


@pytest.fixture
def client(core_db):
    return create_app(database_url=core_db.app_url, clock=FixedClock(NOW)).test_client()


def accounts(core_db) -> list[tuple]:
    with core_db.connect_owner() as connection:
        return connection.execute(
            "SELECT id, email, password_hash, display_name, role, created_at, deleted_at"
            " FROM accounts ORDER BY id"
        ).fetchall()


def run(environ, capsys) -> tuple[int, str]:
    code = main(environ, clock=FixedClock(NOW))
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert PASSWORD not in output
    return code, output


def test_fr_acc_04_bootstrap_creates_staff_that_can_log_in(environ, client, signing_keys, capsys):
    code, _ = run(environ, capsys)

    assert code == 0
    response = client.post("/api/v1/sessions", json={"email": EMAIL, "password": PASSWORD})
    assert response.status_code == 200
    claims = jwt.decode(
        response.json["access_token"],
        signing_keys.public_pem,
        algorithms=["RS256"],
        audience="metroisjustabus",
        options={"verify_exp": False},
    )
    assert claims["role"] == "staff"


def test_fr_acc_04_bootstrap_rerun_changes_nothing(environ, core_db, capsys):
    assert run(environ, capsys)[0] == 0
    before = accounts(core_db)

    code, output = run(environ, capsys)

    assert code == 0
    assert "nothing changed" in output
    assert accounts(core_db) == before and len(before) == 1


def test_fr_acc_04_bootstrap_refuses_passenger_email(environ, client, core_db, capsys):
    registered = client.post(
        "/api/v1/accounts",
        json={"email": EMAIL, "password": "passenger-password", "display_name": "Ana"},
    )
    assert registered.status_code == 201
    before = accounts(core_db)

    code, output = run(environ, capsys)

    assert code != 0
    assert "non-staff account" in output
    assert accounts(core_db) == before
    assert before[0][4] == "passenger"


@pytest.mark.parametrize(
    "missing", ["STAFF_BOOTSTRAP_EMAIL", "STAFF_BOOTSTRAP_PASSWORD", "CORE_DATABASE_URL"]
)
def test_fr_acc_04_bootstrap_missing_variable_fails(environ, core_db, capsys, missing):
    environ[missing] = ""

    code, output = run(environ, capsys)

    assert code != 0
    assert missing in output
    assert accounts(core_db) == []


def env_example_value(name: str) -> str:
    env_example = Path(__file__).resolve().parents[3] / ".env.example"
    for line in env_example.read_text(encoding="utf-8").splitlines():
        if line.startswith(f"{name}="):
            return line.split("=", 1)[1]
    raise AssertionError(f"{name} is not in .env.example")


@pytest.mark.parametrize(
    "placeholder",
    [env_example_value("STAFF_BOOTSTRAP_PASSWORD"), "replace-with-another-long-value"],
    ids=["env-example", "any-replace-with"],
)
def test_fr_acc_04_bootstrap_placeholder_password_fails(environ, core_db, capsys, placeholder):
    # A .env copied from .env.example must not create a staff account whose password is in git.
    environ["STAFF_BOOTSTRAP_PASSWORD"] = placeholder

    code, output = run(environ, capsys)

    assert code == 2
    assert "STAFF_BOOTSTRAP_PASSWORD" in output
    assert placeholder not in output
    assert accounts(core_db) == []
