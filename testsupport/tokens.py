"""RS256 access tokens for tests, signed with a key pair generated per test run (ADR-005).

No key is committed. Notification's tests sign their own tokens with the claims of
contracts/tokens/access-token-v1.schema.json, so they do not depend on core's login.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from platform_common.auth import AUDIENCE, ISSUER, TOKEN_LIFETIME_SECONDS

# A fixed "now" for the injected clock: 2026-12-01T00:00:00Z, in epoch seconds for the claims and as
# the instant the token verifier's clock returns.
NOW = 1_796_083_200
NOW_AT = datetime.fromtimestamp(NOW, timezone.utc)


@dataclass(frozen=True)
class Signer:
    private_key: rsa.RSAPrivateKey
    public_pem: str

    def token(self, account_id: uuid.UUID | str, role: str = "passenger", **changes) -> str:
        claims = {
            "sub": str(account_id),
            "role": role,
            "iss": ISSUER,
            "aud": AUDIENCE,
            "iat": NOW - 60,
            "exp": NOW - 60 + TOKEN_LIFETIME_SECONDS,
        }
        claims.update(changes)
        return jwt.encode(claims, self.private_key, algorithm="RS256")

    def headers(self, account_id: uuid.UUID | str, role: str = "passenger") -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token(account_id, role)}"}


@lru_cache(maxsize=1)
def signer() -> Signer:
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_pem = private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    ).decode("ascii")
    return Signer(private, public_pem)
