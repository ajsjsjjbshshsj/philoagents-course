import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from pymongo.errors import DuplicateKeyError

from philoagents.config import settings
from philoagents.infrastructure import auth, rate_limit
from philoagents.security import delivery, passwords
from philoagents.security.credentials import digest_session


SECRET = "unit-test-account-secret-value"
PASSWORD = "correct-horse"
NEW_PASSWORD = "battery-staple"


class FakeCursor:
    def __init__(self, rows):
        self.rows = list(rows)

    def sort(self, key, direction=1):
        reverse = direction < 0
        self.rows.sort(key=lambda row: row.get(key), reverse=reverse)
        return self

    def __iter__(self):
        return iter(self.rows)


class FakeCollection:
    def __init__(self, unique_fields=()):
        self.rows = {}
        self.unique_fields = unique_fields

    def _match(self, row, query):
        for key, expected in query.items():
            value = row.get(key)
            if isinstance(expected, dict):
                if "$ne" in expected and value == expected["$ne"]:
                    return False
                continue
            if value != expected:
                return False
        return True

    def _unique_conflict(self, doc, ignore_id=None):
        for field in self.unique_fields:
            value = doc.get(field)
            if value in (None, ""):
                continue
            for row in self.rows.values():
                if ignore_id is not None and row.get("_id") == ignore_id:
                    continue
                if row.get(field) == value:
                    return True
        return False

    def find_one(self, query):
        if "_id" in query and len(query) == 1:
            row = self.rows.get(query["_id"])
            return dict(row) if row else None
        for row in self.rows.values():
            if self._match(row, query):
                return dict(row)
        return None

    def find(self, query):
        return FakeCursor(dict(row) for row in self.rows.values() if self._match(row, query))

    def insert_one(self, doc):
        stored = dict(doc)
        if stored["_id"] in self.rows or self._unique_conflict(stored):
            raise DuplicateKeyError("duplicate")
        self.rows[stored["_id"]] = stored
        return SimpleNamespace(inserted_id=stored["_id"])

    def replace_one(self, query, doc, upsert=False):
        key = query.get("_id") or doc.get("_id")
        stored = dict(doc)
        stored["_id"] = key
        if self._unique_conflict(stored, ignore_id=key):
            raise DuplicateKeyError("duplicate")
        existed = key in self.rows
        if not existed and not upsert:
            return SimpleNamespace(matched_count=0, modified_count=0)
        self.rows[key] = stored
        return SimpleNamespace(matched_count=int(existed), modified_count=1, upserted_id=None if existed else key)

    def update_one(self, query, changes):
        row = None
        for current in self.rows.values():
            if self._match(current, query):
                row = current
                break
        if not row:
            return SimpleNamespace(matched_count=0, modified_count=0)
        if self._unique_conflict({**row, **changes.get("$set", {})}, ignore_id=row["_id"]):
            raise DuplicateKeyError("duplicate")
        if "$set" in changes:
            row.update(changes["$set"])
        if "$inc" in changes:
            for field, amount in changes["$inc"].items():
                row[field] = int(row.get(field) or 0) + amount
        return SimpleNamespace(matched_count=1, modified_count=1)

    def delete_one(self, query):
        target = None
        for key, row in self.rows.items():
            if self._match(row, query) or row.get("token_hash") == query.get("token_hash"):
                target = key
                break
        if target is None:
            return SimpleNamespace(deleted_count=0)
        del self.rows[target]
        return SimpleNamespace(deleted_count=1)

    def delete_many(self, query):
        doomed = [key for key, row in self.rows.items() if self._match(row, query)]
        for key in doomed:
            del self.rows[key]
        return SimpleNamespace(deleted_count=len(doomed))

    def create_index(self, *args, **kwargs):
        return kwargs.get("name") or "index"


class CaptureSender:
    def __init__(self):
        self.sent = []

    def send_code(self, target, purpose, code):
        self.sent.append({"target": target, "purpose": purpose, "code": code})

    def last_code(self, target=None, purpose=None):
        for item in reversed(self.sent):
            if target and item["target"] != target:
                continue
            if purpose and item["purpose"] != purpose:
                continue
            return item["code"]
        raise AssertionError("no verification code captured")


@pytest.fixture
def store(monkeypatch):
    accounts = FakeCollection(unique_fields=("email", "phone"))
    sessions = FakeCollection(unique_fields=("token_hash",))
    codes = FakeCollection()
    email = CaptureSender()
    sms = CaptureSender()
    monkeypatch.setattr(settings, "SESSION_SECRET", SECRET)
    monkeypatch.setattr(settings, "EMAIL_MODE", "console")
    monkeypatch.setattr(settings, "SMS_MODE", "console")
    monkeypatch.setattr(auth, "accounts", lambda: accounts)
    monkeypatch.setattr(auth, "sessions", lambda: sessions)
    monkeypatch.setattr(auth, "codes", lambda: codes)
    auth.reset_senders()
    auth.configure_senders(email=email, sms=sms)
    rate_limit._recent.clear()
    return SimpleNamespace(accounts=accounts, sessions=sessions, codes=codes, email=email, sms=sms)


