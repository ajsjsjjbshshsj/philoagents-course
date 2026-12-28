import asyncio
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from philoagents.application.conversation_service.turn_evidence import collect
from philoagents.application.conversation_service.workflow import nodes
from philoagents.application.rag import english
from philoagents.domain.readings import READINGS, reading_for
from philoagents.domain.dialogue_style import brevity


@pytest.mark.parametrize("speaker,query,condition", [
    ("socrates", "神谕与自知", "柏拉图"),
    ("plato", "洞穴里那些影子", "幼年"),
    ("aristotle", "勇气和恐惧有怎样的关系？", "信心"),
    ("confucius", "政令能让人知耻吗？", "齐之以礼"),
    ("newton", "怎么用棱镜研究白光的颜色？", "单色光"),
    ("hegel", "相互承认和自由", "片面"),
    ("marx", "必要劳动的含义？", "劳动力价值"),
    ("nietzsche", "如何理解永恒回归？", "假设"),
    ("turing", "图灵测试能证明有意识么？", "误判"),
    ("von-neumann", "Can zero-sum games have pure equilibria?", "鞍点"),
    ("kant", "普遍法则可有例外？", "许诺"),
    ("keynes", "充分就业会自动实现吗？", "需求不足"),
])
def test_topic_scope_and_qualifications(speaker, query, condition):
    note = reading_for(speaker, query)
    assert condition in note.summary
    assert note.url.startswith("https://")
    for other in READINGS.keys() - {speaker}:
        assert reading_for(other, query) is None
    assert reading_for(speaker, "我今天心情不好，能聊聊吗？") is None


def test_evidence_is_public_and_scoped():
    with collect("newton") as evidence:
        evidence.add_reading("plato", READINGS["plato"])
        evidence.add_reading("newton", READINGS["kant"])
        assert not evidence.sources
        for url in ["https://classics.mit.edu.fake.org/a", "https://classics.mit.edu/a?q=private",
                    "file:///private", "javascript:alert(0)"]:
            evidence.add({"source": url, "philosopher_id": "newton"}, "Book")
        assert evidence.sources == [{"reference": "Book"}]
    assert "解读" in english.reference(dict(title="Test", section="Two",
                                          source="https://plato.stanford.edu/entries/test/"))
    assert "条件" in brevity("能讲清楚出处吗？")


def test_followup_lookup_keeps_first_evidence_until_final_response(monkeypatch):
    chain = AsyncMock()
    request = AIMessage(content="", tool_calls=[dict(name="search", args={}, id="more")])
    chain.ainvoke.side_effect = [request, AIMessage(content="有鞍点时可以用纯策略。<calm>"),
                                 AIMessage(content="你好。<calm>")]
    monkeypatch.setattr(nodes, "get_philosopher_response_chain", lambda **kwargs: chain)
    row = dict(philosopher_id="von-neumann", title="Book", section="A", text="Matching pennies")
    monkeypatch.setattr(english, "search", lambda _, query: [(row, .9)] if "混合策略" in query else [])
    state = dict(philosopher_id="von-neumann", philosopher_name="John von Neumann",
                 philosopher_context="", philosopher_style="", philosopher_perspective="",
                 messages=[HumanMessage(content="混合策略是唯一选择吗？")])
    with collect("von-neumann") as evidence:
        first = asyncio.run(nodes.conversation_node(state, {}))
        assert len(evidence.sources) == 2
        assert "纯策略均衡" in evidence.sources[0]["summary"]
        assert "Matching pennies" not in str(evidence.sources)
        state["initial_lookup"] = first["initial_lookup"]
        state["messages"].extend([request, ToolMessage(content="Other evidence", tool_call_id="more")])
        second = asyncio.run(nodes.conversation_node(state, {}))
        payload = chain.ainvoke.call_args.args[0]
        assert "鞍点" in payload["philosopher_context"]
        assert "Matching pennies" in payload["philosopher_context"]
        assert payload["messages"][-1].content == "Other evidence"
        assert second["initial_lookup"] == ""
    with collect("von-neumann") as fresh:
        state["initial_lookup"] = second["initial_lookup"]
        state["messages"].extend([second["messages"], HumanMessage(content="你好")])
        asyncio.run(nodes.conversation_node(state, {}))
        payload = chain.ainvoke.call_args.args[0]
        assert payload["philosopher_context"] == ""
        assert "Other evidence" not in str(payload["messages"])
        assert not fresh.sources


@pytest.mark.parametrize("speaker,question,wrong,valid", [
    ("von-neumann", "何时采用混合策略？", "等概率混合能保证最优收益。",
     "按收益选择概率，等概率混合不一定最优。"),
    ("von-neumann", "零和博弈中为什么要随机？", "唯有随机化才构成均衡。",
     "比如配硬币时，等概率混合可以保住博弈值。"),
    ("socrates", "神谕是什么？", "神谕命令我承认无知。", "我后来才明白，不知道就是不知道。"),
    ("marx", "剩余价值的出处？", "你说的是哪件事？请告诉我细节。", "《资本论》讲的是剩余劳动。"),
    ("hegel", "主奴关系是什么？", "这种承认是单_side向的。", "这种承认是单向的。"),
])
def test_known_failures_and_qualified_answers(speaker, question, wrong, valid):
    from philoagents.domain.readings import UnsupportedAnswer, check_reading

    with pytest.raises(UnsupportedAnswer):
        check_reading(speaker, question, wrong)
    check_reading(speaker, question, valid)
    check_reading(speaker, "最近怎么样？", wrong)


def test_rejected_model_tokens_never_reach_the_wire_or_checkpoint(monkeypatch):
    from langchain_core.language_models.fake_chat_models import FakeListChatModel
    from langgraph.checkpoint.memory import InMemorySaver
    from philoagents.application.conversation_service import generate_response as service
    from philoagents.application.conversation_service.workflow import chains
    from philoagents.domain.temporary_reply import failure_reason

    model = FakeListChatModel(responses=[
        "【对白】等概率混合保证最优。<calm>",
        "【对白】概率取决于收益。<thinking>",
    ])
    monkeypatch.setattr(nodes, "context", lambda *_: "")
    monkeypatch.setattr(nodes, "get_philosopher_response_chain",
                        lambda: chains.get_philosopher_prompt() | model)
    graph = service.create_workflow_graph().compile(checkpointer=InMemorySaver())
    monkeypatch.setattr(service, "_graph", graph)

    async def exercise():
        args = ("混合策略怎么选？", "von-neumann", "John von Neumann", "", "", "")
        config = service._thread_config("local:von-neumann")
        received = []
        with pytest.raises(RuntimeError) as error:
            async for chunk in service.get_streaming_response(*args):
                received.append(chunk)
        assert failure_reason(error.value) == "unconfirmed_source"
        assert not received and not (await graph.aget_state(config)).values
        assert [chunk async for chunk in service.get_streaming_response(*args)] == ["概率取决于收益。"]
        result = (await graph.aget_state(config)).values
        assert result["turn_index"] == 1 and result["emotion"] == "thinking"
        assert len([m for m in result["messages"] if m.type == "human"]) == 1

    asyncio.run(exercise())
