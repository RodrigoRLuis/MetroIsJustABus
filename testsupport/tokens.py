"""RS256 access tokens for tests, signed with a key pair generated per test run (ADR-005).

No key is committed; core does not issue tokens yet, so tests sign their own with the claims of
contracts/tokens/access-token-v1.schema.json.
"""

import uuid
from dataclasses import dataclass
from functools import lru_cache

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

# A fixed "now" for the injected clock: 2026-12-01T00:00:00Z.
NOW = 1_796_083_200


@dataclass(frozen=True)
class Signer:
    private_key: rsa.RSAPrivateKey
    public_pem: str

    def token(self, account_id: uuid.UUID | str, role: str = "passenger", **changes) -> str:
        claims = {
            "sub": str(account_id),
            "role": role,
            "iss": "core",
            "aud": "metroisjustabus",
            "iat": NOW - 60,
            "exp": NOW - 60 + 1800,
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
