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


@pytest.mark.parametrize("model,units", [(b.FLASH, 8 * 20 + 28 * 10), (b.STRONG, 80 * 20 + 280 * 10)])
def test_same_daily_ledger_includes_reasoning(model, units):
    hold = b.Hold(request(model=model))
    hold.buf.extend(json.dumps({"usage": {
        "prompt_tokens": 20, "completion_tokens": 10,
        "completion_tokens_details": {"reasoning_tokens": 7},
    }}).encode())
    hold.finish()
    with closing(sqlite3.connect(b.DB)) as conn:
        assert conn.execute("SELECT used FROM daily").fetchone()[0] == units
    assert b.change(b.day(), b.LIMIT - units)
    assert not b.Hold(request(model=model)).accepted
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
            assert chains.get_chat_model(critical=True).model_name == b.STRONG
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
            assert config["metadata"]["live_dialogue"] is True
            assert "【对白】" in inputs["turn_directive"][-1].content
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


def test_role_examples_use_the_public_dialogue_frame():
    from philoagents.domain.prompts import SOCRATES_CHARACTER_CARD
    from philoagents.domain.emotion import DIALOGUE_START

    examples = [s for s in SOCRATES_CHARACTER_CARD.splitlines() if s.startswith("你：")]
    assert examples and all(s.startswith("你：" + DIALOGUE_START) for s in examples)


def test_debate_verdict_does_not_enable_live_deltas(monkeypatch):
    from philoagents.domain.debate import Debate, using

    match = Debate(None, [("主张", "举个例子"), ("例子", "反例"), ("修正", "边界")], "我以承诺为界")

    class Verdict:
        async def ainvoke(self, inputs, config):
            assert not config.get("metadata", {}).get("live_dialogue")
            assert inputs["closing"] and not inputs["turn_directive"]
            return AIMessage(content='{"reason":0,"counter":0,"scope":4,"reply":"你说清楚了界线。","emotion":"thinking"}')

    monkeypatch.setattr(nodes, "get_philosopher_response_chain", lambda **kw: Verdict())
    monkeypatch.setattr(nodes, "context", lambda *args: "")
    state = dict(philosopher_id="socrates", philosopher_name="Socrates", philosopher_context="",
                 philosopher_style="", philosopher_perspective="", summary="",
                 messages=[HumanMessage(content=match.message)])
    with using(match):
        result = asyncio.run(nodes.conversation_node(state, {}))
    assert result["messages"].content == "你说清楚了界线。"
    assert "scope" not in result["messages"].model_dump_json()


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
        # The query planner runs inside the same graph node as the dialogue model.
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


def test_general_questions_in_an_existing_chat_stream_before_save(monkeypatch):
    from langchain_core.language_models.fake_chat_models import FakeListChatModel
    from langgraph.checkpoint.memory import InMemorySaver
    from philoagents.application.conversation_service import generate_response as gen

    answers = ["我是苏格拉底。", "爱情是偏心。", "正义也约束强者。"]
    model = FakeListChatModel(responses=[f"【对白】{text}<calm>" for text in answers])
    monkeypatch.setattr(nodes, "context", lambda *args: "")
    monkeypatch.setattr(nodes, "can_expand", lambda *args: True)
    monkeypatch.setattr(nodes, "get_philosopher_response_chain",
                        lambda **kw: chains.get_philosopher_prompt() | model)
    graph = gen.create_workflow_graph().compile(checkpointer=InMemorySaver())
    monkeypatch.setattr(gen, "_graph", graph)

    async def exercise():
        for i, question in enumerate(["你好，你是谁？", "你觉得什么是爱情？", "什么是正义？"]):
            chunks = []
            meta = {}
            async for chunk in gen.get_streaming_response(
                question, "socrates", "Socrates", "", "", "", turn_meta=meta,
            ):
                assert "turn_index" not in meta
                chunks.append(chunk)
            assert len(chunks) > 1
            assert "".join(chunks) == answers[i] + "<calm>"
            assert meta == {"turn_index": i + 1, "emotion": "calm"}

    asyncio.run(exercise())


def test_only_debates_switch_to_full_glm(monkeypatch):
    assert b.STRONG == "glm-5.3"
    monkeypatch.setattr(chains, "model_options", lambda: {})
    assert chains.get_philosopher_response_chain(debate_mode=True).last.bound.model_name == b.STRONG
    closing = chains.get_philosopher_response_chain(debate_mode=True, closing=True).last
    assert closing.bound.model_name == b.STRONG
    assert closing.kwargs["response_format"] == {"type": "json_object"}
    assert chains.get_philosopher_response_chain().last.bound.model_name == b.FLASH
    assert chains.get_conversation_summary_chain().last.model_name == b.FLASH
