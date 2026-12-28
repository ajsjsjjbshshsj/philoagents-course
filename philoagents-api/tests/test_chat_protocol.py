import uuid
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from philoagents.config import settings
from philoagents.infrastructure import chat_history


@pytest.fixture
def api(monkeypatch):
    # The Studio graph is compiled at import time. Don't load embeddings for API tests.
    with patch("philoagents.application.conversation_service.workflow.nodes.get_tools", return_value=[]):
        from philoagents.infrastructure import api
    monkeypatch.setattr(settings, "SESSION_SECRET", "")
    return api


def test_ws_and_http(api, monkeypatch):
    docs = []

    async def stream(**kwargs):
        for token in ["你", "好\n<", "ques", "tioning", ">"]:
            yield token

    async def invoke(**kwargs):
        return "你好", {"emotion": "questioning", "turn_index": 1}

    monkeypatch.setattr(api, "get_streaming_response", stream)
    monkeypatch.setattr(api, "get_response", invoke)
    monkeypatch.setattr(chat_history, "_collection", lambda: type("DB", (), {"insert_one": docs.append})())
    client = TestClient(api.app)
    msg = {"message": "早", "philosopher_id": "socrates", "player_id": str(uuid.uuid4())}
    with client.websocket_connect("/ws/chat") as ws:
        ws.send_json({"player_id": msg["player_id"]})
        ws.send_json(msg)
        assert ws.receive_json() == {"streaming": True}
        assert ws.receive_json() == {"chunk": "你"}
        assert ws.receive_json() == {"chunk": "好"}
        assert ws.receive_json() == {"streaming": False, "response": "你好", "emotion": "questioning"}
    assert client.post("/chat", json=msg).json() == {
        "response": "你好", "emotion": "questioning", "turn_index": 1
    }
    assert len(docs) == 2
    assert all(d["assistant_message"] == "你好" and d["emotion"] == "questioning" for d in docs)

class Receipts:
    """Emulate only the single-document conditions used by the receipt store."""

    def __init__(self):
        self.rows = {}

    def insert_one(self, row):
        from pymongo.errors import DuplicateKeyError
        if row["_id"] in self.rows:
            raise DuplicateKeyError("duplicate")
        self.rows[row["_id"]] = row

    def find_one(self, key):
        return self.rows.get(key["_id"])

    def find_one_and_update(self, key, changes, **kwargs):
        if "$setOnInsert" in changes:
            return self.rows.setdefault(key["_id"], changes["$setOnInsert"])
        row = self.find_one(key)
        if row["state"] == key["state"] and row["deadline"] <= key["deadline"]["$lte"]:
            row.update(changes["$set"])
            return row

    def update_one(self, key, changes):
        from types import SimpleNamespace
        row = self.find_one(key)
        ok = row["state"] == key["state"]
        if ok:
            row.update(changes["$set"])
            row.pop("deadline", None)
        return SimpleNamespace(matched_count=int(ok))


@pytest.fixture
def turns(api, monkeypatch):
    db = Receipts()
    monkeypatch.setattr(chat_history, "_collection", lambda: db)
    msg = dict(message="我认为勇气值得推敲", philosopher_id="socrates",
               player_id=str(uuid.uuid4()), request_id=str(uuid.uuid4()))
    return TestClient(api.app), msg, db


def test_lost_frame_recovered_across_transports(api, turns, monkeypatch):
    client, msg, db = turns
    from unittest.mock import Mock
    after = Mock(return_value={"companion": {"notes": ["private"]}})
    monkeypatch.setattr(api.companions, "after_turn", after)

    async def stream(**kwargs):
        yield "勇气是什么？<thinking>"

    monkeypatch.setattr(api, "get_streaming_response", stream)
    with client.websocket_connect("/ws/chat") as ws:
        ws.send_json({"player_id": msg["player_id"]})
        ws.send_json(msg)
        assert ws.receive_json()["streaming"]
        assert ws.receive_json()["chunk"] == "勇气是什么？"
        assert ws.receive_json()["kind"] == "saved"
    result = client.post("/chat-history/socrates/receipt", json=msg).json()
    assert result == dict(kind="saved", response="勇气是什么？", emotion="thinking",
                          turn_index=None, recovered=True)
    assert client.post("/chat", json=msg).json() == result
    assert client.post("/chat", json={**msg, "message": "换个问题"}).status_code == 409
    assert len(db.rows) == after.call_count == 1
    for speaker, player in (("plato", msg["player_id"]), ("socrates", str(uuid.uuid4()))):
        other = client.post(f"/chat-history/{speaker}/receipt", json={**msg, "player_id": player})
        assert other.json()["kind"] == "unsaved"


def test_confirmation_fences_late_delivery_and_handles_pending(turns):
    from datetime import datetime, timezone
    from philoagents.infrastructure.turn_receipts import Receipt
    client, msg, db = turns
    path = "/chat-history/socrates/receipt"
    assert client.post(path, json=msg).json()["kind"] == "unsaved"
    assert client.post("/chat", json=msg).json()["kind"] == "unsaved"
    msg["request_id"] = str(uuid.uuid4())
    receipt = Receipt(msg["player_id"], "socrates", msg["request_id"])
    assert receipt.begin(msg["message"], None) is None
    assert client.post(path, json=msg).json()["kind"] == "pending"
    assert client.post("/chat", json=msg).json()["kind"] == "pending"
    db.rows[receipt.key]["deadline"] = datetime.min.replace(tzinfo=timezone.utc)
    assert client.post(path, json=msg).json()["kind"] == "unsaved"
    assert not receipt.finish({"state": "saved"})


@pytest.mark.parametrize("reason", ["exception", "timeout", "empty", "trial_budget"])
@pytest.mark.parametrize("ws", [True, False])
def test_notice_is_not_a_turn(api, turns, monkeypatch, ws, reason):
    client, msg, db = turns

    async def fail(**kwargs):
        if reason == "empty":
            return "", {}
        if reason == "timeout":
            raise TimeoutError()
        if reason == "exception":
            raise RuntimeError("private upstream details")
        exc = RuntimeError("private upstream details")
        exc.body = {"error": {"code": "trial_budget"}}
        raise RuntimeError("wrapped") from exc

    async def stream(**kwargs):
        if reason != "empty":
            yield "不完整"
        await fail()

    monkeypatch.setattr(api, "get_response", fail)
    monkeypatch.setattr(api, "get_streaming_response", stream)
    monkeypatch.setattr(api.companions, "after_turn", lambda *_: pytest.fail("scored"))
    if ws:
        with client.websocket_connect("/ws/chat") as socket:
            socket.send_json({"player_id": msg["player_id"]})
            socket.send_json(msg)
            result = socket.receive_json()
            while result.get("streaming") or "chunk" in result:
                result = socket.receive_json()
            assert result.pop("streaming") is False
    else:
        result = client.post("/chat", json=msg).json()
    assert result["kind"] == "fallback" and not result["response"]
    assert ("北京时间零点后再来" in result["notice"]) == (reason == "trial_budget")
    assert "private" not in str(result)
    assert client.post("/chat-history/socrates/receipt", json=msg).json() == result
    assert all("user_message" not in row and "assistant_message" not in row for row in db.rows.values())


def test_all_portraits_have_local_notices():
    from philoagents.domain.cast import PORTRAITS
    from philoagents.domain.temporary_reply import LINES
    assert set(LINES) == PORTRAITS
    assert len({pause for pause, _ in LINES.values()}) == 12