@pytest.fixture
def api(store):
    with patch(
        "philoagents.application.conversation_service.workflow.nodes.get_tools",
        return_value=[],
    ):
        from philoagents.infrastructure import api as api_module
    return api_module


@pytest.fixture
def client(api):
    return TestClient(api.app)


def request_code(client, contact, purpose, *, reset_limits=True):
    if reset_limits:
        rate_limit._recent.clear()
    response = client.post(
        "/auth/verification-codes",
        json={"contact": contact, "purpose": purpose},
    )
    assert response.status_code == 202, response.text
    assert "code" not in response.json()
    return response


def register(client, store, contact="reader@example.com", password=PASSWORD, name="读者"):
    request_code(client, contact, "register")
    sender = store.email if "@" in contact else store.sms
    code = sender.last_code(purpose="register")
    player_id = str(uuid.uuid4())
    companion_key = str(uuid.uuid4())
    response = client.post(
        "/auth/register",
        json={
            "contact": contact,
            "password": password,
            "code": code,
            "display_name": name,
            "player_id": player_id,
            "companion_key": companion_key,
        },
    )
    return response, player_id, companion_key, code


def test_password_hash_uses_argon2id_and_rejects_trim():
    hashed = passwords.hash_password(PASSWORD)
    assert hashed.startswith("$argon2id$")
    assert "m=65536" in hashed and "t=3" in hashed and "p=4" in hashed
    assert passwords.verify_password(hashed, PASSWORD)
    assert not passwords.verify_password(hashed, PASSWORD + " ")
    with pytest.raises(ValueError):
        passwords.hash_password("short")


def test_register_login_and_me(client, store):
    response, player_id, companion_key, code = register(client, store)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["account"]["email_masked"] == "r***@example.com"
    assert body["account"]["player_id"] == player_id
    assert body["progress"]["adopted"] is True
    cookie = response.cookies.get(settings.AUTH_COOKIE_NAME)
    assert cookie
    stored = next(iter(store.accounts.rows.values()))
    blob = str(stored) + str(store.sessions.rows) + str(store.codes.rows)
    assert PASSWORD not in blob
    assert code not in blob
    assert cookie not in blob
    assert stored["password_hash"].startswith("$argon2id$")
    me = client.get("/auth/me")
    assert me.status_code == 200
    assert me.json()["account"]["companion_key"] == companion_key
    assert me.headers["cache-control"] == "no-store"


def test_login_unknown_account_and_wrong_password_share_message(client, store, monkeypatch):
    register(client, store)
    client.post("/auth/logout")
    calls = {"dummy": 0}
    original = passwords.dummy_verify

    def counted(password):
        calls["dummy"] += 1
        return original(password)

    monkeypatch.setattr(auth, "dummy_verify", counted)
    missing = client.post(
        "/auth/login",
        json={"contact": "nobody@example.com", "password": PASSWORD},
    )
    wrong = client.post(
        "/auth/login",
        json={"contact": "reader@example.com", "password": "wrong-password"},
    )
    assert missing.status_code == 401
    assert wrong.status_code == 401
    assert missing.json()["detail"] == wrong.json()["detail"] == auth.GENERIC_LOGIN
    assert calls["dummy"] >= 1


def test_login_switches_to_bound_progress(client, store):
    first, player_id, companion_key, _ = register(client, store)
    assert first.status_code == 200
    client.post("/auth/logout")
    other_player = str(uuid.uuid4())
    other_key = str(uuid.uuid4())
    logged = client.post(
        "/auth/login",
        json={
            "contact": "reader@example.com",
            "password": PASSWORD,
            "player_id": other_player,
            "companion_key": other_key,
        },
    )
    assert logged.status_code == 200
    body = logged.json()
    assert body["progress"]["switched"] is True
    assert body["account"]["player_id"] == player_id
    assert body["account"]["companion_key"] == companion_key
    assert "云端进度" in body["progress"]["notice"]


