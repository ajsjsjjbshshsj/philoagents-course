"""Private read-only service. Run as one process, separately from the game."""

from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from threading import BoundedSemaphore
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
)
from fastapi.staticfiles import StaticFiles
from pymongo.errors import PyMongoError

from .analytics_engine import dashboard
from .auth import (
    AuthError,
    GoogleOIDC,
    OAuthStateStore,
    SessionStore,
    STATE_COOKIE,
    STATE_TTL_SECONDS,
)
from .budget import summarize_budget
from .cache import TTLCache
from .config import load_config
from .rate_limit import RateLimiter
from .repository import MongoAnalyticsRepository, DataUnavailable
from .stats_bridge import TZ


def create_app(config=None, repository=None, oidc=None, *, preview=False):
    cfg = config or load_config()
    if preview and (
        not repository
        or not repository.is_demo
        or cfg.public_origin != "http://127.0.0.1:8765"
    ):
        raise ValueError("Preview requires synthetic data and loopback")
    if not preview and repository and repository.is_demo:
        raise ValueError("Demo data disabled")
    repo = repository or MongoAnalyticsRepository(
        cfg.mongo_uri,
        cfg.mongo_db_name,
        "trial_events",
        cfg.budget_db_path,
        cfg.mongo_timeout_ms,
    )
    provider = oidc or GoogleOIDC(cfg)
    sessions = SessionStore(cfg.session_idle_seconds, cfg.session_absolute_seconds)
    states = OAuthStateStore()
    limiter = RateLimiter()
    slots = BoundedSemaphore(cfg.max_concurrent_queries)
    cached = TTLCache(cfg.cache_ttl_seconds, max_entries=6)
    root = cfg.resolved_static_dir
    host = urlsplit(cfg.public_origin).netloc
    cookie = "local_demo" if preview else cfg.session_cookie_name
    options = dict(secure=not preview, httponly=True, samesite="lax", path="/admin")
    ready = bool(root and host and (preview or cfg.oauth_configured))

    @asynccontextmanager
    async def lifespan(app):
        yield
        repo.close()

    app = FastAPI(
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        redirect_slashes=False,
    )

    def guard(request):
        path = request.url.path
        if path == "/healthz":
            return PlainTextResponse(
                "ok" if ready else "disabled", 200 if ready else 503
            )
        if not ready or request.headers.get("host") != host:
            return PlainTextResponse("Unavailable", 503)
        if preview and (not request.client or request.client.host != "127.0.0.1"):
            return PlainTextResponse("Forbidden", 403)
        if path in ("/admin/login", "/admin/callback"):
            ok, wait = limiter.allow(
                "login", cfg.login_rate_limit, cfg.rate_window_seconds
            )
            if not ok:
                return PlainTextResponse(
                    "请稍后重试", 429, headers={"Retry-After": str(wait)}
                )
            return None
        if request.headers.get("origin", cfg.public_origin) != cfg.public_origin:
            return PlainTextResponse("Forbidden", 403)
        if (
            request.method != "GET"
            and request.headers.get("origin") != cfg.public_origin
        ):
            return PlainTextResponse("Forbidden", 403)
        session = sessions.get(request.cookies.get(cookie))
        if not session:
            if path in ("/admin", "/admin/"):
                return RedirectResponse("/admin/login", 303)
            return PlainTextResponse("Unauthorized", 401)
        request.state.session = session
        if path.startswith("/admin/api/"):
            ok, wait = limiter.allow("api", cfg.api_rate_limit, cfg.rate_window_seconds)
            if not ok:
                return PlainTextResponse(
                    "Too many requests", 429, headers={"Retry-After": str(wait)}
                )
        return None

    @app.middleware("http")
    async def gate(request: Request, call_next):
        response = guard(request)
        if response is None:
            response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "private, no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Cross-Origin-Resource-Policy": "same-origin",
                "Content-Security-Policy": "default-src 'none'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
            }
        )
        return response

    def signed_in(request, session):
        sessions.revoke(request.cookies.get(cookie))
        res = RedirectResponse("/admin/", 303)
        res.set_cookie(
            cookie, session.session_id, max_age=cfg.session_absolute_seconds, **options
        )
        res.delete_cookie(STATE_COOKIE, **options)
        return res

    @app.get("/admin/login")
    def login(request: Request):
        if preview:
            return signed_in(
                request, sessions.create("demo", "", "本地演示", is_demo=True)
            )
        state, nonce = states.issue()
        res = RedirectResponse(provider.authorization_url(state, nonce), 303)
        res.set_cookie(STATE_COOKIE, state, max_age=STATE_TTL_SECONDS, **options)
        return res

    @app.get("/admin/callback")
    def callback(request: Request):
        if preview:
            return PlainTextResponse("Forbidden", 403)
        try:
            nonce = states.consume(
                request.query_params.get("state"), request.cookies.get(STATE_COOKIE)
            )
            token = provider.exchange_code(request.query_params.get("code", ""))
            claims = provider.verify_id_token(token, nonce)
            return signed_in(request, sessions.create(**claims))
        except AuthError:
            res = PlainTextResponse("无法登录，请使用已授权的管理员账号重新登录。", 403)
            res.delete_cookie(STATE_COOKIE, **options)
            return res

    @app.post("/admin/logout")
    def logout(request: Request):
        sessions.revoke(request.cookies.get(cookie))
        res = PlainTextResponse("", 204)
        res.delete_cookie(cookie, **options)
        return res

    @app.get("/admin/api/session")
    def profile(request: Request):
        return {
            "demo": request.state.session.is_demo,
            "today": datetime.now(TZ).date(),
            "ttl": cfg.session_idle_seconds,
        }

    @app.get("/admin/api/report")
    def report(start: date, end: date):
        now = datetime.now(TZ)
        today = now.date()
        first = today - timedelta(days=29)
        if (
            not first <= start <= end <= today
            or (end - start).days >= cfg.max_range_days
        ):
            return PlainTextResponse("请选择最近 30 天内的日期", 400)
        if not slots.acquire(blocking=False):
            return PlainTextResponse("稍后重试", 429)

        def compute():
            rows, error = repo.fetch_budget(first, today)
            budget = summarize_budget(rows, today, cfg.budget_limit_units, error)
            try:
                return dashboard(
                    repo.fetch_events(first, today), start, end, now, budget
                )
            except (
                DataUnavailable,
                PyMongoError,
                ValueError,
                TypeError,
                KeyError,
                OSError,
            ):
                # Do not cache outages or expose driver errors, secrets or event fields.
                raise DataUnavailable from None

        try:
            try:
                result, hit = cached.get_or_compute((today, start, end), compute)
                return JSONResponse(
                    result, headers={"X-Report-Cache": "hit" if hit else "miss"}
                )
            except DataUnavailable:
                rows, error = repo.fetch_budget(first, today)
                return JSONResponse(
                    {
                        "unavailable": True,
                        "updated_at": now.isoformat(),
                        "budget": summarize_budget(
                            rows, today, cfg.budget_limit_units, error
                        ),
                    }
                )
        finally:
            slots.release()

    @app.get("/admin")
    @app.get("/admin/")
    def index():
        return FileResponse(root / "index.html")

    if root:
        for folder in ("assets", "avatars"):
            if (root / folder).is_dir():
                app.mount("/admin/" + folder, StaticFiles(directory=root / folder))
    return app
