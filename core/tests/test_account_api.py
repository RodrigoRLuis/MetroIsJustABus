"""Accounts without a database: validation, dependency failures, password hashing and the service
rules (FR-ACC-01..05, NFR-SEC-01, NFR-SEC-06, NFR-COM-05; TD-001, TD-004, TD-006)."""

import uuid
from datetime import datetime, timezone

import pytest

from core.accounts import passwords
from core.accounts.model import (
    Account,
    AccountGone,
    InvalidCredentials,
    StaffAccountNotDeletable,
)
from core.accounts.service import AccountService
from core.app import create_app
from testsupport.clock import FixedClock
from testsupport.contracts import validate_response

# Nothing listens on port 1, so every connection attempt is refused at once.
UNREACHABLE = "postgresql://core_app:unused@127.0.0.1:1/core_db"
NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
VALID = {"email": "ana@example.org", "password": "correct-horse-1", "display_name": "Ana"}


def client():
    return create_app(database_url=UNREACHABLE, clock=FixedClock(NOW)).test_client()


@pytest.mark.parametrize(
    "payload",
    [
        dict(VALID, password="x" * 11),
        dict(VALID, password="x" * 201),
        dict(VALID, email="not-an-email"),
        dict(VALID, email="ana@localhost"),
        dict(VALID, email="a@" + "b" * 320 + ".org"),
        dict(VALID, display_name=""),
        dict(VALID, display_name="x" * 101),
        dict(VALID, role="staff"),
        {key: value for key, value in VALID.items() if key != "password"},
        ["not", "an", "object"],
        "plain text",
    ],
    ids=[
        "short-password", "long-password", "invalid-email", "email-without-dot", "long-email",
        "empty-name", "long-name", "role-field", "missing-password", "array-body", "text-body",
    ],
)
def test_fr_acc_01_invalid_input_rejected_before_database(payload):
    # The database is unreachable: a 400 proves the input is checked before any database access.
    response = client().post("/api/v1/accounts", json=payload)

    assert response.status_code == 400
    assert response.json["error"]["code"] == "VALIDATION_ERROR"
    assert validate_response("/api/v1/accounts", "post", 400, response.json) == []
    assert VALID["password"] not in response.get_data(as_text=True)


def test_fr_acc_01_database_down_dependency_unavailable():
    response = client().post("/api/v1/accounts", json=VALID)

    assert response.status_code == 503
    assert response.json["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
    assert validate_response("/api/v1/accounts", "post", 503, response.json) == []


def test_fr_acc_02_database_down_dependency_unavailable():
    response = client().post(
        "/api/v1/sessions", json={"email": VALID["email"], "password": VALID["password"]}
    )

    assert response.status_code == 503
    assert response.json["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
    assert "access_token" not in response.json
    assert validate_response("/api/v1/sessions", "post", 503, response.json) == []


@pytest.mark.parametrize("method", ["get", "patch", "delete"])
@pytest.mark.parametrize("header", [None, "Bearer not-a-jwt"], ids=["no-header", "malformed"])
def test_fr_acc_03_no_token_unauthenticated(method, header):
    headers = {"Authorization": header} if header else {}
    response = getattr(client(), method)(
        "/api/v1/accounts/me", headers=headers, json={"display_name": "Ana Sousa"}
    )

    # 401 and not 503: the token is checked before the unreachable database is touched.
    assert response.status_code == 401
    assert response.json["error"]["code"] == "AUTHENTICATION_REQUIRED"
    assert validate_response("/api/v1/accounts/me", method, 401, response.json) == []


def test_nfr_sec_06_hash_is_salted_argon2id():
    first, second = (passwords.hash_password("same password!") for _ in range(2))

    assert first != second
    assert first.startswith("$argon2id$") and second.startswith("$argon2id$")
    assert passwords.verify_password(first, "same password!")
    assert not passwords.verify_password(first, "other password")


def test_nfr_sec_06_dummy_hash_costs_as_much_as_a_real_one():
    # TD-004: the unknown-email check must use the parameters real hashes get.
    assert passwords.DUMMY_HASH.startswith("$argon2id$")
    assert passwords.uses_current_parameters(passwords.DUMMY_HASH)


class FakeStore:
    def __init__(self):
        self.accounts: dict[uuid.UUID, dict] = {}

    def add(self, role: str = "passenger", password: str = "correct-horse-1") -> uuid.UUID:
        account_id = uuid.uuid4()
        self.accounts[account_id] = {
            "account": Account(account_id, f"{account_id}@example.org", "Ana", role, NOW),
            "hash": passwords.hash_password(password),
            "deleted": False,
        }
        return account_id

    def find_credentials(self, email):
        for row in self.accounts.values():
            if not row["deleted"] and row["account"].email.lower() == email.lower():
                return row["account"], row["hash"]
        return None

    def anonymise_passenger(self, account_id, deleted_at):
        row = self.accounts.get(account_id)
        if row and row["account"].role == "passenger" and not row["deleted"]:
            row["deleted"] = True
            return True
        return False

    def status(self, account_id):
        row = self.accounts.get(account_id)
        return (row["account"].role, row["deleted"]) if row else None


class FakeOutbox:
    def __init__(self):
        self.events = []

    def append(self, event):
        self.events.append(event)


class FakeIssuer:
    def issue(self, account_id, role, now):
        return f"token-for-{account_id}-{role}-{int(now.timestamp())}"


def test_fr_acc_02_unknown_email_still_runs_one_password_check(monkeypatch):
    checked = []
    real_verify = passwords.verify_password

    def recording_verify(password_hash, password):
        checked.append(password_hash)
        return real_verify(password_hash, password)

    monkeypatch.setattr(passwords, "verify_password", recording_verify)
    service = AccountService(FakeStore(), FixedClock(NOW))

    with pytest.raises(InvalidCredentials):
        service.login("nobody@example.org", "correct-horse-1", FakeIssuer())
    assert checked == [None]  # verify_password falls back to DUMMY_HASH for a missing hash


def test_fr_acc_02_login_issues_token_with_injected_clock():
    store = FakeStore()
    account_id = store.add()
    service = AccountService(store, FixedClock(NOW))

    token = service.login(f"{account_id}@EXAMPLE.org", "correct-horse-1", FakeIssuer())

    assert token == f"token-for-{account_id}-passenger-{int(NOW.timestamp())}"
    with pytest.raises(InvalidCredentials):
        service.login(f"{account_id}@example.org", "wrong password!", FakeIssuer())


def test_fr_acc_05_service_appends_one_event_and_is_idempotent():
    store, outbox = FakeStore(), FakeOutbox()
    account_id = store.add()
    service = AccountService(store, FixedClock(NOW), outbox)

    service.delete_own(account_id, "correlation-1")
    service.delete_own(account_id, "correlation-2")

    assert len(outbox.events) == 1
    event = outbox.events[0]
    assert event["event_type"] == "core.account.deleted"
    assert event["data"] == {"account_id": str(account_id)}
    assert event["occurred_at"] == NOW.isoformat()
    assert event["correlation_id"] == "correlation-1"


def test_fr_acc_05_service_refuses_staff_and_unknown_accounts():
    store, outbox = FakeStore(), FakeOutbox()
    staff_id = store.add(role="staff")
    service = AccountService(store, FixedClock(NOW), outbox)

    with pytest.raises(StaffAccountNotDeletable):
        service.delete_own(staff_id, "correlation")
    with pytest.raises(AccountGone):
        service.delete_own(uuid.uuid4(), "correlation")
    assert outbox.events == []
