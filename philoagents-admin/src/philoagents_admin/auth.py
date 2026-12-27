"""Strict single-admin Google OAuth 2.0 / OIDC authentication & session store.

Security guarantees:
- Fail closed when OAuth or admin allowlist configuration is incomplete.
- Validates OAuth `state` (CSRF protection) via short-lived HttpOnly cookie.
- Validates Google ID token signature (RS256 via Google JWKS), issuer, audience,
  expiration, issued-at, nonce, email_verified, and exact admin `sub` / `email`.
- Server-side session store supporting immediate logout revocation, idle timeout,
  and absolute expiry. Never accepts game player session tokens.
"""

from __future__ import annotations

import hmac
import os
import re
import secrets
import time
from dataclasses import dataclass
from threading import Lock
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt
from jwt import PyJWKClient

from .config import AdminConfig

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISSUERS = ("https://accounts.google.com", "accounts.google.com")
STATE_COOKIE = "__Secure-philo_admin_oauth"
STATE_TTL_SECONDS = 300


class AuthError(Exception):
    """Raised when login, OAuth verification, or session validation fails."""


@dataclass
class AdminSession:
    session_id: str
    sub: str
    email: str
    name: str
    picture: str
    created_at: float
    last_seen: float
    is_demo: bool = False

    def public_profile(self) -> dict[str, Any]:
        return {
            "name": self.name or "管理员",
            "email": self.email,
            "picture": self.picture,
            "is_demo": self.is_demo,
        }


class SessionStore:
    def __init__(self, idle_seconds: int, absolute_seconds: int) -> None:
        self._idle = idle_seconds
        self._absolute = absolute_seconds
        self._lock = Lock()
        self._sessions: dict[str, AdminSession] = {}

    def create(
        self,
        sub: str,
        email: str,
        name: str = "",
        picture: str = "",
        is_demo: bool = False,
    ) -> AdminSession:
        now = time.time()
        sid = secrets.token_urlsafe(32)
        sess = AdminSession(
            session_id=sid,
            sub=sub,
            email=email,
            name=name,
            picture=picture,
            created_at=now,
            last_seen=now,
            is_demo=is_demo,
        )
        with self._lock:
            self._prune(now)
            self._sessions[sid] = sess
        return sess

    def get(self, sid: str | None) -> AdminSession | None:
        if not sid:
            return None
        now = time.time()
        with self._lock:
            sess = self._sessions.get(sid)
            if sess is None:
                return None
            if (
                now - sess.created_at > self._absolute
                or now - sess.last_seen > self._idle
            ):
                del self._sessions[sid]
                return None
            sess.last_seen = now
            return sess

    def revoke(self, sid: str | None) -> None:
        if not sid:
            return
        with self._lock:
            self._sessions.pop(sid, None)

    def _prune(self, now: float) -> None:
        stale = [
            k
            for k, s in self._sessions.items()
            if now - s.created_at > self._absolute or now - s.last_seen > self._idle
        ]
        for k in stale:
            del self._sessions[k]


class OAuthStateStore:
    """Stores short-lived state -> nonce bindings server-side (single use)."""

    def __init__(self, ttl_seconds: int = STATE_TTL_SECONDS) -> None:
        self._ttl = ttl_seconds
        self._lock = Lock()
        self._items: dict[str, tuple[str, float]] = {}

    def issue(self) -> tuple[str, str]:
        state = secrets.token_urlsafe(24)
        nonce = secrets.token_urlsafe(24)
        now = time.time()
        with self._lock:
            self._prune(now)
            self._items[state] = (nonce, now + self._ttl)
        return state, nonce

    def consume(self, state: str | None, cookie_state: str | None) -> str:
        if not state or not cookie_state:
            raise AuthError("缺少 OAuth state 校验参数")
        if (
            not state.isascii()
            or not cookie_state.isascii()
            or not hmac.compare_digest(state, cookie_state)
        ):
            raise AuthError("OAuth state 校验失败")
        now = time.time()
        with self._lock:
            entry = self._items.pop(state, None)
        if entry is None or entry[1] < now:
            raise AuthError("OAuth 登录状态已过期，请重新登录")
        return entry[0]

    def _prune(self, now: float) -> None:
        for k in [k for k, (_, exp) in self._items.items() if exp < now]:
            del self._items[k]


