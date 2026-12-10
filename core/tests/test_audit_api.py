"""The staff audit read's handler without a database: authentication, the role, and filter
validation (FR-HIS-02, NFR-SEC-01; TD-007 of add-history-and-audit). Endpoint behaviour against a
database is in core/tests/integration/test_audit_endpoints.py."""

import uuid
from datetime import datetime, timezone

import pytest

from core.app import create_app
from core.trips.api import encode_keyset
from testsupport.clock import FixedClock
from testsupport.contracts import validate_response

UNREACHABLE = "postgresql://core_app:unused@127.0.0.1:1/core_db"
NOW = datetime(2026, 12, 8, 9, 30, tzinfo=timezone.utc)
AUDIT = "/api/v1/admin/audit-entries"


@pytest.fixture
def client():
    return create_app(database_url=UNREACHABLE, clock=FixedClock(NOW)).test_client()


@pytest.fixture
def token(client):
    def issue(role: str) -> dict:
        value = client.application.extensions["core.token_issuer"].issue(uuid.uuid4(), role, NOW)
        return {"Authorization": f"Bearer {value}"}

    return issue


def assert_error(response, status: int, code: str) -> None:
    assert response.status_code == status, response.get_data(as_text=True)
    assert response.json["error"]["code"] == code
    assert validate_response(AUDIT, "get", status, response.json) == []


def test_nfr_sec_01_audit_read_requires_token(client):
    for headers in ({}, {"Authorization": "Bearer not-a-token"}):
        assert_error(client.get(AUDIT, headers=headers), 401, "AUTHENTICATION_REQUIRED")


def test_nfr_sec_01_audit_read_forbidden_to_passenger(client, token):
    # The role is checked before the filters, so a bad filter does not tell a passenger more.
    for query in ("", "?limit=0", "?entity_type=account"):
        assert_error(client.get(AUDIT + query, headers=token("passenger")), 403, "FORBIDDEN")


FOREIGN_CURSOR = "bm90LWEtY3Vyc29y"  # base64 of "not-a-cursor"


@pytest.mark.parametrize("query", [
    "entity_type=ticket",
    "entity_type=",
    "entity_id=line-3",
    "actor_account_id=1234",
    "from=2026-12-07T00:00:00",
    "until=2026-12-07",
    f"cursor={FOREIGN_CURSOR}",
    "cursor=%21%21%21",
    "limit=0",
    "limit=501",
    "limit=ten",
    "from=2026-12-08T00:00:00Z&until=2026-12-08T00:00:00Z",
    # The same instant spelled with an offset: "+" is encoded, or it would decode to a space.
    "from=2026-12-08T01:00:00%2B01:00&until=2026-12-08T00:00:00Z",
    "from=2026-12-09T00:00:00Z&until=2026-12-08T00:00:00Z",
])
def test_fr_his_02_audit_filters_validated(client, token, query):
    assert_error(client.get(f"{AUDIT}?{query}", headers=token("staff")), 400, "VALIDATION_ERROR")


@pytest.mark.parametrize("entity_type", ["line", "account"])
def test_nfr_com_05_valid_audit_read_without_database_503(client, token, entity_type):
    # A 503, not a 400: account is a valid filter since add-staff-account-creation.
    cursor = encode_keyset(NOW, uuid.uuid4())
    query = (
        f"?from=2026-12-01T00:00:00Z&until=2026-12-08T00:00:00%2B01:00&entity_type={entity_type}"
        f"&entity_id={uuid.uuid4()}&actor_account_id={uuid.uuid4()}&cursor={cursor}&limit=500"
    )
    response = client.get(AUDIT + query, headers=token("staff"))

    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE")