def test_change_password_revokes_other_sessions(client, store, api):
    register(client, store)
    other = TestClient(api.app)
    other.post(
        "/auth/login",
        json={"contact": "reader@example.com", "password": PASSWORD},
    )
    changed = client.post(
        "/auth/change-password",
        json={
            "current_password": PASSWORD,
            "new_password": NEW_PASSWORD,
            "confirm_password": NEW_PASSWORD,
        },
    )
    assert changed.status_code == 200
    assert client.get("/auth/me").status_code == 200
    assert other.get("/auth/me").status_code == 401
    client.post("/auth/logout")
    denied = client.post(
        "/auth/login",
        json={"contact": "reader@example.com", "password": PASSWORD},
    )
    assert denied.status_code == 401
    ok = client.post(
        "/auth/login",
        json={"contact": "reader@example.com", "password": NEW_PASSWORD},
    )
    assert ok.status_code == 200


def test_reset_password_revokes_sessions(client, store):
    register(client, store)
    assert client.get("/auth/me").status_code == 200
    request_code(client, "reader@example.com", "reset")
    code = store.email.last_code(purpose="reset")
    reset = client.post(
        "/auth/reset-password",
        json={
            "contact": "reader@example.com",
            "code": code,
            "new_password": NEW_PASSWORD,
            "confirm_password": NEW_PASSWORD,
        },
    )
    assert reset.status_code == 200
    assert client.get("/auth/me").status_code == 401
    logged = client.post(
        "/auth/login",
        json={"contact": "reader@example.com", "password": NEW_PASSWORD},
    )
    assert logged.status_code == 200


def test_reset_unknown_contact_does_not_send_or_reveal(client, store):
    response = request_code(client, "ghost@example.com", "reset")
    assert response.json() == {"status": "accepted"}
    assert store.email.sent == []
    failed = client.post(
        "/auth/reset-password",
        json={
            "contact": "ghost@example.com",
            "code": "123456",
            "new_password": NEW_PASSWORD,
            "confirm_password": NEW_PASSWORD,
        },
    )
    assert failed.status_code == 400
    assert failed.json()["detail"] == auth.GENERIC_RESET


def test_bind_email_and_phone_and_uniqueness(client, store, api):
    register(client, store, contact="reader@example.com")
    request_code(client, "13900001111", "bind_phone")
    bound = client.post(
        "/auth/bind-contact",
        json={
            "contact": "13900001111",
            "code": store.sms.last_code(purpose="bind_phone"),
            "password": PASSWORD,
        },
    )
    assert bound.status_code == 200, bound.text
    assert bound.json()["account"]["phone_masked"] == "139****1111"

    other = TestClient(api.app)
    request_code(other, "other@example.com", "register")
    created = other.post(
        "/auth/register",
        json={
            "contact": "other@example.com",
            "password": PASSWORD,
            "code": store.email.last_code(target="other@example.com", purpose="register"),
        },
    )
    assert created.status_code == 200
    request_code(other, "reader@example.com", "bind_email")
    conflict = other.post(
        "/auth/bind-contact",
        json={
            "contact": "reader@example.com",
            "code": store.email.last_code(target="reader@example.com", purpose="bind_email"),
            "password": PASSWORD,
        },
    )
    assert conflict.status_code == 409

    request_code(client, "new@example.com", "bind_email")
    rebound = client.post(
        "/auth/bind-contact",
        json={
            "contact": "new@example.com",
            "code": store.email.last_code(target="new@example.com", purpose="bind_email"),
            "password": PASSWORD,
        },
    )
    assert rebound.status_code == 200
    assert rebound.json()["account"]["email_masked"] == "n***@example.com"


def test_register_phone_account(client, store):
    response, _, _, _ = register(client, store, contact="13800138000", name="旅人")
    assert response.status_code == 200
    assert response.json()["account"]["phone_masked"] == "138****8000"
    client.post("/auth/logout")
    logged = client.post(
        "/auth/login",
        json={"contact": "13800138000", "password": PASSWORD},
    )
    assert logged.status_code == 200