_binding_lock = Lock()


def _bind_owner(path: str, sub: str) -> None:
    """Single-worker service. Only an explicit enrollment marker permits a first write."""
    if not re.fullmatch(r"[0-9]{1,255}", sub):
        raise AuthError("无效账号")
    try:
        with _binding_lock, open(path, "r+b", buffering=0) as stream:
            binding = stream.read(512)
            expected = f"sub={sub}\n".encode("ascii")
            if binding == b"UNBOUND\n":
                stream.seek(0)
                if stream.write(expected) != len(expected):
                    raise AuthError("绑定失败")
                stream.truncate()
                os.fsync(stream.fileno())
            elif binding != expected:
                raise AuthError("账号未授权")
    except OSError:
        raise AuthError("无法读取管理员绑定") from None


class GoogleOIDC:
    def __init__(
        self, cfg: AdminConfig, jwks_client: PyJWKClient | None = None
    ) -> None:
        self.cfg = cfg
        self._jwks = jwks_client or PyJWKClient(
            GOOGLE_JWKS_URL, cache_keys=False, lifespan=3600, timeout=5
        )

    def authorization_url(self, state: str, nonce: str) -> str:
        if not self.cfg.oauth_configured:
            raise AuthError("管理员 Google OAuth 尚未完整配置")
        params = {
            "client_id": self.cfg.google_client_id,
            "redirect_uri": self.cfg.google_redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "nonce": nonce,
            "prompt": "select_account",
        }
        return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"

    def exchange_code(self, code: str) -> str:
        if not code:
            raise AuthError("缺少授权码")
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(
                    GOOGLE_TOKEN_URL,
                    data={
                        "code": code,
                        "client_id": self.cfg.google_client_id,
                        "client_secret": self.cfg.google_client_secret,
                        "redirect_uri": self.cfg.google_redirect_uri,
                        "grant_type": "authorization_code",
                    },
                )
                resp.raise_for_status()
                token_data = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise AuthError("无法联系 Google 认证服务") from exc
        id_token = token_data.get("id_token")
        if not isinstance(id_token, str) or not id_token:
            raise AuthError("Google 未返回有效 ID Token")
        return id_token

    def verify_id_token(self, id_token: str, expected_nonce: str) -> dict[str, Any]:
        if not self.cfg.oauth_configured:
            raise AuthError("管理员白名单或 OAuth 未配置")
        try:
            signing_key = self._jwks.get_signing_key_from_jwt(id_token)
            claims = jwt.decode(
                id_token,
                signing_key.key,
                algorithms=["RS256"],
                audience=self.cfg.google_client_id,
                issuer=list(GOOGLE_ISSUERS),
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
        except Exception as exc:
            raise AuthError("ID Token 签名或声明校验失败") from exc

        nonce = claims.get("nonce")
        if (
            not isinstance(nonce, str)
            or not nonce.isascii()
            or not hmac.compare_digest(nonce, expected_nonce)
        ):
            raise AuthError("ID Token nonce 校验失败")
        if claims.get("email_verified") is not True:
            raise AuthError("Google 账号邮箱未验证")

        sub = str(claims.get("sub", "")).strip()
        email = str(claims.get("email", "")).strip().lower()
        if (
            not sub
            or not email
            or (self.cfg.admin_google_sub and sub != self.cfg.admin_google_sub)
        ):
            raise AuthError("账号未授权")
        if self.cfg.admin_google_email and email != self.cfg.admin_google_email:
            raise AuthError("账号未授权")
        if claims.get("azp", self.cfg.google_client_id) != self.cfg.google_client_id:
            raise AuthError("客户端不匹配")
        if not self.cfg.admin_google_sub:
            _bind_owner(self.cfg.binding_file, sub)
        return {"sub": sub, "email": email, "name": str(claims.get("name", ""))[:80]}
