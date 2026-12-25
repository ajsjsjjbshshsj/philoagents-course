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
