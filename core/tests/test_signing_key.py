"""Core checks its signing key at startup (NFR-SEC-02, NFR-SEC-01; TD-009)."""

import logging
import uuid
from datetime import datetime, timezone

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from core.app import create_app
from infra.dev_keys import env_value
from platform_common.runtime import ConfigurationError
from tests.test_deployment_config import env_example

VARIABLE = "JWT_PRIVATE_KEY"


def pem(key) -> str:
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()


def startup_error(monkeypatch, value: str | None) -> str:
    if value is None:
        monkeypatch.delenv(VARIABLE, raising=False)
    else:
        monkeypatch.setenv(VARIABLE, value)
    with pytest.raises(ConfigurationError) as raised:
        create_app()
    # No parser exception travels with the error: it could quote the configured value.
    error = raised.value
    assert error.__cause__ is None and (error.__context__ is None or error.__suppress_context__)
    return str(raised.value)


@pytest.mark.parametrize("value", [None, ""])
def test_nfr_sec_02_missing_signing_key_fails_startup(monkeypatch, value):
    assert VARIABLE in startup_error(monkeypatch, value)


def test_nfr_sec_02_placeholder_signing_key_fails_startup_without_printing_value(
    monkeypatch, caplog
):
    placeholder = env_example()[VARIABLE]
    caplog.set_level(logging.DEBUG)

    message = startup_error(monkeypatch, placeholder)

    assert VARIABLE in message
    assert placeholder not in message
    assert placeholder not in caplog.text


@pytest.mark.parametrize(
    "key",
    [
        rsa.generate_private_key(public_exponent=65537, key_size=1024),
        ec.generate_private_key(ec.SECP256R1()),
    ],
    ids=["rsa-1024", "ec-p256"],
)
def test_nfr_sec_02_short_or_non_rsa_signing_key_fails_startup(monkeypatch, key):
    value = pem(key)
    message = startup_error(monkeypatch, value)

    assert VARIABLE in message
    assert "PRIVATE KEY" not in message


@pytest.mark.parametrize("form", ["multi-line", "escaped"])
def test_nfr_sec_02_valid_signing_key_in_either_pem_form_starts(monkeypatch, signing_keys, form):
    # A GitHub secret holds a real multi-line PEM; `make dev-keys` writes the `\n`-escaped form.
    value = signing_keys.private_pem
    if form == "escaped":
        value = env_value(value).strip('"')
        assert "\n" not in value
    monkeypatch.setenv(VARIABLE, value)

    app = create_app()
    assert app.test_client().get("/health").status_code == 200

    now = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
    token = app.extensions["core.token_issuer"].issue(uuid.uuid4(), "passenger", now)
    claims = jwt.decode(
        token,
        signing_keys.public_pem,
        algorithms=["RS256"],
        audience="metroisjustabus",
        options={"verify_exp": False},
    )
    assert claims["iss"] == "core"
