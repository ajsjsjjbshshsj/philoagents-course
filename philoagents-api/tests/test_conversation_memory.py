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
