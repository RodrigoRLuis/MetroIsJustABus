"""Access-token key pairs for tests (TD-009). Generated per test session, never committed."""

from dataclasses import dataclass
from functools import lru_cache

from infra.dev_keys import generate_key_pair


@dataclass(frozen=True)
class KeyPair:
    private_pem: str
    public_pem: str


@lru_cache(maxsize=1)
def session_key_pair() -> KeyPair:
    """The pair core signs with in this session; the root conftest sets it as JWT_PRIVATE_KEY."""
    return KeyPair(*generate_key_pair())
