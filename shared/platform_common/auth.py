"""Access-token verification for every backend (ADR-005, NFR-SEC-01).

Core signs tokens with RS256; every other backend verifies them locally with the public key from
JWT_PUBLIC_KEY and never asks core (ADR-001). The token itself is never logged or echoed back,
because a leaked token is a valid credential for up to 30 minutes.
"""

import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache, wraps
from typing import Any

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from flask import current_app, g, request

from platform_common.runtime import ConfigurationError, error_response, required_env

ALGORITHMS = ["RS256"]
ISSUER = "core"
AUDIENCE = "metroisjustabus"
ROLES = ("passenger", "staff")
REQUIRED_CLAIMS = ["sub", "role", "iss", "aud", "iat", "exp"]

logger = logging.getLogger(__name__)


class InvalidToken(Exception):
    """The token is malformed, forged, expired or carries unexpected claims."""


@dataclass(frozen=True)
class Identity:
    account_id: uuid.UUID
    role: str


@lru_cache(maxsize=4)
def load_public_key(pem: str) -> RSAPublicKey:
    # Secret stores sometimes keep the PEM on one line with literal \n escapes.
    text = pem.replace("\\n", "\n").strip()
    try:
        key = serialization.load_pem_public_key(text.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as error:
        raise ConfigurationError("JWT_PUBLIC_KEY is not a PEM public key") from error
    if not isinstance(key, RSAPublicKey):
        raise ConfigurationError("JWT_PUBLIC_KEY is not an RSA public key")
    return key


def is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def verify_access_token(token: str, public_key: RSAPublicKey, now: int) -> Identity:
    """Return the token's identity or raise InvalidToken; `now` is epoch seconds (UTC)."""
    try:
        claims = jwt.decode(
            token,
            public_key,
            algorithms=ALGORITHMS,
            audience=AUDIENCE,
            issuer=ISSUER,
            # Time claims are checked below against the injected clock instead of the real one.
            options={
                "require": REQUIRED_CLAIMS,
                "verify_exp": False,
                "verify_iat": False,
                "verify_nbf": False,
            },
        )
    except jwt.PyJWTError as error:
        raise InvalidToken("token rejected") from error

    if not (is_int(claims["iat"]) and is_int(claims["exp"])) or now >= claims["exp"]:
        raise InvalidToken("token expired or without integer times")
    if claims["role"] not in ROLES:
        raise InvalidToken("unknown role")
    try:
        account_id = uuid.UUID(claims["sub"])
    except (ValueError, TypeError, AttributeError) as error:
        raise InvalidToken("sub is not a UUID") from error
    if str(account_id) != claims["sub"]:
        raise InvalidToken("sub is not a canonical UUID")
    return Identity(account_id, claims["role"])


def unauthenticated() -> Any:
    logger.info(
        "Request rejected without a valid access token",
        extra={
            "component": current_app.config.get("COMPONENT", "unknown"),
            "correlation_id": getattr(g, "correlation_id", ""),
        },
    )
    response, status = error_response(
        "AUTHENTICATION_REQUIRED", "A valid access token is required.", 401
    )
    response.headers["WWW-Authenticate"] = "Bearer"
    return response, status


def configured_public_key() -> RSAPublicKey:
    pem = current_app.config.get("JWT_PUBLIC_KEY") or required_env("JWT_PUBLIC_KEY")
    return load_public_key(pem)


def require_role(role: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Verify the bearer token and its role before the view runs; put the account in g.account_id.

    The app may set config["CLOCK"] (a callable returning epoch seconds), so tests need no real
    clock.
    """

    def decorator(view: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(view)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            scheme, _, token = request.headers.get("Authorization", "").partition(" ")
            token = token.strip()
            if scheme.lower() != "bearer" or not token:
                return unauthenticated()
            public_key = configured_public_key()
            clock = current_app.config.get("CLOCK", time.time)
            try:
                identity = verify_access_token(token, public_key, int(clock()))
            except InvalidToken:
                return unauthenticated()
            if identity.role != role:
                return error_response("FORBIDDEN", f"This operation requires role {role}.", 403)
            g.account_id = identity.account_id
            return view(*args, **kwargs)

        return wrapper

    return decorator
