"""Optional cross-device recovery codes. The plaintext code is never stored."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field, UUID4

from philoagents.config import settings
from philoagents.infrastructure.mongo.database import get_database

# Crockford Base32 without I, L, O, U. 32 characters hold 160 bits.
_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_CODE_BYTES = 20
_CODE_CHARS = 32
_GROUP = 4
COLLECTION = "recovery_codes"


class RecoveryIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    companion_key: UUID4
    player_id: str | None = Field(default=None, max_length=100)


class RecoveryRestore(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=1, max_length=80)
    player_id: str | None = Field(default=None, max_length=100)


class RecoveryDenied(Exception):
    """Raised when a recovery code is missing, malformed, or no longer valid."""


def collection():
    return get_database()[COLLECTION]


def ensure_indexes() -> None:
    table = collection()
    table.create_index("code_hmac", unique=True, name="recovery_code_hmac")


def pepper() -> bytes:
    secret = settings.SESSION_SECRET or "philoagents-local-recovery"
    return secret.encode()


def generate_code() -> str:
    raw = secrets.token_bytes(_CODE_BYTES)
    bits = int.from_bytes(raw, "big")
    chars = []
    for shift in range((_CODE_CHARS - 1) * 5, -1, -5):
        chars.append(_ALPHABET[(bits >> shift) & 31])
    grouped = "".join(chars)
    return "-".join(grouped[i : i + _GROUP] for i in range(0, _CODE_CHARS, _GROUP))


def normalize_code(raw: str | None) -> str:
    if not raw:
        raise RecoveryDenied("恢复码无效或已作废")
    mapped = []
    for char in raw.upper():
        if char in " -":
            continue
        if char in "O":
            char = "0"
        elif char in "IL":
            char = "1"
        if char not in _ALPHABET:
            raise RecoveryDenied("恢复码无效或已作废")
        mapped.append(char)
    if len(mapped) != _CODE_CHARS:
        raise RecoveryDenied("恢复码无效或已作废")
    return "".join(mapped)


def code_hmac(normalized: str) -> str:
    return hmac.new(
        pepper(), f"recovery-v1:{normalized}".encode(), hashlib.sha256
    ).hexdigest()


def seal_companion(normalized: str, companion_key: str) -> str:
    key = hmac.new(
        pepper(), f"companion-seal-v1:{normalized}".encode(), hashlib.sha256
    ).digest()
    raw = companion_key.encode()
    sealed = bytes(byte ^ key[index % len(key)] for index, byte in enumerate(raw))
    return sealed.hex()


def unseal_companion(normalized: str, sealed_hex: str) -> str:
    key = hmac.new(
        pepper(), f"companion-seal-v1:{normalized}".encode(), hashlib.sha256
    ).digest()
    raw = bytes.fromhex(sealed_hex)
    plain = bytes(byte ^ key[index % len(key)] for index, byte in enumerate(raw))
    return plain.decode()


def status(player_id: str) -> dict:
    doc = collection().find_one({"_id": player_id})
    if not doc:
        return {"has_code": False}
    created = doc.get("created_at")
    return {
        "has_code": True,
        "created_at": created.isoformat() if hasattr(created, "isoformat") else created,
    }


def issue(player_id: str, companion_key: str) -> dict:
    code = generate_code()
    normalized = normalize_code(code)
    now = datetime.now(timezone.utc)
    collection().replace_one(
        {"_id": player_id},
        {
            "_id": player_id,
            "code_hmac": code_hmac(normalized),
            "companion_seal": seal_companion(normalized, str(companion_key)),
            "created_at": now,
        },
        upsert=True,
    )
    return {"code": code, "created_at": now.isoformat()}


def revoke(player_id: str) -> dict:
    collection().delete_one({"_id": player_id})
    return {"has_code": False}


def restore(raw_code: str) -> dict:
    try:
        normalized = normalize_code(raw_code)
    except RecoveryDenied:
        # Keep the failure path similar in cost to a real lookup.
        hmac.compare_digest(code_hmac("0" * _CODE_CHARS), "0" * 64)
        raise
    digest = code_hmac(normalized)
    doc = collection().find_one({"code_hmac": digest})
    stored = doc.get("code_hmac", "") if doc else ""
    if not doc or not hmac.compare_digest(stored, digest):
        raise RecoveryDenied("恢复码无效或已作废")
    companion_key = unseal_companion(normalized, doc["companion_seal"])
    return {"player_id": doc["_id"], "companion_key": companion_key}
