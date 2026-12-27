"""Configuration for the isolated admin analytics service. Fail closed by default."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _int_env(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.getenv(name)
    if not raw:
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        return default
    return max(minimum, min(maximum, value))


@dataclass(frozen=True)
class AdminConfig:
    public_origin: str = ""

    # Read-only data sources (never reuse game write credentials)
    mongo_uri: str = ""
    mongo_db_name: str = "philoagents"
    mongo_timeout_ms: int = 5000
    budget_db_path: str = "/ledger/daily.sqlite"
    budget_limit_units: int = 100_000_000  # 10.00 CNY in 1e-7 CNY integer units

    # Google OAuth 2.0 / OIDC (strict single-admin allowlist)
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = ""
    admin_google_sub: str = ""
    admin_google_email: str = ""
    binding_file: str = ""
    session_cookie_name: str = "__Secure-philo_admin_session"
    session_idle_seconds: int = 30 * 60
    session_absolute_seconds: int = 8 * 3600

    # Operational safeguards
    cache_ttl_seconds: int = 300
    login_rate_limit: int = 10
    api_rate_limit: int = 120
    rate_window_seconds: int = 60
    max_concurrent_queries: int = 1
    max_range_days: int = 30
    static_dir: str = ""

    @property
    def oauth_configured(self) -> bool:
        return bool(
            self.google_client_id.strip()
            and self.google_client_secret.strip()
            and self.google_redirect_uri.strip()
            and self.public_origin.startswith("https://")
            and self.google_redirect_uri == self.public_origin + "/admin/callback"
            and self.admin_allowlist_configured
        )

    @property
    def admin_allowlist_configured(self) -> bool:
        if self.admin_google_sub.strip():
            return True
        return bool(
            self.binding_file
            and self.admin_google_email.endswith("@gmail.com")
            and Path(self.binding_file).is_file()
        )

    @property
    def resolved_static_dir(self) -> Path | None:
        candidates = []
        if self.static_dir:
            candidates.append(Path(self.static_dir))
        candidates.append(Path("/app/static"))
        candidates.append(Path(__file__).resolve().parents[2] / "web" / "dist")
        for path in candidates:
            if (path / "index.html").is_file():
                return path
        return None


def load_config() -> AdminConfig:
    return AdminConfig(
        public_origin=os.getenv("ADMIN_PUBLIC_ORIGIN", "").strip().rstrip("/"),
        mongo_uri=os.getenv("ADMIN_MONGO_URI", "").strip(),
        mongo_db_name=os.getenv("ADMIN_MONGO_DB_NAME", "philoagents").strip()
        or "philoagents",
        mongo_timeout_ms=_int_env("ADMIN_MONGO_TIMEOUT_MS", 5000, 1000, 15000),
        budget_db_path=os.getenv(
            "ADMIN_BUDGET_DB_PATH", "/ledger/daily.sqlite"
        ).strip(),
        budget_limit_units=_int_env(
            "ADMIN_BUDGET_LIMIT_UNITS", 100_000_000, 1, 10_000_000_000
        ),
        google_client_id=os.getenv("ADMIN_GOOGLE_CLIENT_ID", "").strip(),
        google_client_secret=os.getenv("ADMIN_GOOGLE_CLIENT_SECRET", "").strip(),
        google_redirect_uri=os.getenv("ADMIN_GOOGLE_REDIRECT_URI", "").strip(),
        binding_file=os.getenv("ADMIN_BINDING_FILE", "").strip(),
        admin_google_sub=os.getenv("ADMIN_GOOGLE_SUB", "").strip(),
        admin_google_email=os.getenv("ADMIN_GOOGLE_EMAIL", "").strip().lower(),
        session_idle_seconds=_int_env("ADMIN_SESSION_IDLE_SECONDS", 1800, 60, 86400),
        session_absolute_seconds=_int_env(
            "ADMIN_SESSION_ABSOLUTE_SECONDS", 28800, 300, 86400 * 7
        ),
        cache_ttl_seconds=_int_env("ADMIN_CACHE_TTL_SECONDS", 300, 0, 3600),
        login_rate_limit=_int_env("ADMIN_LOGIN_RATE_LIMIT", 10, 1, 100),
        api_rate_limit=_int_env("ADMIN_API_RATE_LIMIT", 120, 5, 1000),
        rate_window_seconds=_int_env("ADMIN_RATE_WINDOW_SECONDS", 60, 10, 3600),
        max_concurrent_queries=_int_env("ADMIN_MAX_CONCURRENT_QUERIES", 1, 1, 1),
        max_range_days=_int_env("ADMIN_MAX_RANGE_DAYS", 30, 1, 30),
        static_dir=os.getenv("ADMIN_STATIC_DIR", "").strip(),
    )
