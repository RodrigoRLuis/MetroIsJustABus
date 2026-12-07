"""Password hashes with argon2id (TD-001) and the timing-equalising dummy check (TD-004)."""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

# The library defaults: RFC 9106 low-memory profile (time cost 3, 64 MiB, parallelism 4).
# The encoded hash carries its salt and parameters, so they can be raised later without a migration.
_hasher = PasswordHasher()

# Hash of a random value nobody knows, with the same parameters as _hasher. A login for an unknown
# email verifies against it, so it costs as much as a wrong password for a known one (TD-004).
DUMMY_HASH = (
    "$argon2id$v=19$m=65536,t=3,p=4$1SADWEpZ12SBz0imvN3q3g$YsCDPR7MixdjTYsDc6BW+8J9PYPfxkPxdixBtBnZd3Q"
)


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    """True only when the hash exists and matches; an unknown account still pays for one check."""
    try:
        return _hasher.verify(password_hash or DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def uses_current_parameters(password_hash: str) -> bool:
    return not _hasher.check_needs_rehash(password_hash)
