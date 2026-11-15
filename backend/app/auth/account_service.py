
"""Secure password hashing and credential verification for local accounts."""

from pwdlib import PasswordHash

# Use the library's recommended secure password-hashing configuration.
_password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    """Return a secure password hash. Never store the plaintext password."""
    if not isinstance(password, str) or not password:
        raise ValueError("Password must not be empty.")

    return _password_hash.hash(password)


def verify_password(
    password: str,
    password_hash: str,
) -> bool:
    """Verify a password against its stored hash without exposing it."""
    if (
        not isinstance(password, str)
        or not isinstance(password_hash, str)
        or not password_hash
    ):
        return False

    try:
        return _password_hash.verify(password, password_hash)
    except (ValueError, TypeError):
        return False
