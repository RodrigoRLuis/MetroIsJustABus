"""Access-token verification shared by the backends (NFR-SEC-01; ADR-005, TD-008 of
add-subscriptions-and-preferences).

Tokens are signed here with key pairs generated for the test run; the clock is injected."""

import base64
import hashlib
import hmac
import json
import logging
import uuid

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from flask import Flask, g, jsonify

from platform_common.auth import require_role
from platform_common.runtime import install_runtime

NOW = 1_796_385_600
ACCOUNT = "97da7ee2-ffc0-4e18-b65d-16c688d4609e"


def key_pair() -> tuple[rsa.RSAPrivateKey, str]:
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_pem = private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    ).decode("ascii")
    return private, public_pem


@pytest.fixture(scope="module")
def keys() -> tuple[rsa.RSAPrivateKey, str]:
    return key_pair()


def claims(**changes) -> dict:
    values = {
        "sub": ACCOUNT,
        "role": "passenger",
        "iss": "core",
        "aud": "metroisjustabus",
        "iat": NOW - 60,
        "exp": NOW - 60 + 1800,
    }
    values.update(changes)
    return {key: value for key, value in values.items() if value is not None}


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def unsigned(header: dict, payload: dict) -> str:
    return f"{b64(json.dumps(header).encode())}.{b64(json.dumps(payload).encode())}"


def make_app(public_pem: str, clock=lambda: NOW) -> Flask:
    app = Flask(__name__)
    app.config.update(JWT_PUBLIC_KEY=public_pem, CLOCK=clock)
    install_runtime(app, "authtest", "0.0.0", "test")

    @app.get("/passenger-only")
    @require_role("passenger")
    def passenger_only():
        return jsonify({"account_id": str(g.account_id)})

    return app


@pytest.fixture
def client(keys):
    # Built during fixture setup, because install_runtime replaces the root log handlers.
    return make_app(keys[1]).test_client()


def call(client, token: str | None = None, header: str | None = None):
    headers = {"X-Correlation-Id": "auth-test"}
    if header is not None:
        headers["Authorization"] = header
    elif token is not None:
        headers["Authorization"] = f"Bearer {token}"
    return client.get("/passenger-only", headers=headers)


def assert_unauthenticated(response) -> None:
    assert response.status_code == 401
    assert response.json["error"]["code"] == "AUTHENTICATION_REQUIRED"
    assert response.json["error"]["correlation_id"] == "auth-test"
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_nfr_sec_01_valid_passenger_token_sets_account(client, keys):
    token = jwt.encode(claims(), keys[0], algorithm="RS256")

    response = call(client, token)

    assert response.status_code == 200
    assert response.json == {"account_id": ACCOUNT}


@pytest.mark.parametrize(
    "header",
    [None, "", "Bearer", "Bearer ", "Basic dXNlcjpwYXNz", "Token abc", "Bearer not-a-jwt"],
)
def test_nfr_sec_01_missing_or_malformed_header_returns_401(client, header):
    assert_unauthenticated(call(client, header=header))


def test_nfr_sec_01_expired_token_returns_401(keys):
    token = jwt.encode(claims(iat=NOW - 1800, exp=NOW), keys[0], algorithm="RS256")

    # Valid until the second before exp, rejected from exp on (injected clock, no real time).
    assert call(make_app(keys[1], clock=lambda: NOW - 1).test_client(), token).status_code == 200
    assert_unauthenticated(call(make_app(keys[1], clock=lambda: NOW).test_client(), token))
    assert_unauthenticated(call(make_app(keys[1], clock=lambda: NOW + 3600).test_client(), token))


def test_nfr_sec_01_token_signed_with_other_key_returns_401(client):
    other_private, _ = key_pair()
    token = jwt.encode(claims(), other_private, algorithm="RS256")

    assert_unauthenticated(call(client, token))


def test_nfr_sec_01_none_and_hs256_tokens_return_401(client, keys):
    payload = claims()
    none_token = unsigned({"alg": "none", "typ": "JWT"}, payload) + "."
    # Algorithm confusion: an HS256 token whose HMAC secret is the (public) verification key.
    signing_input = unsigned({"alg": "HS256", "typ": "JWT"}, payload)
    digest = hmac.new(keys[1].encode(), signing_input.encode(), hashlib.sha256).digest()
    hs256_token = f"{signing_input}.{b64(digest)}"
    rs512_token = jwt.encode(payload, keys[0], algorithm="RS512")

    for token in (none_token, hs256_token, rs512_token):
        assert_unauthenticated(call(client, token))


@pytest.mark.parametrize(
    "changes",
    [
        {"iss": "ticketing"},
        {"aud": "another-audience"},
        {"sub": None},
        {"role": None},
        {"iat": None},
        {"exp": None},
        {"role": "admin"},
        {"sub": "account-1"},
        {"sub": ACCOUNT.upper()},
        {"sub": 42},
        {"exp": str(NOW + 1800)},
        {"iat": True},
    ],
    ids=lambda changes: ",".join(f"{key}={value}" for key, value in changes.items()),
)
def test_nfr_sec_01_wrong_issuer_audience_or_claims_return_401(client, keys, changes):
    token = jwt.encode(claims(**changes), keys[0], algorithm="RS256")

    assert_unauthenticated(call(client, token))


def test_nfr_sec_01_staff_token_returns_403(client, keys):
    token = jwt.encode(claims(role="staff"), keys[0], algorithm="RS256")

    response = call(client, token)

    assert response.status_code == 403
    assert response.json["error"]["code"] == "FORBIDDEN"


def test_nfr_sec_01_token_not_logged_or_returned(client, keys, caplog):
    other_private, _ = key_pair()
    rejected = [
        jwt.encode(claims(), other_private, algorithm="RS256"),
        jwt.encode(claims(exp=NOW), keys[0], algorithm="RS256"),
    ]
    caplog.set_level(logging.DEBUG)

    for token in rejected:
        response = call(client, token)
        assert_unauthenticated(response)
        assert token not in response.get_data(as_text=True)

    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert caplog.records, "a rejected token should leave a log line"
    for token in rejected:
        for part in token.split("."):
            assert part not in logged
    assert {getattr(record, "component", None) for record in caplog.records} == {"authtest"}


def test_nfr_sec_01_placeholder_public_key_is_configuration_error(keys):
    client = make_app("replace-with-rs256-public-key-pem").test_client()
    token = jwt.encode(claims(), keys[0], algorithm="RS256")

    response = call(client, token)

    assert response.status_code == 500
    assert response.json["error"]["code"] == "CONFIGURATION_ERROR"
    # The app still answers health checks, and a request without a token never needs the key.
    assert client.get("/health").status_code == 200
    assert_unauthenticated(call(client))


def test_nfr_sec_01_public_key_with_escaped_newlines_is_accepted(keys):
    client = make_app(keys[1].replace("\n", "\\n")).test_client()
    token = jwt.encode(claims(), keys[0], algorithm="RS256")

    assert call(client, token).status_code == 200


def test_nfr_sec_01_account_comes_from_each_tokens_sub(client, keys):
    other = str(uuid.uuid4())
    first = call(client, jwt.encode(claims(), keys[0], algorithm="RS256")).json
    second = call(client, jwt.encode(claims(sub=other), keys[0], algorithm="RS256")).json

    assert (first["account_id"], second["account_id"]) == (ACCOUNT, other)
