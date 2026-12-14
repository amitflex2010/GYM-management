"""Password hashing and opaque tokens."""

import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError

PASSWORD_MIN_LENGTH = 12
PASSWORD_MAX_LENGTH = 128

_hasher = PasswordHasher()
# Verified when there is no real hash, so unknown accounts take as long as known ones.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(32))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        _hasher.verify(password_hash or _DUMMY_HASH, password)
    except VerificationError:
        return False
    return password_hash is not None


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Only hashes are stored, so a database leak does not expose usable tokens."""
    return hashlib.sha256(token.encode()).hexdigest()
