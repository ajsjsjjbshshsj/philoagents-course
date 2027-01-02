"""Test the real LangGraph stream and WebSocket framing without a network."""
import asyncio

from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver

from philoagents.application.conversation_service import generate_response as service
from philoagents.application.conversation_service.workflow import chains, nodes
from philoagents.infrastructure import api


def test_casual_definitions_reach_player_before_generation_ends(monkeypatch):
    acknowledged = asyncio.Event()

    class Model(FakeListChatModel):
        async def _astream(self, *args, **kwargs):
            async for item in super()._astream(*args, **kwargs):
                yield item
                if item.message.content == "，":
                    # A buffer or a client-side typewriter cannot pass this barrier.
                    await asyncio.wait_for(acknowledged.wait(), 1)

    class Socket:
        async def send_json(self, frame):
            if frame.get("chunk"):
                parts.append(frame["chunk"])
                acknowledged.set()

    model = Model(responses=[
        "【对白】是我，苏格拉底。\n<calm>",
        "【对白】爱一个人，也会跟他吵架。\n<laughing>",
        "【对白】拿少一点，未必就是公平。\n<thinking>",
    ])
    graph = service.create_workflow_graph().compile(checkpointer=InMemorySaver())
    monkeypatch.setattr(service, "_graph", graph)
    monkeypatch.setattr(nodes, "get_philosopher_response_chain",
                        lambda *, with_tools=True: chains.get_philosopher_prompt() | model)
    monkeypatch.setattr(nodes, "context", lambda *_: "excerpt")
    monkeypatch.setattr(nodes, "can_expand", lambda *_: True)
    monkeypatch.setattr(nodes.companions, "directives", lambda *_: [])
    parts = []

    async def play():
        for i, question in enumerate(["你好，你是谁？", "你觉得什么是爱情？", "什么是正义？"]):
            acknowledged.clear()
            parts.clear()
            args = dict(messages=question, philosopher_id="socrates", philosopher_name="Socrates",
                        philosopher_style="", philosopher_perspective="", philosopher_context="",
                        companion_id="test")
            meta = {}
            text = await api.stream_answer(Socket(), args, True, meta)
            expected, emotion = model.responses[i].removeprefix("【对白】").split("\n")
            assert len(parts) > 1 and text == "".join(parts) == expected
            assert meta == {"turn_index": i + 1, "emotion": emotion.strip("<>")}
            state = await graph.aget_state(service._thread_config("local:socrates", "test"))
            assert state.values["messages"][-1].content == text

    asyncio.run(play())


def test_tool_followup_keeps_reading_guard(monkeypatch):
    class Answer:
        async def ainvoke(self, inputs, config):
            assert not config.get("metadata", {}).get("live_dialogue")
            return AIMessage(content="【对白】神谕说无人比我智慧。<thinking>")

    monkeypatch.setattr(nodes, "get_philosopher_response_chain", lambda **kw: Answer())
    state = dict(
        philosopher_id="socrates", philosopher_name="Socrates", philosopher_context="",
        philosopher_style="", philosopher_perspective="", messages=[
            HumanMessage(content="神谕与自知"),
            AIMessage(content="", tool_calls=[dict(name="lookup", args={}, id="call")]),
            ToolMessage(content="An excerpt", tool_call_id="call"),
        ],
    )
    result = asyncio.run(nodes.conversation_node(state, {"configurable": {}}))
    assert result["messages"].content == "神谕说无人比我智慧。"
