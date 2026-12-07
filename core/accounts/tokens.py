"""Core's signing key (TD-009) and access token issuer (TD-002, ADR-005)."""

import uuid
from datetime import datetime

import jwt
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key

from platform_common.auth import (
    ALGORITHM,
    AUDIENCE,
    ISSUER,
    MIN_KEY_BITS,
    TOKEN_LIFETIME_SECONDS,
    pem_from_env,
)
from platform_common.runtime import ConfigurationError

SIGNING_KEY_VARIABLE = "JWT_PRIVATE_KEY"


def load_signing_key(value: str | None) -> RSAPrivateKey:
    """Load core's RSA private key; errors name the variable and never contain its value.

    Called by create_app, so a missing or broken key stops core at startup instead of at the first
    login, and the deployment's health check fails (NFR-CI-09).
    """
    if not value:
        raise ConfigurationError(f"Required environment variable {SIGNING_KEY_VARIABLE} is missing")
    try:
        key = load_pem_private_key(pem_from_env(value).encode("utf-8"), password=None)
    except (ValueError, TypeError, UnsupportedAlgorithm):
        # `from None`: the parser's own message must not travel with the error.
        raise ConfigurationError(
            f"{SIGNING_KEY_VARIABLE} is not a valid unencrypted PEM private key"
        ) from None
    if not isinstance(key, RSAPrivateKey) or key.key_size < MIN_KEY_BITS:
        raise ConfigurationError(
            f"{SIGNING_KEY_VARIABLE} must be an RSA private key of at least {MIN_KEY_BITS} bits"
        )
    return key


class TokenIssuer:
    def __init__(self, private_key: RSAPrivateKey):
        self.private_key = private_key

    def issue(self, account_id: uuid.UUID, role: str, now: datetime) -> str:
        iat = int(now.timestamp())
        claims = {
            "sub": str(account_id),
            "role": role,
            "iss": ISSUER,
            "aud": AUDIENCE,
            "iat": iat,
            "exp": iat + TOKEN_LIFETIME_SECONDS,
        }
        return jwt.encode(claims, self.private_key, algorithm=ALGORITHM)