def test_verification_code_expiry_attempts_and_reuse(client, store):
    request_code(client, "reader@example.com", "register")
    code = store.email.last_code()
    row = next(iter(store.codes.rows.values()))
    row["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)
    expired = client.post(
        "/auth/register",
        json={"contact": "reader@example.com", "password": PASSWORD, "code": code},
    )
    assert expired.status_code == 400
    assert "过期" in expired.json()["detail"]

    rate_limit._recent.clear()
    request_code(client, "reader@example.com", "register")
    fresh = store.email.last_code()
    for _ in range(5):
        bad = client.post(
            "/auth/register",
            json={"contact": "reader@example.com", "password": PASSWORD, "code": "000000"},
        )
        assert bad.status_code == 400
    locked = client.post(
        "/auth/register",
        json={"contact": "reader@example.com", "password": PASSWORD, "code": fresh},
    )
    assert locked.status_code == 400
    assert "次数" in locked.json()["detail"]

    rate_limit._recent.clear()
    request_code(client, "once@example.com", "register")
    once = store.email.last_code(target="once@example.com")
    first = client.post(
        "/auth/register",
        json={"contact": "once@example.com", "password": PASSWORD, "code": once},
    )
    assert first.status_code == 200
    client.post("/auth/logout")
    reused = client.post(
        "/auth/register",
        json={"contact": "once@example.com", "password": PASSWORD, "code": once},
    )
    assert reused.status_code == 400


def test_logout_clears_session(client, store):
    register(client, store)
    assert client.get("/auth/me").status_code == 200
    logged_out = client.post("/auth/logout")
    assert logged_out.status_code == 200
    assert client.get("/auth/me").status_code == 401
    assert store.sessions.rows == {}


def test_guest_progress_is_adopted_only_when_unbound(client, store):
    player_id = str(uuid.uuid4())
    companion_key = str(uuid.uuid4())
    request_code(client, "reader@example.com", "register")
    created = client.post(
        "/auth/register",
        json={
            "contact": "reader@example.com",
            "password": PASSWORD,
            "code": store.email.last_code(),
            "player_id": player_id,
            "companion_key": companion_key,
        },
    )
    assert created.json()["account"]["player_id"] == player_id
    stored = next(iter(store.accounts.rows.values()))
    assert stored["companion_key"] == companion_key


def test_verification_and_login_are_rate_limited(client, store):
    request_code(client, "reader@example.com", "register")
    blocked = client.post(
        "/auth/verification-codes",
        json={"contact": "reader@example.com", "purpose": "register"},
    )
    assert blocked.status_code == 429

    rate_limit._recent.clear()
    register(client, store, contact="limit@example.com")
    client.post("/auth/logout")
    for _ in range(5):
        client.post(
            "/auth/login",
            json={"contact": "limit@example.com", "password": "wrong-password"},
        )
    limited = client.post(
        "/auth/login",
        json={"contact": "limit@example.com", "password": PASSWORD},
    )
    assert limited.status_code == 429


def test_unauthenticated_bind_code_does_not_consume_target_budget(client, store):
    denied = client.post(
        "/auth/verification-codes",
        json={"contact": "13900001111", "purpose": "bind_phone"},
    )
    assert denied.status_code == 401
    register(client, store)
    request_code(client, "13900001111", "bind_phone")


def test_disabled_delivery_fails_closed(client, store, monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_MODE", "disabled")
    auth.reset_senders()
    response = client.post(
        "/auth/verification-codes",
        json={"contact": "reader@example.com", "purpose": "register"},
    )
    assert response.status_code == 503
    assert "code" not in response.text
    auth.configure_senders(email=store.email, sms=store.sms)


def test_delivery_adapters_console_smtp_webhook_and_disabled(monkeypatch, capsys):
    disabled = delivery.DisabledEmailSender()
    with pytest.raises(delivery.DeliveryError):
        disabled.send_code("a@example.com", "register", "123456")
    delivery.ConsoleEmailSender().send_code("a@example.com", "register", "123456")
    delivery.ConsoleSmsSender().send_code("13800138000", "register", "654321")
    printed = capsys.readouterr().out
    assert "123456" in printed and "654321" in printed

    built = delivery.build_email_sender({"EMAIL_MODE": "disabled"})
    assert isinstance(built, delivery.DisabledEmailSender)
    sms = delivery.build_sms_sender({})
    assert isinstance(sms, delivery.DisabledSmsSender)

    class BoomSMTP:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("smtp secret boom")

    monkeypatch.setattr(delivery.smtplib, "SMTP", BoomSMTP)
    sender = delivery.SmtpEmailSender(
        host="smtp.example.com",
        port=587,
        username="user",
        password="secret",
        sender="noreply@example.com",
    )
    with pytest.raises(delivery.DeliveryError) as err:
        sender.send_code("a@example.com", "register", "123456")
    assert "secret" not in str(err.value)
    assert "boom" not in str(err.value)

    class FakeResponse:
        status_code = 500

    class FakeClient:
        def post(self, *args, **kwargs):
            return FakeResponse()

    webhook = delivery.WebhookSmsSender(url="https://sms.example/send", client=FakeClient())
    with pytest.raises(delivery.DeliveryError):
        webhook.send_code("13800138000", "reset", "123456")


def test_session_store_keeps_hash_not_token(client, store):
    response, *_ = register(client, store)
    token = response.cookies.get(settings.AUTH_COOKIE_NAME)
    row = next(iter(store.sessions.rows.values()))
    assert row["token_hash"] == digest_session(token)
    assert token not in str(row)


def test_indexes_are_declared(store):
    auth.ensure_indexes()
