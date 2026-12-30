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


def test_health_reports_only_public_commit(api, monkeypatch):
    monkeypatch.setenv("GAME_REVISION", "invalid value")
    assert "revision" not in api.health()
    monkeypatch.setenv("GAME_REVISION", "a" * 40)
    assert api.health()["revision"] == "a" * 40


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


def test_old_debate_label_cleaned_on_read_only(turns, monkeypatch):
    from datetime import datetime, timezone

    client, msg, db = turns
    key = f"turn:{msg['player_id']}:socrates:{msg['request_id']}"
    row = {"_id": key, "state": "saved", "emotion": "thinking",
           "user_message": "【对对白】原话", "assistant_message": "【对对白】好。",
           "created_at": datetime.now(timezone.utc)}
    db.rows[key] = row
    assert client.post("/chat-history/socrates/receipt", json=msg).json()["response"] == "好。"

    class Cursor:
        def sort(self, *args):
            return self

        def limit(self, *args):
            return [row.copy()]

    monkeypatch.setattr(db, "find", lambda *_: Cursor(), raising=False)
    result = chat_history.open_socrates(msg["player_id"])
    assert result["assistant_message"] == "好。"
    assert result["user_message"] == row["user_message"]
    assert row["assistant_message"] == "【对对白】好。"


def test_debate_links_only_saved_matching_turns(api, turns, monkeypatch):
    from philoagents.domain import debate
    client, msg, db = turns

    async def invoke(**kwargs):
        match = debate.current()
        assert match.message == kwargs["messages"]
        if match.final:
            match.parse_final('{"loss":"我认了","answer":"照顾家人","reason":2,"counter":3,"scope":4,"reply":"我认了。"}')
        return "我认了。", {"emotion": "thinking"}

    monkeypatch.setattr(api, "get_response", invoke)
    previous = None
    for n, line in enumerate(["应该休息", "因为能恢复体力", "照顾家人也是工作", "仅限自己承担代价"], 1):
        msg.update(message=line, request_id=str(uuid.uuid4()), debate={"previous": previous})
        answer = client.post("/chat", json=msg).json()
        assert answer["debate"]["round"] == n
        if n == 4:
            assert answer["debate"]["verdict"] == "persuaded"
        recovered = client.post("/chat-history/socrates/receipt", json=msg).json()
        assert recovered["debate"] == answer["debate"]
        assert client.post("/chat", json=msg).json() == recovered
        assert client.post("/chat", json={**msg, "debate": None}).status_code == 409
        previous = msg["request_id"]
        for override in ({"player_id": str(uuid.uuid4())}, {"philosopher_id": "plato"}):
            body = {**msg, **override, "request_id": str(uuid.uuid4()), "debate": {"previous": previous}}
            assert client.post("/chat", json=body).status_code == 409
    msg.update(request_id=str(uuid.uuid4()), debate={"previous": previous})
    assert client.post("/chat", json=msg).status_code == 409
    assert client.post("/chat", json={**msg, "debate": {"round": 4}}).status_code == 422
    assert len(db.rows) == 4
    assert debate.current() is None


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


@pytest.mark.parametrize("reason", ["exception", "timeout", "empty", "trial_budget", "unconfirmed_source"])
@pytest.mark.parametrize("ws", [True, False])
def test_notice_is_not_a_turn(api, turns, monkeypatch, ws, reason):
    client, msg, db = turns

    async def fail(**kwargs):
        if reason == "unconfirmed_source":
            from philoagents.domain.readings import UnsupportedAnswer
            raise RuntimeError("wrapped") from UnsupportedAnswer()
        if reason == "empty":
            return "", {}
        if reason == "timeout":
            from philoagents.application.conversation_service.turn_evidence import measure
            with measure("lookup") as info:
                info.add({"philosopher_id": "socrates", "text": "private"}, "Apology")
            with measure("model"):
                raise TimeoutError()
        if reason == "exception":
            raise RuntimeError("private upstream details")
        exc = RuntimeError("private upstream details")
        exc.body = {"error": {"code": "trial_budget"}}
        raise RuntimeError("wrapped") from exc

    async def stream(**kwargs):
        if reason not in {"empty", "unconfirmed_source"}:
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
    if reason == "timeout":
        assert result["reason"] == "timeout" and "超时" in result["notice"]
        assert result["sources"] == [{"reference": "Apology"}]
        assert result["timing"]["model_calls"] == 1
        assert result["timing"]["attempts"][0]["status"] == "timeout"
    assert ("编者导读" in result["notice"]) == (reason == "unconfirmed_source")
    assert "private" not in str(result)
    assert client.post("/chat-history/socrates/receipt", json=msg).json() == result
    assert all("user_message" not in row and "assistant_message" not in row for row in db.rows.values())


def test_all_portraits_have_local_notices():
    from philoagents.domain.cast import PORTRAITS
    from philoagents.domain.temporary_reply import LINES
    assert set(LINES) == PORTRAITS
    assert len({pause for pause, _ in LINES.values()}) == 12


@pytest.mark.parametrize("ws", [False, True])
def test_source_labels_belong_to_saved_turn_and_recovery(api, turns, monkeypatch, ws):
    import asyncio

    from philoagents.application.conversation_service.turn_evidence import measure
    from philoagents.application.rag import english

    client, msg, db = turns
    row = dict(_id="a" * 24, philosopher_id="socrates", title="Apology", section="Delphi",
               text="passage text", source="/private/path")
    monkeypatch.setattr(english, "search", lambda *_: [(row, 0.8)])

    async def invoke(**kwargs):
        assert "passage text" in await asyncio.to_thread(english.context, "socrates", "sensitive query")
        with measure("model"):
            return "我还想听听。", {"turn_index": 1}

    async def stream(**kwargs):
        text, _ = await invoke()
        yield text

    monkeypatch.setattr(api, "get_response", invoke)
    monkeypatch.setattr(api, "get_streaming_response", stream)
    if ws:
        with client.websocket_connect("/ws/chat") as socket:
            socket.send_json({"player_id": msg["player_id"]})
            socket.send_json(msg)
            assert socket.receive_json()["streaming"]
            assert socket.receive_json()["chunk"]
            result = socket.receive_json()
    else:
        result = client.post("/chat", json=msg).json()
    import hashlib
    expected = [{"reference": "Apology — Delphi", "passage": "a" * 24,
                 "textSHA256": hashlib.sha256(b"passage text").hexdigest()}]
    assert result["sources"] == expected
    assert result["timing"]["model_calls"] == 1
    assert result["timing"]["lookup_ms"] >= 0
    saved = next(iter(db.rows.values()))
    assert saved["sources"] == expected and saved["timing"] == result["timing"]
    recovered = client.post("/chat-history/socrates/receipt", json=msg).json()
    assert recovered["sources"] == expected and recovered["timing"] == result["timing"]
    for text in ("sensitive query", "passage text", "private/path"):
        assert text not in str(result) + str(saved)


def test_reference_scope_isolated_across_concurrent_turns():
    import asyncio

    from philoagents.application.conversation_service.turn_evidence import collect, measure

    async def run(speaker):
        with collect(speaker) as info:
            await asyncio.sleep(0)
            with measure("lookup") as own:
                assert own is info
                own.add({"philosopher_id": "unrelated"}, "unrelated")
                own.add({"philosopher_id": speaker, "_id": "unsafe/path"}, speaker)
                own.add({"philosopher_id": speaker}, speaker)
            assert info.sources == [{"reference": speaker}]
        with measure("lookup") as end:
            assert end is None

    async def exercise():
        await asyncio.gather(run("plato"), run("socrates"))

    asyncio.run(exercise())
