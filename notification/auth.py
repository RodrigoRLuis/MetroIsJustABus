"""JWT verification (ADR-003): HS256, shared secret, claims `sub`, `role`, `exp`."""

from dataclasses import dataclass

import jwt

from notification.domain import is_uuid

ALGORITHM = "HS256"


class Unauthenticated(Exception):
    """No token, or one that cannot be trusted."""


@dataclass(frozen=True)
class Identity:
    account_id: str
    role: str


def authenticate(authorization: str | None, secret: str) -> Identity:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise Unauthenticated()
    try:
        claims = jwt.decode(
            token.strip(),
            secret,
            algorithms=[ALGORITHM],
            options={"require": ["exp", "sub", "role"]},
        )
    except jwt.InvalidTokenError as error:
        raise Unauthenticated() from error
    if not is_uuid(claims["sub"]) or not isinstance(claims["role"], str):
        raise Unauthenticated()
    return Identity(account_id=claims["sub"].lower(), role=claims["role"])
