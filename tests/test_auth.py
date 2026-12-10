"""The shared token check in platform_common.auth (NFR-SEC-01, FR-ACC-02, FR-ACC-04; TD-002, TD-003,
TD-005, TD-008). Runs on a test-only Flask app, so no component's business logic is involved."""

import base64
import hashlib
import hmac
import json
import uuid
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from flask import Flask, g, jsonify

from platform_common.auth import TokenVerifier, install_auth, load_public_key, require_auth
from platform_common.runtime import ConfigurationError, install_runtime
from testsupport.clock import FixedClock

ISSUED_AT = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
ACCOUNT_ID = uuid.uuid4()


def claims(**changes) -> dict:
    iat = int(changes.pop("issued_at", ISSUED_AT).timestamp())
    base = {
        "sub": str(ACCOUNT_ID),
        "role": "passenger",
        "iss": "core",
        "aud": "metroisjustabus",
        "iat": iat,
        "exp": iat + 1800,
    }
    base.update(changes)
    return {key: value for key, value in base.items() if value is not None}


class Harness:
    """A test app with an any-account route and a staff route that record each handler run."""

    def __init__(self, private_pem: str, public_pem: str, now: datetime = ISSUED_AT):
        self.private_pem = private_pem
        self.clock = FixedClock(now)
        self.calls: list[tuple[uuid.UUID, str]] = []
        app = Flask(__name__)
        install_runtime(app, "test", "0", "test")
        install_auth(app, TokenVerifier(load_public_key("JWT_PUBLIC_KEY", public_pem), self.clock))

        @app.get("/any")
        @require_auth()
        def any_account():
            self.calls.append((g.principal.account_id, g.principal.role))
            return jsonify({"ok": True})

        # TD-008: core has no staff endpoint yet, so FR-ACC-04 is proven on this test-only route.
        @app.get("/staff-only")
        @require_auth(role="staff")
        def staff_only():
            self.calls.append((g.principal.account_id, g.principal.role))
            return jsonify({"ok": True})

        self.client = app.test_client()

    def token(self, key=None, algorithm="RS256", **changes) -> str:
        return jwt.encode(claims(**changes), key or self.private_pem, algorithm=algorithm)

    def get(self, path: str, header: str | None):
        headers = {"Authorization": header} if header is not None else {}
        return self.client.get(path, headers=headers)


@pytest.fixture
def harness(signing_keys) -> Harness:
    return Harness(signing_keys.private_pem, signing_keys.public_pem)


def assert_unauthenticated(response, harness: Harness) -> None:
    assert response.status_code == 401
    assert response.json["error"]["code"] == "AUTHENTICATION_REQUIRED"
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert harness.calls == []


