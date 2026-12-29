"""Session tokens and keyed verification-code digests.

Session secrets are stored as SHA-256 hashes. Six-digit codes have a tiny
search space, so their digests are HMAC-SHA256 under a server secret and
compared in constant time.
"""

from __future__ import annotations

from hashlib import sha256
import hmac
import secrets


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def digest_session(token: str) -> str:
    return sha256(token.encode("utf-8")).hexdigest()


def verification_digest(secret: str, target: str, purpose: str, code: str) -> str:
    if type(secret) is not str or not secret:
        raise ValueError("A non-empty server secret is required")
    message = f"{target}:{purpose}:{code}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, sha256).hexdigest()


def digests_equal(left: str, right: str) -> bool:
    if type(left) is not str or type(right) is not str:
        return False
    return hmac.compare_digest(left, right)


def new_verification_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"
