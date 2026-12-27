from datetime import datetime, timedelta
from types import SimpleNamespace
from urllib.parse import urlsplit, parse_qs
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from philoagents_admin.app import create_app
from philoagents_admin.auth import GoogleOIDC, SessionStore
from philoagents_admin.config import AdminConfig
from philoagents_admin.repository import DataUnavailable
from philoagents_admin.stats_bridge import TZ

origin = "https://admin.example.test"
today = datetime.now(TZ).date()
url = f"/admin/api/report?start={today}&end={today}"
private = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class Local:
    is_demo = False
    reads = 0

    def fetch_events(self, *args):
        self.reads += 1
        return []

    def fetch_budget(self, *args):
        return {}, "账本未挂载"

    def close(self):
        pass


@pytest.fixture
def setup(tmp_path):
    (tmp_path / "index.html").write_text("PRIVATE")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "private.js").write_text("PRIVATE")
    cfg = AdminConfig(
        static_dir=str(tmp_path),
        public_origin=origin,
        google_client_id="test",
        google_client_secret="local",
        google_redirect_uri=origin + "/admin/callback",
        admin_google_sub="only",
    )
    oidc = GoogleOIDC(
        cfg,
        SimpleNamespace(
            get_signing_key_from_jwt=lambda token: SimpleNamespace(
                key=private.public_key()
            )
        ),
    )
    db = Local()
    with TestClient(
        create_app(cfg, db, oidc), base_url=origin, follow_redirects=False
    ) as c:
        yield c, oidc, db


def login(setup, **changes):
    c, oidc, _ = setup
    q = parse_qs(urlsplit(c.get("/admin/login").headers["location"]).query)
    claims = dict(
        sub="only",
        email="a@example.test",
        email_verified=True,
        aud="test",
        iss="https://accounts.google.com",
        nonce=q["nonce"][0],
        iat=int(time.time()),
        exp=int(time.time()) + 180,
    )
    claims.update(changes)
    oidc.exchange_code = lambda code: jwt.encode(claims, private, algorithm="RS256")
    return c.get("/admin/callback", params={"state": q["state"][0], "code": "local"})


def test_private(setup):
    c, oidc, db = setup
    assert c.get("/admin/").status_code == 303
    for path in [
        url,
        "/admin/assets/private.js",
        "/admin/api/session",
        "/admin/avatars/kant.jpg",
    ]:
        assert (
            c.get(path, headers={"Authorization": "Bearer player"}).status_code == 401
        )
    assert not db.reads
    res = login(setup)
    assert res.status_code == 303
    assert (
        "Secure" in res.headers["set-cookie"]
        and "HttpOnly" in res.headers["set-cookie"]
    )
    assert c.get("/admin/").text == "PRIVATE"
    assert c.get("/admin/assets/private.js").text == "PRIVATE"
    assert c.get(url).headers["x-report-cache"] == "miss"
    assert c.get(url).headers["x-report-cache"] == "hit"
    assert db.reads == 1
    assert c.get(url).json()["overview"]["budget"]["available"] is False
    assert c.get(url, headers={"origin": "https://other.test"}).status_code == 403
    for start, end in [
        (today - timedelta(days=30), today),
        (today, today + timedelta(days=1)),
        (today, today - timedelta(days=1)),
    ]:
        assert c.get(f"/admin/api/report?start={start}&end={end}").status_code == 400
    assert c.post("/admin/logout").status_code == 403
    old = c.cookies.get(oidc.cfg.session_cookie_name)
    assert c.post("/admin/logout", headers={"origin": origin}).status_code == 204
    assert (
        c.get(
            url, headers={"cookie": f"{oidc.cfg.session_cookie_name}={old}"}
        ).status_code
        == 401
    )


@pytest.mark.parametrize(
    "changes",
    [
        dict(sub="wrong"),
        dict(email_verified=False),
        dict(aud="wrong"),
        dict(azp="other"),
        dict(iss="wrong"),
        dict(exp=1),
        dict(nonce="wrong"),
    ],
)
def test_denied(changes, setup):
    assert login(setup, **changes).status_code == 403
    assert setup[0].get(url).status_code == 401


def test_state_and_rate(setup):
    c, _, _ = setup
    assert c.get("/admin/callback?state=wrong").status_code == 403
    for _ in range(9):
        assert c.get("/admin/login").status_code == 303
    assert c.get("/admin/login").status_code == 429


def test_disabled():
    c = TestClient(create_app(AdminConfig()))
    assert c.get("/admin/login").status_code == 503
    assert c.get(url).status_code == 503
    assert c.get("/healthz").status_code == 503


def test_session(monkeypatch):
    clock = [0]
    monkeypatch.setattr(time, "time", lambda: clock[0])
    sessions = SessionStore(5, 10)
    key = sessions.create("a", "a").session_id
    idle = sessions.create("b", "b").session_id
    for t in (4, 8):
        clock[0] = t
        assert sessions.get(key)
    assert not sessions.get(idle)
    clock[0] = 11
    assert not sessions.get(key)


def test_outage(setup):
    c, _, db = setup
    login(setup)

    def offline(*_):
        raise DataUnavailable("secret")

    db.fetch_events = offline
    response = c.get(url)
    assert response.json()["unavailable"] and "secret" not in response.text
    db.fetch_events = lambda *_: []
    assert "overview" in c.get(url).json()


def test_first_verified_owner_only(setup, tmp_path):
    from dataclasses import replace

    _, provider, db = setup
    pin = tmp_path / "owner"
    cfg = replace(
        provider.cfg,
        admin_google_email="owner@gmail.com",
        admin_google_sub="",
        binding_file=str(pin),
    )
    assert not cfg.oauth_configured
    pin.write_bytes(b"UNBOUND\n")
    assert cfg.oauth_configured
    provider.cfg = cfg
    with TestClient(
        create_app(cfg, db, provider), base_url=origin, follow_redirects=False
    ) as client:
        group = (client, provider, db)
        assert login(group, sub="999").status_code == 403
        assert (
            login(
                group, sub="123", email=cfg.admin_google_email, email_verified=False
            ).status_code
            == 403
        )
        assert pin.read_bytes() == b"UNBOUND\n"
        assert login(group, sub="123", email=cfg.admin_google_email).status_code == 303
        assert pin.read_bytes() == b"sub=123\n"
    with TestClient(
        create_app(cfg, db, provider), base_url=origin, follow_redirects=False
    ) as client:
        group = (client, provider, db)
        assert login(group, sub="999", email=cfg.admin_google_email).status_code == 403
        assert client.get(url).status_code == 401
        assert login(group, sub="123", email=cfg.admin_google_email).status_code == 303
        pin.write_bytes(b"")
        assert login(group, sub="123", email=cfg.admin_google_email).status_code == 403
