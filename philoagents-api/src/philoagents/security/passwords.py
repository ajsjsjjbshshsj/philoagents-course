"""Argon2id password hashing.

Plaintext passwords are never trimmed, truncated, stored, or logged. A dummy
verify burns the same work for unknown accounts so login timing does not
reveal whether a contact is registered.
"""

from __future__ import annotations

import secrets

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError

MEMORY_COST = 65536
TIME_COST = 3
PARALLELISM = 4
MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_LENGTH = 128

_HASHER = PasswordHasher(
    memory_cost=MEMORY_COST,
    time_cost=TIME_COST,
    parallelism=PARALLELISM,
    type=Type.ID,
)
_DUMMY_HASH = _HASHER.hash(secrets.token_urlsafe(32))


def password_length_ok(password: object) -> bool:
    return type(password) is str and MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH


def hash_password(password: str) -> str:
    if not password_length_ok(password):
        raise ValueError("password length is invalid")
    return _HASHER.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _HASHER.verify(password_hash, password)
    except (VerificationError, InvalidHashError, TypeError):
        return False


def needs_rehash(password_hash: str) -> bool:
    try:
        return _HASHER.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


def dummy_verify(password: object) -> None:
    candidate = password if type(password) is str else ""
    try:
        _HASHER.verify(_DUMMY_HASH, candidate)
    except (VerificationError, InvalidHashError):
        pass
