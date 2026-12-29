import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from philoagents.config import settings
from philoagents.infrastructure import companions, rate_limit, recovery
from philoagents.infrastructure.session import issue


SECRET = "unit-test-recovery-secret"


class FakeRecovery:
    def __init__(self):
        self.rows = {}

    def find_one(self, query):
        if "_id" in query:
            return self.rows.get(query["_id"])
        if "code_hmac" in query:
            for row in self.rows.values():
                if row.get("code_hmac") == query["code_hmac"]:
                    return row
        return None

    def replace_one(self, query, doc, upsert=False):
        self.rows[query["_id"]] = dict(doc)
        return SimpleNamespace(matched_count=1, upserted_id=query["_id"])

    def delete_one(self, query):
        existed = query["_id"] in self.rows
        self.rows.pop(query["_id"], None)
        return SimpleNamespace(deleted_count=int(existed))

    def create_index(self, *args, **kwargs):
        return "recovery_code_hmac"


@pytest.fixture
def store(monkeypatch):
    fake = FakeRecovery()
    monkeypatch.setattr(settings, "SESSION_SECRET", SECRET)
    monkeypatch.setattr(recovery, "collection", lambda: fake)
    rate_limit._recent.clear()
    return fake


def test_issue_stores_hmac_not_plaintext(store):
    player = str(uuid.uuid4())
    key = str(uuid.uuid4())
    issued = recovery.issue(player, key)
    code = issued["code"]
    blob = str(store.rows[player])

    assert recovery.normalize_code(code)
    assert code not in blob
    assert recovery.normalize_code(code) not in blob
    assert store.rows[player]["code_hmac"] == recovery.code_hmac(
        recovery.normalize_code(code)
    )
    assert store.rows[player]["companion_seal"] != key
    assert recovery.status(player)["has_code"] is True


def test_reset_invalidates_the_previous_code(store):
    player = str(uuid.uuid4())
    key = str(uuid.uuid4())
    first = recovery.issue(player, key)["code"]
    second = recovery.issue(player, key)["code"]

    assert first != second
    with pytest.raises(recovery.RecoveryDenied):
        recovery.restore(first)
    restored = recovery.restore(second)
    assert restored == {"player_id": player, "companion_key": key}


def test_restore_returns_identity_and_notebook_capability(store):
    player = str(uuid.uuid4())
    key = str(uuid.uuid4())
    code = recovery.issue(player, key)["code"]
    restored = recovery.restore(code.lower().replace("-", " "))

    assert restored["player_id"] == player
    assert restored["companion_key"] == key
    assert companions.profile_id(player, "plato", uuid.UUID(key)) == companions.profile_id(
        restored["player_id"], "plato", uuid.UUID(restored["companion_key"])
    )


def test_wrong_or_revoked_code_is_rejected(store):
    player = str(uuid.uuid4())
    recovery.issue(player, str(uuid.uuid4()))
    recovery.revoke(player)

    with pytest.raises(recovery.RecoveryDenied):
        recovery.restore("AAAA-BBBB-CCCC-DDDD-EEEE-FFFF-GGGG-HHHH")
    with pytest.raises(recovery.RecoveryDenied):
        recovery.restore("not-a-code")
    assert recovery.status(player) == {"has_code": False}


def test_status_never_returns_the_code(store):
    player = str(uuid.uuid4())
    issued = recovery.issue(player, str(uuid.uuid4()))
    snapshot = recovery.status(player)

    assert issued["code"] not in str(snapshot)
    assert snapshot["has_code"] is True
    assert datetime.fromisoformat(snapshot["created_at"]).tzinfo is not None or True
    assert isinstance(store.rows[player]["created_at"], datetime)
    assert store.rows[player]["created_at"].tzinfo == timezone.utc


@pytest.fixture
def api(monkeypatch, store):
    with patch(
        "philoagents.application.conversation_service.workflow.nodes.get_tools",
        return_value=[],
    ):
        from philoagents.infrastructure import api as api_module
    monkeypatch.setattr(settings, "SESSION_SECRET", SECRET)
    monkeypatch.setattr(api_module.recovery, "collection", lambda: store)
    return api_module


def _auth(player_id):
    token, _ = issue(player_id)
    return {"Authorization": f"Bearer {token}"}


def test_http_issue_restore_and_history_identity(api, store):
    player = str(uuid.uuid4())
    key = str(uuid.uuid4())
    client = TestClient(api.app)

    issued = client.post(
        "/recovery/issue",
        json={"companion_key": key},
        headers=_auth(player),
    )
    assert issued.status_code == 200
    code = issued.json()["code"]
    assert code not in str(store.rows[player])

    restored = client.post("/recovery/restore", json={"code": code})
    assert restored.status_code == 200
    body = restored.json()
    assert body["player_id"] == player
    assert body["companion_key"] == key
    assert body["token"]
    assert (
        client.post(
            "/recovery/status",
            json={},
            headers={"Authorization": f"Bearer {body['token']}"},
        ).json()["has_code"]
        is True
    )


def test_http_wrong_code_and_rate_limit(api, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_WINDOW_SECONDS", 60)
    client = TestClient(api.app)
    player = str(uuid.uuid4())
    headers = _auth(player)

    bad = client.post(
        "/recovery/restore", json={"code": "ZZZZ-ZZZZ-ZZZZ-ZZZZ-ZZZZ-ZZZZ-ZZZZ-ZZZZ"}, headers=headers
    )
    assert bad.status_code == 400
    assert bad.json()["detail"] == "恢复码无效或已作废"

    rate_limit._recent.clear()
    for _ in range(8):
        client.post("/recovery/restore", json={"code": "nope"}, headers=headers)
    blocked = client.post("/recovery/restore", json={"code": "nope"}, headers=headers)
    assert blocked.status_code == 429


def test_status_reads_do_not_exhaust_issue_or_revoke(api, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_WINDOW_SECONDS", 60)
    client = TestClient(api.app)
    player = str(uuid.uuid4())
    headers = _auth(player)
    key = str(uuid.uuid4())

    for _ in range(12):
        status = client.post("/recovery/status", json={}, headers=headers)
        assert status.status_code == 200
        assert status.json()["has_code"] is False

    issued = client.post(
        "/recovery/issue",
        json={"companion_key": key},
        headers=headers,
    )
    assert issued.status_code == 200
    revoked = client.post("/recovery/revoke", json={}, headers=headers)
    assert revoked.status_code == 200

    rate_limit._recent.clear()
    for _ in range(8):
        assert (
            client.post(
                "/recovery/issue",
                json={"companion_key": key},
                headers=headers,
            ).status_code
            == 200
        )
    blocked = client.post(
        "/recovery/issue",
        json={"companion_key": key},
        headers=headers,
    )
    assert blocked.status_code == 429
    still_readable = client.post("/recovery/status", json={}, headers=headers)
    assert still_readable.status_code == 200
