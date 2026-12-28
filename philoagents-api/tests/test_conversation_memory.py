"""Real LangGraph checkpoints and routing with deterministic generation."""
import asyncio
from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from langgraph.checkpoint.memory import InMemorySaver

from philoagents.config import settings
from philoagents.infrastructure.chat_history import OPENING


@pytest.mark.parametrize("threshold", [30, 12])
def test_ten_turns_and_isolation(monkeypatch, threshold):
    with patch("philoagents.application.conversation_service.workflow.nodes.get_tools", return_value=[]):
        from philoagents.application.conversation_service import generate_response as service
        from philoagents.application.conversation_service.workflow import nodes
        graph = service.create_workflow_graph().compile(checkpointer=InMemorySaver())

    monkeypatch.setattr(settings, "TOTAL_MESSAGES_SUMMARY_TRIGGER", threshold)
    monkeypatch.setattr(service, "_graph", graph)
    seen = []

    def reply(inputs):
        seen.append(inputs)
        return AIMessage(content="慢着。\n<thinking>")

    def summarize(inputs):
        return AIMessage(content=inputs["summary"] + " ".join(
            msg.content for msg in inputs["messages"] if msg.type == "human"
        ))

    monkeypatch.setattr(nodes, "get_philosopher_response_chain", lambda: RunnableLambda(reply))
    monkeypatch.setattr(nodes, "get_conversation_summary_chain", lambda _: RunnableLambda(summarize))

    async def send(player, npc, text):
        return await service.get_response(
            text, npc.lower(), npc, "", "", "", player_id=player
        )

    async def exercise():
        for i in range(1, 11):
            body, state = await send("a", "Socrates", "游戏开发" if i == 1 else f"消息{i}")
            assert body == "慢着。" and state["emotion"] == "thinking"
            assert state["turn_index"] == i
            messages = seen[-1]["messages"]
            assert "游戏开发" in seen[-1]["summary"] + "".join(m.content for m in messages)
            assert all("<thinking>" not in m.content for m in state["messages"])
            assert sum(OPENING in m.content for m in messages) <= 1
            if i == 1:
                assert messages[0].content == f"【对白】{OPENING}\n<questioning>"
                assert state["messages"][0].content == OPENING
            if i == 2:
                assert messages[-2].content == "【对白】慢着。\n<thinking>"
        assert bool(state.get("summary")) == (threshold == 12)
        for player, npc in [("b", "Socrates"), ("a", "Plato")]:
            await send(player, npc, "你好")
            assert not seen[-1]["summary"]
            assert all("游戏开发" not in m.content for m in seen[-1]["messages"])

    asyncio.run(exercise())


@pytest.mark.parametrize("streaming", [False, True])
def test_failed_turn_never_enters_memory_or_retry(monkeypatch, streaming):
    with patch("philoagents.application.conversation_service.workflow.nodes.get_tools", return_value=[]):
        from philoagents.application.conversation_service import generate_response as service
        from philoagents.application.conversation_service.workflow import nodes
        graph = service.create_workflow_graph().compile(checkpointer=InMemorySaver())

    monkeypatch.setattr(service, "_graph", graph)
    monkeypatch.setattr(nodes, "context", lambda *_: "")
    seen = []
    outcomes = iter(["你好。", RuntimeError("error"), TimeoutError(), "", RuntimeError("budget"), "再谈。"])

    def reply(inputs):
        seen.append([m.content for m in inputs["messages"] if m.type == "human"])
        result = next(outcomes)
        if isinstance(result, Exception):
            raise result
        return AIMessage(content=result)

    monkeypatch.setattr(nodes, "get_philosopher_response_chain", lambda: RunnableLambda(reply))

    async def send(text):
        args = (text, "socrates", "Socrates", "", "", "")
        if streaming:
            return "".join([s async for s in service.get_streaming_response(*args)])
        return (await service.get_response(*args))[0]

    async def exercise():
        config = service._thread_config("local:socrates")
        assert await send("开头") == "你好。"
        before = await graph.aget_state(config)
        for text in ["异常", "超时", "空回复", "再问一次"]:
            with pytest.raises(RuntimeError):
                await send(text)
            assert (await graph.aget_state(config)).values == before.values
        assert await send("再问一次") == "再谈。"
        assert seen[-1] == ["开头", "再问一次"]
        final = (await graph.aget_state(config)).values
        assert final["turn_index"] == 2
        assert [m.content for m in final["messages"] if m.type == "human"] == seen[-1]

    asyncio.run(exercise())


def test_failed_legacy_checkpoint_and_cancelled_generation(monkeypatch):
    from langchain_core.messages import HumanMessage

    with patch("philoagents.application.conversation_service.workflow.nodes.get_tools", return_value=[]):
        from philoagents.application.conversation_service import generate_response as service
        from philoagents.application.conversation_service.workflow import nodes
        graph = service.create_workflow_graph().compile(checkpointer=InMemorySaver())

    monkeypatch.setattr(service, "_graph", graph)
    monkeypatch.setattr(nodes, "context", lambda *_: "")
    started = asyncio.Event()
    seen = []

    async def reply(inputs):
        seen.append([m.content for m in inputs["messages"] if m.type == "human"])
        if seen[-1][-1] == "取消":
            started.set()
            await asyncio.Event().wait()
        return AIMessage(content="有道理。")

    monkeypatch.setattr(nodes, "get_philosopher_response_chain", lambda: RunnableLambda(reply))

    async def exercise():
        config = service._thread_config("local:plato")
        args = ("plato", "Plato", "", "", "")
        await service.get_response("开头", *args)
        await graph.aupdate_state(
            config, {"messages": [HumanMessage(content="旧版未回复")]},
            as_node="summarize_conversation_node",
        )
        before = await graph.aget_state(config)
        task = asyncio.create_task(service.get_response("取消", *args))
        await asyncio.wait_for(started.wait(), timeout=5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert (await graph.aget_state(config)).values == before.values
        await service.get_response("继续", *args)
        assert seen[-1] == ["开头", "继续"]
        final = (await graph.aget_state(config)).values
        assert [m.content for m in final["messages"] if m.type == "human"] == seen[-1]
        assert final["turn_index"] == 2

    asyncio.run(exercise())
