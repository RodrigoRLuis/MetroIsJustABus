"""Accounts, login and the token check against a real, migrated core database (FR-ACC-01..05,
NFR-SEC-01, NFR-SEC-06, NFR-REL-02; TD-001, TD-004, TD-005, TD-006)."""

import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone

import jwt
import pytest

from core.accounts.repository import AccountRepository
from core.accounts.service import AccountService
from core.app import create_app
from core.database import connect
from testsupport import contracts
from testsupport.clock import FixedClock

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
PASSWORD = "correct-horse-1"
ACCOUNTS = "/api/v1/accounts"
SESSIONS = "/api/v1/sessions"
ME = "/api/v1/accounts/me"
PASSWORD_PATH = "/api/v1/accounts/me/password"
NEW_PASSWORD = "new-password-22"
TOKEN_SCHEMA = contracts.uri(contracts.CONTRACTS / "tokens" / "access-token-v1.schema.json")
DELETED_EVENT_SCHEMA = contracts.uri(
    contracts.CONTRACTS / "events" / "core.account.deleted-v1.schema.json"
)


@pytest.fixture
def core_db(database_factory):
    return database_factory("core")


@pytest.fixture
def clock():
    return FixedClock(NOW)


@pytest.fixture
def app(core_db, clock):
    # The app connects with the application role, as in the deployed topology.
    return create_app(database_url=core_db.app_url, clock=clock)


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def owner(core_db):
    with core_db.connect_owner(autocommit=True) as connection:
        yield connection


def register(client, email="ana@example.org", password=PASSWORD, display_name="Ana"):
    return client.post(
        ACCOUNTS, json={"email": email, "password": password, "display_name": display_name}
    )


def login(client, email="ana@example.org", password=PASSWORD):
    return client.post(SESSIONS, json={"email": email, "password": password})


def bearer(client, email="ana@example.org", password=PASSWORD) -> dict:
    response = login(client, email, password)
    assert response.status_code == 200, response.json
    return {"Authorization": f"Bearer {response.json['access_token']}"}


def create_staff(core_db, clock, email="staff@example.org"):
    with connect(core_db.app_url) as connection:
        return AccountService(AccountRepository(connection), clock).create(
            email, PASSWORD, "Staff", "staff"
        )


def account_row(owner, account_id) -> dict:
    row = owner.execute(
        "SELECT email, password_hash, display_name, role, deleted_at FROM accounts WHERE id = %s",
        (account_id,),
    ).fetchone()
    return dict(zip(("email", "password_hash", "display_name", "role", "deleted_at"), row))


def deleted_events(owner, account_id=None) -> list[dict]:
    rows = owner.execute(
        "SELECT event_id, event_type, event_version, occurred_at, producer, correlation_id, data"
        " FROM outbox_events WHERE event_type = 'core.account.deleted'"
        + (" AND data->>'account_id' = %s" if account_id else ""),
        (str(account_id),) if account_id else (),
    ).fetchall()
    keys = ("event_id", "event_type", "event_version", "occurred_at", "producer",
            "correlation_id", "data")
    return [dict(zip(keys, row)) for row in rows]


def account_count(owner) -> int:
    return owner.execute("SELECT count(*) FROM accounts").fetchone()[0]


def assert_error(response, status, code):
    assert response.status_code == status, response.get_data(as_text=True)
    assert response.json["error"]["code"] == code