def b64(data: dict) -> str:
    raw = json.dumps(data, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def test_nfr_sec_01_valid_token_reaches_handler(harness):
    response = harness.get("/any", f"Bearer {harness.token()}")

    assert response.status_code == 200
    assert harness.calls == [(ACCOUNT_ID, "passenger")]


def test_nfr_sec_01_missing_token_rejected_before_handler(harness):
    assert_unauthenticated(harness.get("/any", None), harness)


@pytest.mark.parametrize(
    "header",
    [
        "", "Bearer", "Bearer ", "Basic dXNlcjpwYXNz", "Bearer not-a-jwt", "Bearer a.b.c",
        "Token x.y.z",
    ],
)
def test_nfr_sec_01_malformed_token_rejected(harness, header):
    assert_unauthenticated(harness.get("/any", header), harness)


def test_nfr_sec_01_bearer_scheme_is_case_insensitive(harness):
    assert harness.get("/any", f"bearer {harness.token()}").status_code == 200


def test_nfr_sec_01_token_expired_after_1800_seconds_rejected(harness):
    token = harness.token()
    harness.clock.advance(1801)
    assert_unauthenticated(harness.get("/any", f"Bearer {token}"), harness)


def test_nfr_sec_01_token_signed_with_other_key_rejected(harness):
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    assert_unauthenticated(harness.get("/any", f"Bearer {harness.token(key=other)}"), harness)


def test_nfr_sec_01_alg_none_and_hs256_with_public_key_rejected(harness, signing_keys):
    unsigned = f"{b64({'alg': 'none', 'typ': 'JWT'})}.{b64(claims())}."
    # The classic confusion attack: HS256 keyed with the public key a verifier has. PyJWT refuses to
    # sign with a PEM key as an HMAC secret, so the signature is built by hand.
    signing_input = f"{b64({'alg': 'HS256', 'typ': 'JWT'})}.{b64(claims())}"
    mac = hmac.new(signing_keys.public_pem.encode(), signing_input.encode(), hashlib.sha256)
    confused = f"{signing_input}.{base64.urlsafe_b64encode(mac.digest()).decode().rstrip('=')}"
    hs256_secret = harness.token(key="a-shared-secret-of-at-least-32-bytes!", algorithm="HS256")

    for token in (unsigned, confused, hs256_secret):
        assert_unauthenticated(harness.get("/any", f"Bearer {token}"), harness)


@pytest.mark.parametrize(
    "changes",
    [
        {"iss": "ticketing"},
        {"aud": "someone-else"},
        {"aud": ["metroisjustabus"]},
        {"iss": None},
        {"aud": None},
        {"sub": None},
        {"role": None},
        {"exp": None},
        {"iat": None},
        {"sub": "not-a-uuid"},
        {"role": "admin"},
        {"extra_claim": "unexpected"},
    ],
    ids=lambda changes: ",".join(f"{key}={value}" for key, value in changes.items()),
)
def test_nfr_sec_01_wrong_issuer_or_audience_rejected(harness, changes):
    # Also covers missing required claims and claim values outside the token contract.
    assert_unauthenticated(harness.get("/any", f"Bearer {harness.token(**changes)}"), harness)


def test_nfr_sec_01_future_issue_time_rejected(harness):
    token = harness.token(issued_at=ISSUED_AT + timedelta(seconds=1))
    assert_unauthenticated(harness.get("/any", f"Bearer {token}"), harness)


def test_nfr_sec_01_wrong_lifetime_rejected(harness):
    token = harness.token(exp=int(ISSUED_AT.timestamp()) + 3600)
    assert_unauthenticated(harness.get("/any", f"Bearer {token}"), harness)


@pytest.mark.parametrize(
    "sub",
    [
        str(ACCOUNT_ID).upper(),
        ACCOUNT_ID.hex,
        f"{{{ACCOUNT_ID}}}",
        ACCOUNT_ID.urn,
    ],
    ids=["upper-case", "no-hyphens", "braces", "urn"],
)
def test_nfr_sec_01_non_canonical_subject_rejected(harness, sub):
    # uuid.UUID() parses all of these, but the token contract (common-v1 uuid) allows only one form.
    assert_unauthenticated(harness.get("/any", f"Bearer {harness.token(sub=sub)}"), harness)


@pytest.mark.parametrize(
    "issued_at",
    [
        # 00:45 UTC on 2026-10-25 is 01:45 WEST, 15 minutes before Lisbon falls back to WET.
        datetime(2026, 10, 25, 0, 45, tzinfo=timezone.utc),
        datetime(2026, 12, 6, 23, 50, tzinfo=timezone.utc),
    ],
    ids=["lisbon-dst-end", "past-midnight"],
)
def test_nfr_sec_01_expiry_across_dst_change_and_midnight_is_exactly_1800_seconds(
    signing_keys, issued_at
):
    harness = Harness(signing_keys.private_pem, signing_keys.public_pem, now=issued_at)
    header = f"Bearer {harness.token(issued_at=issued_at)}"

    harness.clock.advance(1799)
    assert harness.get("/any", header).status_code == 200
    harness.clock.advance(1)
    assert harness.get("/any", header).status_code == 401
    assert len(harness.calls) == 1


def test_nfr_sec_01_public_key_configuration_is_checked():
    with pytest.raises(ConfigurationError, match="JWT_PUBLIC_KEY"):
        load_public_key("JWT_PUBLIC_KEY", "replace-with-rs256-public-key-pem")
    with pytest.raises(ConfigurationError, match="JWT_PUBLIC_KEY"):
        load_public_key("JWT_PUBLIC_KEY", None)
    short = rsa.generate_private_key(public_exponent=65537, key_size=1024).public_key()
    short_pem = short.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    ).decode()
    with pytest.raises(ConfigurationError, match="JWT_PUBLIC_KEY"):
        load_public_key("JWT_PUBLIC_KEY", short_pem)


def test_fr_acc_04_passenger_token_on_staff_route_forbidden_handler_not_run(harness):
    response = harness.get("/staff-only", f"Bearer {harness.token(role='passenger')}")

    assert response.status_code == 403
    assert response.json["error"]["code"] == "FORBIDDEN"
    assert harness.calls == []


def test_fr_acc_04_staff_token_reaches_handler_with_account_id_and_role(harness):
    response = harness.get("/staff-only", f"Bearer {harness.token(role='staff')}")

    assert response.status_code == 200
    assert harness.calls == [(ACCOUNT_ID, "staff")]


def test_fr_acc_04_no_token_on_staff_route_unauthenticated(harness):
    assert_unauthenticated(harness.get("/staff-only", None), harness)


def test_fr_acc_04_edited_role_claim_rejected(harness):
    header, _, signature = harness.token(role="passenger").split(".")
    edited = f"{header}.{b64(claims(role='staff'))}.{signature}"

    assert_unauthenticated(harness.get("/staff-only", f"Bearer {edited}"), harness)
