"""Access token check shared by every backend (TD-003, ADR-005).

Each component builds a TokenVerifier at startup from its own configuration and installs it with
`install_auth`; `require_auth` then answers 401 AUTHENTICATION_REQUIRED or 403 FORBIDDEN before the
handler runs (invariant 2). Verification is local: no component calls core to check a token.

Kept out of `platform_common/__init__` so components that do not verify tokens yet need no PyJWT.
"""

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import wraps
from typing import Any

import jwt
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from flask import Flask, current_app, g, request

from platform_common.runtime import ConfigurationError, error_response

ALGORITHM = "RS256"
ISSUER = "core"
AUDIENCE = "metroisjustabus"
TOKEN_LIFETIME_SECONDS = 1800
ROLES = ("passenger", "staff")
REQUIRED_CLAIMS = ["sub", "role", "iss", "aud", "iat", "exp"]
MIN_KEY_BITS = 2048

# RFC 7235: the scheme is case-insensitive; the token itself is a compact JWS without spaces.
BEARER = re.compile(r"^Bearer ([A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]*)$", re.IGNORECASE)
EXTENSION = "platform_common.auth"

Clock = Callable[[], datetime]


def utc_clock() -> datetime:
    return datetime.now(timezone.utc)


class AuthenticationFailed(Exception):
    """The token is missing, malformed, wrongly signed or addressed, or expired."""


@dataclass(frozen=True)
class Principal:
    account_id: uuid.UUID
    role: str


def pem_from_env(value: str) -> str:
    """Accept a real multi-line PEM (a CI secret) or the one-line `\\n`-escaped form of `.env`."""
    if "\n" not in value and "\\n" in value:
        return value.replace("\\n", "\n")
    return value


def load_public_key(name: str, value: str | None) -> RSAPublicKey:
    """Load an RSA public key from configuration; errors name the variable, never its value."""
    if not value:
        raise ConfigurationError(f"Required environment variable {name} is missing")
    try:
        key = load_pem_public_key(pem_from_env(value).encode("utf-8"))
    except (ValueError, TypeError, UnsupportedAlgorithm):
        raise ConfigurationError(f"{name} is not a valid PEM public key") from None
    if not isinstance(key, RSAPublicKey) or key.key_size < MIN_KEY_BITS:
        raise ConfigurationError(f"{name} must be an RSA key of at least {MIN_KEY_BITS} bits")
    return key


class TokenVerifier:
    def __init__(self, public_key: RSAPublicKey, clock: Clock = utc_clock):
        self.public_key = public_key
        self.clock = clock

    def verify(self, token: str) -> Principal:
        try:
            # Only RS256 is accepted, which rules out `none` and HS256 keyed with the public key.
            # Expiry is checked below against the injected clock, so PyJWT's own clock is off.
            claims = jwt.decode(
                token,
                self.public_key,
                algorithms=[ALGORITHM],
                audience=AUDIENCE,
                issuer=ISSUER,
                options={
                    "require": REQUIRED_CLAIMS,
                    "strict_aud": True,
                    "verify_exp": False,
                    "verify_iat": False,
                },
            )
        except jwt.InvalidTokenError as error:
            raise AuthenticationFailed(type(error).__name__) from None
        iat, exp = claims["iat"], claims["exp"]
        if (
            claims.keys() != set(REQUIRED_CLAIMS)
            or type(iat) is not int
            or type(exp) is not int
            or iat < 0
            or exp - iat != TOKEN_LIFETIME_SECONDS
        ):
            raise AuthenticationFailed("claims do not match the access token contract")
        # RFC 7519: valid only while the current instant is before exp. Instants are epoch seconds,
        # so local time, daylight-saving changes and midnight play no part.
        now = self.clock().timestamp()
        if iat > now:
            raise AuthenticationFailed("token issued in the future")
        if now >= exp:
            raise AuthenticationFailed("expired")
        if claims["role"] not in ROLES:
            raise AuthenticationFailed("unknown role")
        try:
            account_id = uuid.UUID(claims["sub"])
        except (TypeError, ValueError, AttributeError):
            raise AuthenticationFailed("sub is not a UUID") from None
        # uuid.UUID() also parses upper case, no hyphens, braces and urn:uuid:, which the token
        # contract (common-v1.schema.json#/$defs/uuid) does not allow.
        if str(account_id) != claims["sub"]:
            raise AuthenticationFailed("sub is not in canonical form")
        return Principal(account_id, claims["role"])


def install_auth(app: Flask, verifier: TokenVerifier) -> None:
    app.extensions[EXTENSION] = verifier


def unauthenticated() -> Any:
    body, status = error_response(
        "AUTHENTICATION_REQUIRED", "A valid access token is required.", 401
    )
    body.headers["WWW-Authenticate"] = "Bearer"
    return body, status


def require_auth(role: str | None = None) -> Callable:
    """Protect a Flask view: a valid token, and the given role if one is named.

    On success the view runs with `g.principal` (account id and role) set.
    """

    def decorator(view: Callable) -> Callable:
        @wraps(view)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            match = BEARER.match(request.headers.get("Authorization", ""))
            if match is None:
                return unauthenticated()
            try:
                principal = current_app.extensions[EXTENSION].verify(match.group(1))
            except AuthenticationFailed:
                return unauthenticated()
            if role is not None and principal.role != role:
                return error_response("FORBIDDEN", f"This operation requires role {role}.", 403)
            g.principal = principal
            return view(*args, **kwargs)

        return wrapper

    return decorator
