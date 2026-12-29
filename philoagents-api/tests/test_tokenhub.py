"""Provider, wire, and ledger checks with synthetic SSE data. No real keys."""
import asyncio
import json
import sqlite3
from contextlib import closing

import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage

from philoagents.application.conversation_service.workflow import chains, nodes
from philoagents.domain.emotion import DialogueStream, EmotionStream, public_text
from philoagents.infrastructure import trial_budget as b


@pytest.fixture(autouse=True)
def tokenhub(tmp_path, monkeypatch):
    monkeypatch.setattr(b, "DB", str(tmp_path / "ledger.sqlite"))
    monkeypatch.setattr(b.settings, "QWEN_MODEL", b.FLASH)
    monkeypatch.setattr(b.settings, "QWEN_BASE_URL", b.TOKENHUB)
    monkeypatch.setattr(b.settings, "QWEN_API_KEY", "synthetic")
    b.check_storage()


def request(**options):
    data = dict(messages=[], max_tokens=b.OUTPUT, **b.chat_parameters())
    data.update(data.pop("extra_body"))
    data.update(options)
    return httpx.Request("POST", b.TOKENHUB + "/chat/completions", json=data)


def test_same_daily_ledger_includes_reasoning():
    units = 8 * 20 + 28 * 10
    hold = b.Hold(request())
    hold.buf.extend(json.dumps({"usage": {
        "prompt_tokens": 20, "completion_tokens": 10,
        "completion_tokens_details": {"reasoning_tokens": 7},
    }}).encode())
    hold.finish()
    with closing(sqlite3.connect(b.DB)) as conn:
        assert conn.execute("SELECT used FROM daily").fetchone()[0] == units
    assert b.change(b.day(), b.LIMIT - units)
    assert not b.Hold(request()).accepted
    assert not b.embedding_allowed("BAAI/bge-m3")


@pytest.mark.parametrize("change", [
    {"model": "qwen3.8-flash"}, {"model": "other"}, {"enable_thinking": False},
    {"enable_search": True}, {"reasoning_effort": "high"}, {"max_tokens": 8192},
])
def test_block_unpriced_requests(change):
    with pytest.raises(ValueError):
        b.Hold(request(**change))


def test_endpoint_is_pinned(monkeypatch):
    req = request()
    req.url = httpx.URL(b.DASHSCOPE + "/chat/completions")
    with pytest.raises(ValueError):
        b.Hold(req)
    monkeypatch.setattr(b.settings, "QWEN_BASE_URL", b.DASHSCOPE)
    with pytest.raises(RuntimeError):
        b.check_storage()
    with pytest.raises(ValueError):
        b.chat_parameters()


def test_wire_sse_hides_reasoning(monkeypatch):
    def simulate(req):
        payload = json.loads(req.content)
        assert payload["model"] == "glm-5.3-flash"
        assert "enable_thinking" not in payload
        assert payload["reasoning_effort"] == "low"
        assert payload["stream_options"]["include_usage"]
        assert b.Hold(req).accepted
        chunks = [
            {"role": "assistant", "content": None, "reasoning_content": "【对白】PRIVATE"},
            {"reasoning_content": "PRIVATE"},
            {"content": "【对"}, {"content": "白】我是苏格拉底。", "reasoning_content": "PRIVATE"},
            {"content": "<thi"}, {"content": "nking>"},
        ]
        events = []
        for delta in chunks:
            frame = {"model": b.FLASH, "id": "mock", "object": "chat.completion.chunk",
                     "choices": [{"index": 0, "delta": delta, "finish_reason": None}]}
            events.append("data: " + json.dumps(frame) + "\n\n")
        return httpx.Response(200, headers={"Content-Type": "text/event-stream"},
                              text="".join(events) + "data: [DONE]\n\n")

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.MockTransport(simulate)) as client:
            opts = b.model_options()
            opts["http_async_client"] = client
            monkeypatch.setattr(chains, "model_options", lambda: opts)
            model = chains.get_chat_model()
            dialogue, emotion = DialogueStream(), EmotionStream()
            visible = []
            async for chunk in model.astream("你好，你是谁？"):
                visible.append(emotion.feed(dialogue.feed(public_text(chunk.content))))
            assert "".join(visible) == "我是苏格拉底。"
            assert emotion.finish() == ("", "thinking")
        await b.close_clients()

    asyncio.run(exercise())


def test_private_blocks_absent_from_checkpoint(monkeypatch):
    class Chain:
        async def ainvoke(self, inputs, config):
            return AIMessage(content=[
                {"type": "reasoning", "text": "PRIVATE"},
                {"type": "text", "text": "【对白】我叫苏格拉底。<calm>"},
            ], additional_kwargs={"reasoning_content": "PRIVATE"})

    monkeypatch.setattr(nodes, "get_philosopher_response_chain", lambda **kw: Chain())
    monkeypatch.setattr(nodes, "context", lambda *a, **kw: "")
    state = dict(philosopher_id="socrates", philosopher_name="Socrates", philosopher_context="",
                 philosopher_style="", philosopher_perspective="", summary="",
                 messages=[HumanMessage(content="你好，你是谁？")])
    result = asyncio.run(nodes.conversation_node(state, {"configurable": {}}))
    assert result["messages"].content == "我叫苏格拉底。"
    assert "PRIVATE" not in result["messages"].model_dump_json()


def test_ws_and_history_exclude_private_deltas(monkeypatch):
    import uuid
    from contextlib import asynccontextmanager
    from unittest.mock import AsyncMock, patch

    from fastapi.testclient import TestClient
    from langchain_core.messages import AIMessageChunk

    with patch.object(nodes, "get_tools", return_value=[]):
        from philoagents.application.conversation_service import generate_response as gen
        from philoagents.infrastructure import api, chat_history

    @asynccontextmanager
    async def draft(*args):
        yield None, {"messages": [HumanMessage(content="你好")]}

    async def events(**kwargs):
        yield "messages", (AIMessageChunk(content="【对白】PRIVATE"), {"langgraph_node": "conversation_node"})
        for content in ["", "【对白】你好", [{"type": "reasoning", "text": "PRIVATE"}], "。<calm>"]:
            chunk = AIMessageChunk(content=content, additional_kwargs={"reasoning_content": "PRIVATE"})
            yield "messages", (chunk, {"langgraph_node": "conversation_node", "live_dialogue": True})
        yield "updates", {"conversation_node": {
            "messages": AIMessage(content="你好。"), "turn_index": 1, "emotion": "calm",
        }}

    docs = []
    monkeypatch.setattr(gen, "get_compiled_graph", AsyncMock())
    monkeypatch.setattr(gen, "_draft", draft)
    monkeypatch.setattr(gen.draft_graph, "astream", events)
    monkeypatch.setattr(gen, "_commit", AsyncMock())
    monkeypatch.setattr(b.settings, "SESSION_SECRET", "")
    monkeypatch.setattr(chat_history, "_collection", lambda: type("DB", (), {"insert_one": docs.append})())
    with TestClient(api.app).websocket_connect("/ws/chat") as ws:
        ws.send_json({"player_id": str(uuid.uuid4())})
        ws.send_json({"message": "你好", "philosopher_id": "socrates"})
        frames = [ws.receive_json()]
        while frames[-1].get("streaming") is not False:
            frames.append(ws.receive_json())
    assert [f["chunk"] for f in frames if "chunk" in f] == ["你好", "。"]
    assert frames[-1]["response"] == docs[0]["assistant_message"] == "你好。"
    assert "PRIVATE" not in str((frames, docs))