def in_parallel(*calls):
    """Run the calls on threads released together; return their results in order."""
    barrier = threading.Barrier(len(calls))
    results = [None] * len(calls)

    def run(index, call):
        barrier.wait()
        results[index] = call()

    threads = [threading.Thread(target=run, args=item) for item in enumerate(calls)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results


# FR-ACC-01 ------------------------------------------------------------------------------------


def test_fr_acc_01_passenger_registers(client):
    response = register(client)

    assert response.status_code == 201
    body = response.json
    assert contracts.validate_response(ACCOUNTS, "post", 201, body) == []
    assert set(body) == {"account_id", "email", "display_name", "role", "created_at"}
    assert (body["email"], body["display_name"], body["role"]) == (
        "ana@example.org", "Ana", "passenger"
    )
    assert body["created_at"] == "2026-12-06T12:00:00Z"
    text = response.get_data(as_text=True)
    assert PASSWORD not in text and "argon2" not in text


def test_fr_acc_01_duplicate_email_any_case_conflict(client, owner):
    assert register(client).status_code == 201

    response = register(client, email="Ana@Example.org")

    assert_error(response, 409, "EMAIL_ALREADY_REGISTERED")
    assert contracts.validate_response(ACCOUNTS, "post", 409, response.json) == []
    assert account_count(owner) == 1


@pytest.mark.parametrize(
    "changes",
    [{"password": "x" * 11}, {"email": "not-an-email"}, {"role": "staff"}],
    ids=["11-char-password", "invalid-email", "role-field"],
)
def test_fr_acc_01_invalid_input_or_role_field_rejected(client, owner, changes):
    payload = {"email": "ana@example.org", "password": PASSWORD, "display_name": "Ana", **changes}

    response = client.post(ACCOUNTS, json=payload)

    assert_error(response, 400, "VALIDATION_ERROR")
    assert account_count(owner) == 0


def test_fr_acc_01_concurrent_registrations_one_account(app, owner):
    first, second = app.test_client(), app.test_client()

    responses = in_parallel(
        lambda: register(first, email="race@example.org"),
        lambda: register(second, email="RACE@example.org"),
    )

    assert sorted(response.status_code for response in responses) == [201, 409]
    loser = next(response for response in responses if response.status_code == 409)
    assert loser.json["error"]["code"] == "EMAIL_ALREADY_REGISTERED"
    assert owner.execute(
        "SELECT count(*) FROM accounts WHERE lower(email) = 'race@example.org'"
    ).fetchone()[0] == 1


# FR-ACC-02 ------------------------------------------------------------------------------------


def test_fr_acc_02_valid_credentials_issue_token(client, signing_keys):
    account_id = register(client).json["account_id"]

    response = login(client, email="ANA@example.ORG")

    assert response.status_code == 200
    assert contracts.validate_response(SESSIONS, "post", 200, response.json) == []
    assert (response.json["token_type"], response.json["expires_in"]) == ("Bearer", 1800)
    # Verified with the public key the other backends are configured with (JWT_PUBLIC_KEY).
    claims = jwt.decode(
        response.json["access_token"],
        signing_keys.public_pem,
        algorithms=["RS256"],
        audience="metroisjustabus",
        issuer="core",
        options={"verify_exp": False},  # the fixed clock, not the real one, decides expiry
    )
    assert contracts.errors(TOKEN_SCHEMA, claims) == []
    assert (claims["sub"], claims["role"]) == (account_id, "passenger")
    assert claims["iat"] == int(NOW.timestamp()) and claims["exp"] == claims["iat"] + 1800


def test_fr_acc_02_wrong_password_and_unknown_email_same_invalid_credentials(client):
    register(client)

    wrong_password = login(client, password="wrong-password-1")
    unknown_email = login(client, email="nobody@example.org")

    for response in (wrong_password, unknown_email):
        assert_error(response, 401, "INVALID_CREDENTIALS")
        assert contracts.validate_response(SESSIONS, "post", 401, response.json) == []
    assert wrong_password.json["error"]["message"] == unknown_email.json["error"]["message"]


# FR-ACC-03 ------------------------------------------------------------------------------------


def test_fr_acc_03_read_own_account(client):
    account_id = register(client).json["account_id"]

    response = client.get(ME, headers=bearer(client))

    assert response.status_code == 200
    assert contracts.validate_response(ME, "get", 200, response.json) == []
    assert response.json == {
        "account_id": account_id,
        "email": "ana@example.org",
        "display_name": "Ana",
        "role": "passenger",
        "created_at": "2026-12-06T12:00:00Z",
    }


def test_fr_acc_03_change_display_name_other_accounts_unchanged(client):
    register(client)
    register(client, email="rui@example.org", display_name="Rui")

    response = client.patch(ME, headers=bearer(client), json={"display_name": "Ana Sousa"})

    assert response.status_code == 200
    assert contracts.validate_response(ME, "patch", 200, response.json) == []
    assert response.json["display_name"] == "Ana Sousa"
    assert client.get(ME, headers=bearer(client)).json["display_name"] == "Ana Sousa"
    other = client.get(ME, headers=bearer(client, email="rui@example.org")).json
    assert other["display_name"] == "Rui"


@pytest.mark.parametrize(
    "payload",
    [{}, {"email": "new@example.org"}, {"role": "staff"}, {"password": "new-password-1"},
     {"display_name": ""}, {"display_name": "Ana", "role": "staff"}],
    ids=["empty", "email", "role", "password", "empty-name", "name-and-role"],
)
def test_fr_acc_03_empty_or_immutable_fields_rejected(client, owner, payload):
    account_id = register(client).json["account_id"]
    headers = bearer(client)
    before = account_row(owner, account_id)

    response = client.patch(ME, headers=headers, json=payload)

    assert_error(response, 400, "VALIDATION_ERROR")
    assert contracts.validate_response(ME, "patch", 400, response.json) == []
    assert account_row(owner, account_id) == before


def test_fr_acc_03_deleted_account_token_unauthenticated(client):
    register(client)
    headers = bearer(client)
    assert client.delete(ME, headers=headers).status_code == 204

    for response in (
        client.get(ME, headers=headers),
        client.patch(ME, headers=headers, json={"display_name": "Ghost"}),
    ):
        assert_error(response, 401, "AUTHENTICATION_REQUIRED")


# FR-ACC-03 password change (add-password-change) -------------------------------------------------


def change_password(client, headers, current=PASSWORD, new=NEW_PASSWORD):
    return client.post(
        PASSWORD_PATH, headers=headers, json={"current_password": current, "new_password": new}
    )


def password_hashes(owner) -> dict:
    return dict(owner.execute("SELECT id, password_hash FROM accounts").fetchall())


def test_fr_acc_03_passenger_changes_password_new_signs_in_old_refused(client, owner):
    account_id = register(client).json["account_id"]
    register(client, email="rui@example.org")
    before = password_hashes(owner)

    response = change_password(client, bearer(client))

    assert response.status_code == 204
    assert response.get_data() == b""
    assert login(client, password=NEW_PASSWORD).status_code == 200
    assert_error(login(client), 401, "INVALID_CREDENTIALS")
    after = password_hashes(owner)
    changed = {key for key in before if before[key] != after[key]}
    assert {str(key) for key in changed} == {account_id}
    assert after[changed.pop()].startswith("$argon2id$")


def test_fr_acc_04_staff_changes_password(client, core_db, clock):
    create_staff(core_db, clock)

    response = change_password(client, bearer(client, email="staff@example.org"))

    assert response.status_code == 204
    headers = bearer(client, email="staff@example.org", password=NEW_PASSWORD)
    assert client.get(ME, headers=headers).json["role"] == "staff"


def test_fr_acc_03_wrong_current_password_same_error_unchanged(client, owner):
    account_id = register(client).json["account_id"]
    register(client, email="rui@example.org", password="rui-password-77")
    headers = bearer(client)
    before = account_row(owner, account_id)

    responses = [
        change_password(client, headers, current=current)
        for current in (" ", "correct-horse-2", "rui-password-77")  # blank, near miss, another's
    ]

    for response in responses:
        assert_error(response, 422, "CURRENT_PASSWORD_INCORRECT")
        assert contracts.validate_response(PASSWORD_PATH, "post", 422, response.json) == []
    assert len({response.json["error"]["message"] for response in responses}) == 1
    assert account_row(owner, account_id) == before
    assert login(client).status_code == 200
    # A 422 does not end the session: the same token still works.
    assert client.get(ME, headers=headers).status_code == 200


def test_fr_acc_03_deleted_account_token_cannot_change_password(client, owner):
    account_id = register(client).json["account_id"]
    headers = bearer(client)
    assert client.delete(ME, headers=headers).status_code == 204

    response = change_password(client, headers)

    assert_error(response, 401, "AUTHENTICATION_REQUIRED")
    assert contracts.validate_response(PASSWORD_PATH, "post", 401, response.json) == []
    assert account_row(owner, account_id)["password_hash"] is None


def test_fr_acc_02_earlier_token_valid_until_expiry_after_password_change(client, owner, clock):
    account_id = register(client).json["account_id"]
    earlier = bearer(client)  # iat is NOW
    assert change_password(client, earlier).status_code == 204

    clock.advance(60)
    assert client.get(ME, headers=earlier).status_code == 200

    clock.advance(1801 - 60)  # 1801 s after iat: expired (ADR-005)
    assert_error(client.get(ME, headers=earlier), 401, "AUTHENTICATION_REQUIRED")
    # An expired token cannot change the password either; nothing is written.
    before = account_row(owner, account_id)
    response = change_password(client, earlier, current=NEW_PASSWORD, new="third-password-3")
    assert_error(response, 401, "AUTHENTICATION_REQUIRED")
    assert account_row(owner, account_id) == before


def test_fr_acc_03_concurrent_password_changes_one_wins(app, owner):
    client = app.test_client()
    register(client)
    headers = bearer(client)
    first, second = app.test_client(), app.test_client()

    responses = in_parallel(
        lambda: change_password(first, headers, new="first-password-1"),
        lambda: change_password(second, headers, new="second-password-2"),
    )

    assert sorted(response.status_code for response in responses) == [204, 422]
    loser = next(response for response in responses if response.status_code == 422)
    assert loser.json["error"]["code"] == "CURRENT_PASSWORD_INCORRECT"
    winner = "first-password-1" if responses[0].status_code == 204 else "second-password-2"
    loser_password = ({"first-password-1", "second-password-2"} - {winner}).pop()
    assert login(client, password=winner).status_code == 200
    assert_error(login(client, password=loser_password), 401, "INVALID_CREDENTIALS")
    assert_error(login(client), 401, "INVALID_CREDENTIALS")


def test_fr_acc_03_repeated_password_change_incorrect(client):
    register(client)
    headers = bearer(client)

    assert change_password(client, headers).status_code == 204
    repeated = change_password(client, headers)

    assert_error(repeated, 422, "CURRENT_PASSWORD_INCORRECT")
    assert login(client, password=NEW_PASSWORD).status_code == 200


def test_fr_acc_03_new_password_equal_to_current_unchanged(client, owner):
    account_id = register(client).json["account_id"]
    headers = bearer(client)
    before = account_row(owner, account_id)

    unchanged = change_password(client, headers, new=PASSWORD)
    # A wrong current password is reported first, even when the new password equals it (TD-001).
    wrong = change_password(client, headers, current="wrong-password-1", new="wrong-password-1")

    assert_error(unchanged, 422, "PASSWORD_UNCHANGED")
    assert_error(wrong, 422, "CURRENT_PASSWORD_INCORRECT")
    for response in (unchanged, wrong):
        assert contracts.validate_response(PASSWORD_PATH, "post", 422, response.json) == []
    assert account_row(owner, account_id) == before
    assert login(client).status_code == 200


@pytest.mark.parametrize("moment", ["before_update", "after_update"])
def test_fr_acc_03_connection_drop_mid_change_old_password_signs_in(
    client, owner, monkeypatch, moment
):
    account_id = register(client).json["account_id"]
    headers = bearer(client)
    before = account_row(owner, account_id)
    replace = AccountRepository.replace_password_hash

    def end_connection(repository):
        # The timeout makes the call wait until the backend is gone, so the request's next
        # statement or its commit cannot reach it.
        pid = repository.connection.info.backend_pid
        assert owner.execute("SELECT pg_terminate_backend(%s, 5000)", (pid,)).fetchone()[0]

    def dropping_replace(self, account_id, expected_hash, new_hash):
        if moment == "before_update":
            end_connection(self)
        replaced = replace(self, account_id, expected_hash, new_hash)
        if moment == "after_update":
            assert replaced  # the update ran, inside the uncommitted transaction
            end_connection(self)
        return replaced

    monkeypatch.setattr(AccountRepository, "replace_password_hash", dropping_replace)

    response = change_password(client, headers)

    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE")
    assert contracts.validate_response(PASSWORD_PATH, "post", 503, response.json) == []
    assert account_row(owner, account_id) == before
    assert login(client).status_code == 200
    assert_error(login(client, password=NEW_PASSWORD), 401, "INVALID_CREDENTIALS")


# FR-ACC-05 ------------------------------------------------------------------------------------


def test_fr_acc_05_passenger_deletes_account_one_event(client, owner):
    account_id = register(client).json["account_id"]
    headers = dict(bearer(client), **{"X-Correlation-Id": "delete-correlation"})

    response = client.delete(ME, headers=headers)

    assert response.status_code == 204
    row = account_row(owner, account_id)
    assert (row["email"], row["password_hash"], row["display_name"]) == (None, None, None)
    assert row["deleted_at"] == NOW and row["role"] == "passenger"

    events = deleted_events(owner)
    assert len(events) == 1
    event = events[0]
    envelope = dict(
        event,
        event_id=str(event["event_id"]),
        occurred_at=event["occurred_at"].isoformat(),
    )
    assert contracts.errors(DELETED_EVENT_SCHEMA, envelope) == []
    assert event["data"] == {"account_id": account_id}
    assert event["occurred_at"] == NOW
    assert (event["producer"], event["correlation_id"]) == ("core", "delete-correlation")


def test_fr_acc_05_deleted_account_cannot_log_in_email_reusable(client):
    old_id = register(client).json["account_id"]
    assert client.delete(ME, headers=bearer(client)).status_code == 204

    assert_error(login(client), 401, "INVALID_CREDENTIALS")
    again = register(client)
    assert again.status_code == 201
    assert again.json["account_id"] != old_id


def test_fr_acc_05_repeated_deletion_no_second_event(client, owner):
    account_id = register(client).json["account_id"]
    headers = bearer(client)

    assert client.delete(ME, headers=headers).status_code == 204
    assert client.delete(ME, headers=headers).status_code == 204

    assert len(deleted_events(owner, account_id)) == 1


def test_fr_acc_05_concurrent_deletions_one_event(app, owner):
    client = app.test_client()
    account_id = register(client).json["account_id"]
    headers = bearer(client)
    first, second = app.test_client(), app.test_client()

    responses = in_parallel(
        lambda: first.delete(ME, headers=headers), lambda: second.delete(ME, headers=headers)
    )

    assert [response.status_code for response in responses] == [204, 204]
    assert len(deleted_events(owner, account_id)) == 1


def test_fr_acc_05_outbox_failure_rolls_back_deletion(client, owner):
    account_id = register(client).json["account_id"]
    headers = bearer(client)
    before = account_row(owner, account_id)
    # The outbox insert now fails inside the deletion's transaction.
    owner.execute("REVOKE INSERT ON outbox_events FROM core_app")

    response = client.delete(ME, headers=headers)

    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE")
    assert contracts.validate_response(ME, "delete", 503, response.json) == []
    assert account_row(owner, account_id) == before
    assert before["email"] and before["password_hash"] and before["display_name"]
    assert deleted_events(owner) == []


def test_fr_acc_05_staff_cannot_delete_forbidden(client, owner, core_db, clock):
    staff = create_staff(core_db, clock)
    before = account_row(owner, staff.account_id)

    response = client.delete(ME, headers=bearer(client, email="staff@example.org"))

    assert_error(response, 403, "FORBIDDEN")
    assert contracts.validate_response(ME, "delete", 403, response.json) == []
    assert account_row(owner, staff.account_id) == before
    assert deleted_events(owner) == []


@pytest.mark.parametrize("header", [None, "Bearer not-a-jwt"], ids=["no-header", "malformed"])
def test_fr_acc_05_no_token_unauthenticated(client, owner, header):
    account_id = register(client).json["account_id"]
    before = account_row(owner, account_id)

    response = client.delete(ME, headers={"Authorization": header} if header else {})

    assert_error(response, 401, "AUTHENTICATION_REQUIRED")
    assert account_row(owner, account_id) == before
    assert deleted_events(owner) == []


# NFR-SEC-06 -----------------------------------------------------------------------------------


def test_nfr_sec_06_password_stored_as_salted_adaptive_hash(client, owner):
    first = register(client).json["account_id"]
    second = register(client, email="rui@example.org").json["account_id"]

    first_hash = account_row(owner, first)["password_hash"]
    second_hash = account_row(owner, second)["password_hash"]

    assert first_hash.startswith("$argon2id$") and second_hash.startswith("$argon2id$")
    assert PASSWORD not in first_hash
    assert first_hash != second_hash  # same password, different salt
    assert login(client).status_code == 200  # the stored hash verifies against the password


class ListHandler(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.DEBUG)
        self.lines: list[str] = []

    def emit(self, record):
        self.lines.append(self.format(record))


@contextmanager
def captured_logs() -> Iterator[ListHandler]:
    # Attached after create_app, which replaces the root handlers with the JSON one.
    root = logging.getLogger()
    handler = ListHandler()
    handler.setFormatter(root.handlers[0].formatter)
    previous_level = root.level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    try:
        yield handler
    finally:
        root.removeHandler(handler)
        root.setLevel(previous_level)


def test_nfr_sec_06_no_password_hash_or_token_in_logs(client, owner):
    with captured_logs() as handler:
        account_id = register(client).json["account_id"]
        assert login(client, password="wrong-password-1").status_code == 401
        token = login(client).json["access_token"]
        assert client.get(ME, headers={"Authorization": f"Bearer {token}"}).status_code == 200

    password_hash = account_row(owner, account_id)["password_hash"]
    log = "\n".join(handler.lines)
    assert any("Account registered" in line for line in handler.lines)
    assert any("Login failed" in line for line in handler.lines)
    for secret in (PASSWORD, "wrong-password-1", password_hash, token, "ana@example.org"):
        assert secret not in log


def test_nfr_sec_06_password_change_secrets_not_in_logs_or_responses(client, owner):
    account_id = register(client).json["account_id"]
    headers = bearer(client)
    old_hash = account_row(owner, account_id)["password_hash"]

    with captured_logs() as handler:
        changed = change_password(client, headers)
        refused = change_password(client, headers, current="wrong-password-1", new="other-pass-33")

    assert (changed.status_code, refused.status_code) == (204, 422)
    new_hash = account_row(owner, account_id)["password_hash"]
    assert any(f"Password changed account_id={account_id}" in line for line in handler.lines)
    assert any(f"Password change refused account_id={account_id}" in line for line in handler.lines)
    bodies = [response.get_data(as_text=True) for response in (changed, refused)]
    exposed = "\n".join(handler.lines + bodies)
    for secret in (PASSWORD, NEW_PASSWORD, "wrong-password-1", "other-pass-33", old_hash, new_hash):
        assert secret not in exposed


# add-staff-account-creation (FR-ACC-04; TD-002, TD-003, TD-004) -------------------------------

ADMIN_ACCOUNTS = "/api/v1/admin/accounts"
STAFF_LIST = f"{ADMIN_ACCOUNTS}?role=staff"
NEW_STAFF_PASSWORD = "correct-horse-2"


def create_staff_account(client, headers, email="rui@example.org", display_name="Rui"):
    return client.post(
        ADMIN_ACCOUNTS,
        headers=headers,
        json={"email": email, "password": NEW_STAFF_PASSWORD, "display_name": display_name},
    )


@pytest.fixture
def staff_headers(client, core_db, clock):
    """Signed in as the bootstrap staff account, staff@example.org."""
    create_staff(core_db, clock)
    return bearer(client, email="staff@example.org")


def test_fr_acc_04_staff_creates_staff_account_that_can_sign_in(client, staff_headers):
    response = create_staff_account(client, staff_headers)

    assert response.status_code == 201
    assert contracts.validate_response(ADMIN_ACCOUNTS, "post", 201, response.json) == []
    body = response.json
    assert set(body) == {"account_id", "email", "display_name", "role", "created_at"}
    assert (body["email"], body["display_name"]) == ("rui@example.org", "Rui")
    assert (body["role"], body["created_at"]) == ("staff", "2026-12-06T12:00:00Z")
    text = response.get_data(as_text=True)
    assert NEW_STAFF_PASSWORD not in text and "argon2" not in text

    session = login(client, email="RUI@example.org", password=NEW_STAFF_PASSWORD)
    assert session.status_code == 200
    claims = jwt.decode(session.json["access_token"], options={"verify_signature": False})
    assert (claims["sub"], claims["role"]) == (body["account_id"], "staff")
    listed = client.get(
        STAFF_LIST, headers={"Authorization": f"Bearer {session.json['access_token']}"}
    )
    assert listed.status_code == 200
    assert body in listed.json["items"]


def test_fr_acc_04_taken_email_conflict_never_promotes_passenger(client, owner, staff_headers):
    passenger_id = register(client).json["account_id"]
    staff_id = create_staff_account(client, staff_headers).json["account_id"]
    before = {
        account_id: account_row(owner, account_id) for account_id in (passenger_id, staff_id)
    }
    count = account_count(owner)

    for email in ("Ana@Example.org", "RUI@example.org"):
        response = create_staff_account(client, staff_headers, email=email, display_name="Other")

        assert_error(response, 409, "EMAIL_ALREADY_REGISTERED")
        assert contracts.validate_response(ADMIN_ACCOUNTS, "post", 409, response.json) == []

    assert {account_id: account_row(owner, account_id) for account_id in before} == before
    assert before[passenger_id]["role"] == "passenger"
    assert account_count(owner) == count
    # The passenger still signs in with their own password.
    assert login(client).status_code == 200


def test_nfr_com_06_retried_staff_creation_answers_conflict(client, owner, staff_headers):
    assert create_staff_account(client, staff_headers).status_code == 201

    # The same request again, as after a response lost on the way to the client (TD-003).
    retry = create_staff_account(client, staff_headers)

    assert_error(retry, 409, "EMAIL_ALREADY_REGISTERED")
    assert owner.execute(
        "SELECT count(*) FROM accounts WHERE lower(email) = 'rui@example.org'"
    ).fetchone()[0] == 1


@pytest.mark.parametrize("other", ["staff-creation", "registration"])
def test_fr_acc_04_concurrent_staff_creation_and_registration_one_wins(
    app, owner, staff_headers, other
):
    first, second = app.test_client(), app.test_client()
    if other == "registration":
        competing = lambda: register(second, email="RACE@example.org")  # noqa: E731
    else:
        competing = lambda: create_staff_account(  # noqa: E731
            second, staff_headers, email="RACE@example.org"
        )

    responses = in_parallel(
        lambda: create_staff_account(first, staff_headers, email="race@example.org"), competing
    )

    assert sorted(response.status_code for response in responses) == [201, 409]
    loser = next(response for response in responses if response.status_code == 409)
    assert loser.json["error"]["code"] == "EMAIL_ALREADY_REGISTERED"
    assert owner.execute(
        "SELECT count(*) FROM accounts WHERE lower(email) = 'race@example.org'"
    ).fetchone()[0] == 1


def test_fr_acc_04_list_staff_accounts_oldest_first_without_passengers(
    client, owner, clock, staff_headers
):
    register(client)
    clock.advance(60)
    created = create_staff_account(client, staff_headers).json
    clock.advance(60)
    gone = register(client, email="gone@example.org").json["account_id"]
    assert client.delete(ME, headers=bearer(client, email="gone@example.org")).status_code == 204

    response = client.get(STAFF_LIST, headers=staff_headers)

    assert response.status_code == 200
    assert contracts.validate_response(ADMIN_ACCOUNTS, "get", 200, response.json) == []
    items = response.json["items"]
    assert [item["email"] for item in items] == ["staff@example.org", "rui@example.org"]
    assert items[1] == created
    assert all(item["role"] == "staff" for item in items)
    assert gone not in {item["account_id"] for item in items}
    text = response.get_data(as_text=True)
    assert "ana@example.org" not in text and "argon2" not in text


def test_nfr_sec_06_staff_creation_logs_no_secret_or_personal_data(client, owner, staff_headers):
    with captured_logs() as handler:
        created = create_staff_account(client, staff_headers).json

    password_hash = account_row(owner, created["account_id"])["password_hash"]
    token = staff_headers["Authorization"].removeprefix("Bearer ")
    actor = jwt.decode(token, options={"verify_signature": False})["sub"]
    log = "\n".join(handler.lines)
    for secret in (NEW_STAFF_PASSWORD, password_hash, token, "rui@example.org", "Rui"):
        assert secret not in log
    (line,) = [line for line in handler.lines if "Staff account created" in line]
    assert f"account_id={created['account_id']}" in line
    assert f"actor_account_id={actor}" in line
