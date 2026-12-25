import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from philoagents.infrastructure import chat_history as history


def test_open_once_and_resume(monkeypatch):
    rows = []
    db = Mock()
    db.update_one.side_effect = lambda key, update, upsert: rows.append(update["$setOnInsert"])
    monkeypatch.setattr(history, "_collection", lambda: db)
    monkeypatch.setattr(history, "get_turns", lambda *args, **kwargs: rows[-1:])
    opening = history.open_socrates("p")
    assert opening["assistant_message"] == history.OPENING
    assert opening["turn_index"] == 0 and opening["emotion"] == "questioning"
    assert history.open_socrates("p") == opening
    rows.append({"assistant_message": "上次的话"})
    assert history.open_socrates("p") == rows[-1]
    db.update_one.assert_called_once()


def test_first_model_request_only():
    with patch("philoagents.application.conversation_service.workflow.nodes.get_tools", return_value=[]):
        from philoagents.application.conversation_service.generate_response import _turn_input
    graph = AsyncMock()
    graph.aget_state.return_value = SimpleNamespace(values={})
    first = asyncio.run(_turn_input(graph, {}, "socrates", "先歇一歇"))
    assert [m.type for m in first["messages"]] == ["ai", "human"]
    assert first["messages"][0].content == history.OPENING
    graph.aget_state.return_value = SimpleNamespace(values=first)
    assert len(asyncio.run(_turn_input(graph, {}, "socrates", "再说"))["messages"]) == 1
    assert len(asyncio.run(_turn_input(graph, {}, "plato", "早"))["messages"]) == 1
