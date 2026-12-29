"""Optional player accounts: register, login, password and contact management.

Guest identities stay independent. After login the account either adopts the
current browser's player_id / companion_key or returns the progress already
bound to the account. Recovery codes continue to work on those same ids.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
import re
import uuid

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from pymongo import ASCENDING
from pymongo.errors import DuplicateKeyError, PyMongoError

from philoagents.config import settings
from philoagents.infrastructure.mongo.database import get_database
from philoagents.infrastructure.rate_limit import allow
from philoagents.security.credentials import (
    digest_session,
    digests_equal,
    new_session_token,
    new_verification_code,
    verification_digest,
)
from philoagents.security.delivery import (
    DeliveryConfigurationError,
    DeliveryError,
    build_email_sender,
    build_sms_sender,
)
from philoagents.security.passwords import (
    dummy_verify,
    hash_password,
    needs_rehash,
    password_length_ok,
    verify_password,
)

logger = logging.getLogger(__name__)

ACCOUNTS = "accounts"
SESSIONS = "account_sessions"
CODES = "verification_codes"

CODE_TTL = timedelta(minutes=10)
CODE_MAX_ATTEMPTS = 5
MAX_SESSIONS = 5
GENERIC_LOGIN = "账号或密码不正确"
GENERIC_CODE = "验证码无效或已过期"
GENERIC_RESET = "无法重置密码，请检查验证码后重试"
DELIVERY_UNAVAILABLE = "验证码发送暂不可用"

EMAIL_RE = re.compile(r"^[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}$")
PHONE_RE = re.compile(r"^1[3-9]\d{9}$")
CODE_RE = re.compile(r"^[0-9]{6}$")

PURPOSES = ("register", "reset", "bind_email", "bind_phone")

router = APIRouter(prefix="/auth")

_email_sender = None
_sms_sender = None


class AuthError(Exception):
    def __init__(self, status: int, detail: str):
        self.status = status
        self.detail = detail
        super().__init__(detail)


class ContactBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    contact: str = Field(min_length=3, max_length=254)
    purpose: str = Field(min_length=1, max_length=32)


class RegisterBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    contact: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)
    code: str = Field(min_length=1, max_length=12)
    display_name: str | None = Field(default=None, max_length=40)
    player_id: str | None = Field(default=None, max_length=100)
    companion_key: str | None = Field(default=None, max_length=100)


class LoginBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    contact: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)
    player_id: str | None = Field(default=None, max_length=100)
    companion_key: str | None = Field(default=None, max_length=100)


class ChangePasswordBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=1, max_length=128)
    confirm_password: str = Field(min_length=1, max_length=128)


class ResetPasswordBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    contact: str = Field(min_length=3, max_length=254)
    code: str = Field(min_length=1, max_length=12)
    new_password: str = Field(min_length=1, max_length=128)
    confirm_password: str = Field(min_length=1, max_length=128)


class BindContactBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    contact: str = Field(min_length=3, max_length=254)
    code: str = Field(min_length=1, max_length=12)
    password: str = Field(min_length=1, max_length=128)


def accounts():
    return get_database()[ACCOUNTS]


def sessions():
    return get_database()[SESSIONS]


def codes():
    return get_database()[CODES]


def ensure_indexes() -> None:
    accounts().create_index(
        [("email", ASCENDING)],
        unique=True,
        sparse=True,
        name="accounts_email_unique",
    )
    accounts().create_index(
        [("phone", ASCENDING)],
        unique=True,
        sparse=True,
        name="accounts_phone_unique",
    )
    accounts().create_index("player_id", name="accounts_player_id")
    sessions().create_index("token_hash", unique=True, name="account_session_token")
    sessions().create_index("account_id", name="account_session_account")
    sessions().create_index("expires_at", expireAfterSeconds=0, name="account_session_ttl")
    codes().create_index(
        [("channel", ASCENDING), ("target", ASCENDING), ("purpose", ASCENDING)],
        unique=True,
        name="verification_target_purpose_unique",
    )
    codes().create_index("expires_at", expireAfterSeconds=0, name="verification_ttl")


def secret() -> str:
    return settings.SESSION_SECRET or "philoagents-local-account"


def now() -> datetime:
    return datetime.now(timezone.utc)


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def too_much(key: str, limit: int, window: int | None = None) -> None:
    allowed, retry_after = allow(key, limit, window)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="尝试次数过多，请稍后再试。",
            headers={"Retry-After": str(retry_after)},
        )


def cookie_secure(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    return proto.split(",")[0].strip().lower() == "https"


def set_session_cookie(response: Response, request: Request, token: str) -> None:
    response.set_cookie(
        settings.AUTH_COOKIE_NAME,
        token,
        max_age=settings.AUTH_SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        path="/",
        secure=cookie_secure(request),
    )


def clear_session_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        settings.AUTH_COOKIE_NAME,
        path="/",
        secure=cookie_secure(request),
        httponly=True,
        samesite="lax",
    )


def normalize_email(raw: str) -> str:
    email = raw.strip().lower()
    if len(email) > 254 or not EMAIL_RE.fullmatch(email):
        raise AuthError(400, "请输入有效的邮箱地址")
    return email


def normalize_phone(raw: str) -> str:
    digits = re.sub(r"[\s\-]", "", raw.strip())
    if digits.startswith("+86"):
        digits = digits[3:]
    elif digits.startswith("86") and len(digits) == 13:
        digits = digits[2:]
    if not PHONE_RE.fullmatch(digits):
        raise AuthError(400, "请输入有效的手机号")
    return digits


def parse_contact(raw: str) -> tuple[str, str]:
    value = (raw or "").strip()
    if "@" in value:
        return "email", normalize_email(value)
    return "phone", normalize_phone(value)


def mask_email(email: str | None) -> str | None:
    if not email:
        return None
    local, _, domain = email.partition("@")
    if not domain:
        return "***"
    visible = local[:1] if local else "*"
    return f"{visible}***@{domain}"


def mask_phone(phone: str | None) -> str | None:
    if not phone or len(phone) < 7:
        return "***" if phone else None
    return f"{phone[:3]}****{phone[-4:]}"


def normalize_uuid(raw: str | None) -> str | None:
    if not raw:
        return None
    try:
        return str(uuid.UUID(str(raw)))
    except (ValueError, TypeError):
        return None


def display_name_of(raw: str | None, fallback: str) -> str:
    name = (raw or "").strip()
    if not name:
        return fallback
    if len(name) > 40:
        raise AuthError(400, "昵称最多 40 个字")
    return name


def public_account(doc: dict) -> dict:
    return {
        "id": doc["_id"],
        "display_name": doc.get("display_name") or "访客",
        "email_masked": mask_email(doc.get("email")),
        "phone_masked": mask_phone(doc.get("phone")),
        "has_email": bool(doc.get("email")),
        "has_phone": bool(doc.get("phone")),
        "player_id": doc.get("player_id"),
        "companion_key": doc.get("companion_key"),
        "progress_bound": bool(doc.get("player_id") and doc.get("companion_key")),
    }


def find_account_by_contact(channel: str, target: str) -> dict | None:
    field = "email" if channel == "email" else "phone"
    return accounts().find_one({field: target})


def email_sender():
    global _email_sender
    if _email_sender is None:
        _email_sender = build_email_sender(
            {
                "EMAIL_MODE": settings.EMAIL_MODE,
                "SMTP_HOST": settings.SMTP_HOST,
                "SMTP_PORT": str(settings.SMTP_PORT),
                "SMTP_USERNAME": settings.SMTP_USERNAME,
                "SMTP_PASSWORD": settings.SMTP_PASSWORD,
                "SMTP_FROM": settings.SMTP_FROM,
            }
        )
    return _email_sender


def sms_sender():
    global _sms_sender
    if _sms_sender is None:
        _sms_sender = build_sms_sender(
            {
                "SMS_MODE": settings.SMS_MODE,
                "SMS_WEBHOOK_URL": settings.SMS_WEBHOOK_URL,
                "SMS_WEBHOOK_TOKEN": settings.SMS_WEBHOOK_TOKEN,
            }
        )
    return _sms_sender


def reset_senders() -> None:
    global _email_sender, _sms_sender
    _email_sender = None
    _sms_sender = None


def configure_senders(email=None, sms=None) -> None:
    global _email_sender, _sms_sender
    if email is not None:
        _email_sender = email
    if sms is not None:
        _sms_sender = sms


def delivery_ready(channel: str) -> bool:
    mode = settings.EMAIL_MODE if channel == "email" else settings.SMS_MODE
    return (mode or "disabled").strip().lower() not in ("", "disabled")


def send_code(channel: str, target: str, purpose: str, code: str) -> None:
    try:
        if channel == "email":
            email_sender().send_code(target, purpose, code)
        else:
            sms_sender().send_code(target, purpose, code)
    except (DeliveryError, DeliveryConfigurationError):
        logger.warning("Verification delivery failed (purpose=%s channel=%s)", purpose, channel)
        raise AuthError(503, DELIVERY_UNAVAILABLE) from None


def code_id(channel: str, target: str, purpose: str) -> str:
    return f"{channel}:{target}:{purpose}"


def store_code(channel: str, target: str, purpose: str, code: str) -> str:
    issued = now()
    issue_id = uuid.uuid4().hex
    digest = verification_digest(secret(), f"{channel}:{target}", purpose, code)
    codes().replace_one(
        {"_id": code_id(channel, target, purpose)},
        {
            "_id": code_id(channel, target, purpose),
            "channel": channel,
            "target": target,
            "purpose": purpose,
            "digest": digest,
            "issue_id": issue_id,
            "attempts": 0,
            "consumed_at": None,
            "created_at": issued,
            "expires_at": issued + CODE_TTL,
        },
        upsert=True,
    )
    return issue_id


def consume_code(channel: str, target: str, purpose: str, code: str) -> None:
    if type(code) is not str or not CODE_RE.fullmatch(code):
        raise AuthError(400, GENERIC_CODE)
    expected = verification_digest(secret(), f"{channel}:{target}", purpose, code)
    current = codes().find_one({"_id": code_id(channel, target, purpose)})
    dummy = verification_digest(secret(), "email:missing", purpose, "000000")
    stored = current.get("digest", dummy) if current else dummy
    matched = digests_equal(stored, expected)
    stamp = now()
    if not current:
        raise AuthError(400, GENERIC_CODE)
    expires = current.get("expires_at")
    if expires and expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if current.get("consumed_at") is not None:
        raise AuthError(400, GENERIC_CODE)
    if expires and stamp >= expires:
        raise AuthError(400, "验证码已过期，请重新获取")
    if int(current.get("attempts") or 0) >= CODE_MAX_ATTEMPTS:
        raise AuthError(400, "验证码尝试次数已用尽，请重新获取")
    if not matched:
        codes().update_one(
            {"_id": current["_id"], "issue_id": current.get("issue_id")},
            {"$inc": {"attempts": 1}},
        )
        raise AuthError(400, GENERIC_CODE)
    result = codes().update_one(
        {
            "_id": current["_id"],
            "issue_id": current.get("issue_id"),
            "consumed_at": None,
        },
        {"$set": {"consumed_at": stamp}},
    )
    if result.modified_count != 1:
        raise AuthError(400, GENERIC_CODE)


def should_deliver(purpose: str, channel: str, target: str) -> bool:
    account = find_account_by_contact(channel, target)
    if purpose == "register":
        return True
    if purpose == "reset":
        return account is not None
    if purpose in ("bind_email", "bind_phone"):
        return True
    return False


def request_verification(contact: str, purpose: str, request: Request) -> dict:
    if purpose not in PURPOSES:
        raise AuthError(400, "验证码用途无效")
    channel, target = parse_contact(contact)
    if purpose == "bind_email" and channel != "email":
        raise AuthError(400, "请输入有效的邮箱地址")
    if purpose == "bind_phone" and channel != "phone":
        raise AuthError(400, "请输入有效的手机号")
    if purpose in ("bind_email", "bind_phone"):
        require_account(request)
    ip = client_ip(request)
    too_much(f"auth-code-target-min:{channel}:{target}", 1, 60)
    too_much(f"auth-code-target-hour:{channel}:{target}", 5, 3600)
    too_much(f"auth-code-ip-hour:{ip}", 10, 3600)
    if not delivery_ready(channel) and not _sender_overridden(channel):
        raise AuthError(503, DELIVERY_UNAVAILABLE)
    code = new_verification_code()
    issue_id = store_code(channel, target, purpose, code)
    if should_deliver(purpose, channel, target):
        try:
            send_code(channel, target, purpose, code)
        except AuthError:
            codes().update_one(
                {"_id": code_id(channel, target, purpose), "issue_id": issue_id},
                {"$set": {"consumed_at": now()}},
            )
            raise
    return {"status": "accepted"}


def _sender_overridden(channel: str) -> bool:
    sender = _email_sender if channel == "email" else _sms_sender
    return sender is not None


def bind_progress(account: dict, player_id: str | None, companion_key: str | None) -> dict:
    guest_player = normalize_uuid(player_id)
    guest_key = normalize_uuid(companion_key)
    bound_player = account.get("player_id")
    bound_key = account.get("companion_key")
    notice = ""
    adopted = False
    switched = False
    if not bound_player or not bound_key:
        player = guest_player or str(uuid.uuid4())
        key = guest_key or str(uuid.uuid4())
        accounts().update_one(
            {"_id": account["_id"]},
            {
                "$set": {
                    "player_id": player,
                    "companion_key": key,
                    "updated_at": now(),
                }
            },
        )
        account["player_id"] = player
        account["companion_key"] = key
        adopted = bool(guest_player and guest_key)
        if adopted:
            notice = "已将当前游览进度关联到此账号。"
    elif guest_player and guest_key and (
        guest_player != bound_player or guest_key != bound_key
    ):
        switched = True
        notice = "此账号已有云端进度，已切换为账号进度。本机原先的匿名进度仍可通过恢复码找回。"
    return {
        "adopted": adopted,
        "switched": switched,
        "notice": notice,
        "player_id": account["player_id"],
        "companion_key": account["companion_key"],
    }


def issue_session(account_id: str) -> tuple[str, datetime]:
    token = new_session_token()
    issued = now()
    expires = issued + timedelta(seconds=settings.AUTH_SESSION_TTL_SECONDS)
    sessions().insert_one(
        {
            "_id": digest_session(token),
            "token_hash": digest_session(token),
            "account_id": account_id,
            "created_at": issued,
            "expires_at": expires,
        }
    )
    extra = list(
        sessions()
        .find({"account_id": account_id})
        .sort("created_at", 1)
    )
    if len(extra) > MAX_SESSIONS:
        for stale in extra[: len(extra) - MAX_SESSIONS]:
            sessions().delete_one({"_id": stale["_id"]})
    return token, expires


def revoke_session(token: str | None) -> None:
    if not token:
        return
    sessions().delete_one({"token_hash": digest_session(token)})


def revoke_account_sessions(account_id: str, keep_token: str | None = None) -> None:
    query: dict = {"account_id": account_id}
    if keep_token:
        query["token_hash"] = {"$ne": digest_session(keep_token)}
    sessions().delete_many(query)


def session_token(request: Request) -> str | None:
    return request.cookies.get(settings.AUTH_COOKIE_NAME) or None


def load_session(token: str | None) -> dict | None:
    if not token:
        return None
    row = sessions().find_one({"token_hash": digest_session(token)})
    if not row:
        return None
    expires = row.get("expires_at")
    if expires and expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if not expires or now() >= expires:
        sessions().delete_one({"_id": row["_id"]})
        return None
    account = accounts().find_one({"_id": row["account_id"]})
    if not account:
        sessions().delete_one({"_id": row["_id"]})
        return None
    return account


def require_account(request: Request) -> dict:
    account = load_session(session_token(request))
    if not account:
        raise AuthError(401, "请先登录")
    return account


def require_password(password: str) -> None:
    if not password_length_ok(password):
        raise AuthError(400, "密码长度需为 10 到 128 位")


def register_account(body: RegisterBody, request: Request) -> tuple[dict, str]:
    channel, target = parse_contact(body.contact)
    require_password(body.password)
    consume_code(channel, target, "register", body.code)
    if find_account_by_contact(channel, target):
        raise AuthError(409, "该邮箱或手机号已被注册")
    fallback = mask_email(target) if channel == "email" else mask_phone(target)
    account_id = str(uuid.uuid4())
    stamp = now()
    doc = {
        "_id": account_id,
        "password_hash": hash_password(body.password),
        "display_name": display_name_of(body.display_name, fallback or "访客"),
        "player_id": None,
        "companion_key": None,
        "created_at": stamp,
        "updated_at": stamp,
    }
    if channel == "email":
        doc["email"] = target
        doc["email_verified_at"] = stamp
    else:
        doc["phone"] = target
        doc["phone_verified_at"] = stamp
    try:
        accounts().insert_one(doc)
    except DuplicateKeyError:
        raise AuthError(409, "该邮箱或手机号已被注册") from None
    progress = bind_progress(doc, body.player_id, body.companion_key)
    token, _ = issue_session(account_id)
    return {"account": public_account(doc), "progress": progress}, token


def login_account(body: LoginBody, request: Request) -> tuple[dict, str]:
    ip = client_ip(request)
    try:
        channel, target = parse_contact(body.contact)
    except AuthError:
        dummy_verify(body.password)
        raise AuthError(401, GENERIC_LOGIN) from None
    too_much(f"auth-login-pair:{ip}:{channel}:{target}", 5, 60)
    too_much(f"auth-login-ip:{ip}", 30, 60)
    account = find_account_by_contact(channel, target)
    if account is None:
        dummy_verify(body.password)
        raise AuthError(401, GENERIC_LOGIN)
    if not password_length_ok(body.password) or not verify_password(
        account["password_hash"], body.password
    ):
        if not password_length_ok(body.password):
            dummy_verify(body.password)
        raise AuthError(401, GENERIC_LOGIN)
    if needs_rehash(account["password_hash"]):
        accounts().update_one(
            {"_id": account["_id"]},
            {"$set": {"password_hash": hash_password(body.password), "updated_at": now()}},
        )
    progress = bind_progress(account, body.player_id, body.companion_key)
    token, _ = issue_session(account["_id"])
    fresh = accounts().find_one({"_id": account["_id"]}) or account
    return {"account": public_account(fresh), "progress": progress}, token


def change_password(body: ChangePasswordBody, request: Request) -> dict:
    account = require_account(request)
    if body.new_password != body.confirm_password:
        raise AuthError(400, "两次输入的新密码不一致")
    require_password(body.new_password)
    if not verify_password(account["password_hash"], body.current_password):
        dummy_verify(body.current_password)
        raise AuthError(400, "当前密码不正确")
    if body.current_password == body.new_password:
        raise AuthError(400, "新密码不能与当前密码相同")
    accounts().update_one(
        {"_id": account["_id"]},
        {"$set": {"password_hash": hash_password(body.new_password), "updated_at": now()}},
    )
    revoke_account_sessions(account["_id"], keep_token=session_token(request))
    return {"status": "ok", "detail": "密码已更新，其他设备上的登录已退出。"}


def reset_password(body: ResetPasswordBody, request: Request) -> dict:
    ip = client_ip(request)
    too_much(f"auth-reset-ip:{ip}", 8, 60)
    try:
        channel, target = parse_contact(body.contact)
    except AuthError:
        raise AuthError(400, GENERIC_RESET) from None
    too_much(f"auth-reset-target:{channel}:{target}", 5, 3600)
    if body.new_password != body.confirm_password:
        raise AuthError(400, "两次输入的新密码不一致")
    require_password(body.new_password)
    try:
        consume_code(channel, target, "reset", body.code)
    except AuthError:
        raise AuthError(400, GENERIC_RESET) from None
    account = find_account_by_contact(channel, target)
    if not account:
        raise AuthError(400, GENERIC_RESET)
    accounts().update_one(
        {"_id": account["_id"]},
        {"$set": {"password_hash": hash_password(body.new_password), "updated_at": now()}},
    )
    revoke_account_sessions(account["_id"])
    return {"status": "ok", "detail": "密码已重置，请使用新密码登录。"}


def bind_contact(body: BindContactBody, request: Request) -> dict:
    account = require_account(request)
    ip = client_ip(request)
    too_much(f"auth-bind-ip:{ip}", 8, 60)
    channel, target = parse_contact(body.contact)
    purpose = "bind_email" if channel == "email" else "bind_phone"
    if not verify_password(account["password_hash"], body.password):
        dummy_verify(body.password)
        raise AuthError(400, "当前密码不正确")
    consume_code(channel, target, purpose, body.code)
    owner = find_account_by_contact(channel, target)
    if owner and owner["_id"] != account["_id"]:
        raise AuthError(409, "该邮箱或手机号已被其他账号使用")
    field = "email" if channel == "email" else "phone"
    verified = "email_verified_at" if channel == "email" else "phone_verified_at"
    try:
        accounts().update_one(
            {"_id": account["_id"]},
            {"$set": {field: target, verified: now(), "updated_at": now()}},
        )
    except DuplicateKeyError:
        raise AuthError(409, "该邮箱或手机号已被其他账号使用") from None
    fresh = accounts().find_one({"_id": account["_id"]}) or account
    return {"status": "ok", "account": public_account(fresh)}


def me_payload(request: Request) -> dict:
    account = require_account(request)
    return {"account": public_account(account)}


def logout_account(request: Request) -> dict:
    revoke_session(session_token(request))
    return {"status": "ok"}


def http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, AuthError):
        return HTTPException(status_code=exc.status, detail=exc.detail)
    if isinstance(exc, PyMongoError):
        return HTTPException(status_code=503, detail="账号服务暂不可用")
    raise exc


def apply_no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


@router.get("/me")
def auth_me(request: Request, response: Response):
    apply_no_store(response)
    try:
        return me_payload(request)
    except Exception as exc:
        raise http_error(exc) from None


@router.post("/verification-codes", status_code=202)
def auth_verification_codes(payload: ContactBody, request: Request, response: Response):
    apply_no_store(response)
    try:
        return request_verification(payload.contact, payload.purpose, request)
    except HTTPException:
        raise
    except Exception as exc:
        raise http_error(exc) from None


@router.post("/register")
def auth_register(payload: RegisterBody, request: Request, response: Response):
    apply_no_store(response)
    try:
        body, token = register_account(payload, request)
    except HTTPException:
        raise
    except Exception as exc:
        raise http_error(exc) from None
    set_session_cookie(response, request, token)
    return body


@router.post("/login")
def auth_login(payload: LoginBody, request: Request, response: Response):
    apply_no_store(response)
    try:
        body, token = login_account(payload, request)
    except HTTPException:
        raise
    except Exception as exc:
        raise http_error(exc) from None
    set_session_cookie(response, request, token)
    return body


@router.post("/logout")
def auth_logout(request: Request, response: Response):
    apply_no_store(response)
    try:
        result = logout_account(request)
    except Exception as exc:
        raise http_error(exc) from None
    clear_session_cookie(response, request)
    return result


@router.post("/change-password")
def auth_change_password(payload: ChangePasswordBody, request: Request, response: Response):
    apply_no_store(response)
    too_much(f"auth-change:{client_ip(request)}", 8, 60)
    try:
        return change_password(payload, request)
    except HTTPException:
        raise
    except Exception as exc:
        raise http_error(exc) from None


@router.post("/reset-password")
def auth_reset_password(payload: ResetPasswordBody, request: Request, response: Response):
    apply_no_store(response)
    try:
        result = reset_password(payload, request)
    except HTTPException:
        raise
    except Exception as exc:
        raise http_error(exc) from None
    clear_session_cookie(response, request)
    return result


@router.post("/bind-contact")
def auth_bind_contact(payload: BindContactBody, request: Request, response: Response):
    apply_no_store(response)
    try:
        return bind_contact(payload, request)
    except HTTPException:
        raise
    except Exception as exc:
        raise http_error(exc) from None
