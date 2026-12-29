import asyncio
from unittest.mock import AsyncMock, Mock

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
    ("von-neumann", "混合策略怎么选？", "最优的选择是等概率出招。",
     "最优比例并不总是各半。"),
    ("von-neumann", "零和博弈中为什么要随机？", "唯有随机化才构成均衡。",
     "比如配硬币时，等概率混合可以保住博弈值。"),
    ("socrates", "神谕是什么？", "神谕命令我承认无知。", "我后来才明白，不知道就是不知道。"),
    ("marx", "剩余价值的出处？", "你说的是哪件事？请告诉我细节。", "《资本论》讲的是剩余劳动。"),
    ("hegel", "主奴关系是什么？", "这种承认是单_side向的。", "这种承认是单向的。"),
    ("marx", "剩余价值如何产生？", "编者指出来自劳动。", "我在《资本论》里分析了剩余劳动。"),
    ("plato", "洞穴寓言", "记述者苏格拉底", "我让苏格拉底讲述这个比喻。"),
    ("keynes", "有效需求", "劳动边际效用", "劳动的边际负效用"),
    ("von-neumann", "无鞍点的零和博弈如何选择？", "任何固定出招都会被对手利用。",
     "不存在纯策略均衡，但行方可以固定出招保住博弈值。"),
    ("von-neumann", "无鞍点时如何混合策略？", "采用混合策略能锁定期望收益下限。",
     "最优混合策略能保证博弈值。"),
    ("von-neumann", "混合策略都可以吗？", "随意混合策略能保证博弈值。",
     "任意混合策略不能保证博弈值。"),
    ("von-neumann", "零和游戏一定要随机吗？", "无鞍点时双方都必须随机化。",
     "并非双方都必须随机化。"),
    ("turing", "模仿游戏如何代替机器能否思考？请说明出处。", "机器骗过询问者的频率与人无异。",
     "原游戏一男一女，机器代替男方后，比较询问者的误判率。见《计算机器与智能》。"),
    ("newton", "棱镜如何分开白光？请说明出处。", "双棱镜二次折射时色彩变化更显著。",
     "在《光学》的双棱镜实验，两平行棱镜同向折射，倾斜纸面上颜色更明显。"),
    ("newton", "用棱镜检验单色光，请说明出处。", "白光再折射仍保持原色。",
     "《光学》先分离近似单色光，再折射仍保持原色。"),
])
def test_known_failures_and_qualified_answers(speaker, question, wrong, valid):
    from philoagents.domain.readings import UnsupportedAnswer, check_reading

    with pytest.raises(UnsupportedAnswer):
        check_reading(speaker, question, wrong)
    check_reading(speaker, question, valid)
    check_reading(speaker, "最近怎么样？", wrong)


def test_no_saddle_point_does_not_require_both_players_to_randomize():
    matrix = [(0, 0), (1, -1), (-1, 1)]
    assert max(map(min, matrix)) == 0 < min(map(max, zip(*matrix)))
    assert min(matrix[0]) == max(sum(row) / 2 for row in matrix) == 0
    note = reading_for("von-neumann", "没有鞍点时呢？")
    assert "一方仍可能有最优纯策略" in note.summary


def test_rejected_model_tokens_never_reach_the_wire_or_checkpoint(monkeypatch):
    from langchain_core.language_models.fake_chat_models import FakeListChatModel
    from langgraph.checkpoint.memory import InMemorySaver
    from philoagents.application.conversation_service import generate_response as service
    from philoagents.application.conversation_service.workflow import chains
    from philoagents.domain.temporary_reply import failure_reason

    model = FakeListChatModel(responses=[
        "【对白】等概率混合保证最优。<calm>",
        "【对白】只有混合才行。<thinking>",
        "【对白】均匀混合保证最优。<calm>",
        "【对白】概率取决于收益。<thinking>",
    ])
    monkeypatch.setattr(nodes, "context", lambda *_: "")
    monkeypatch.setattr(nodes, "get_philosopher_response_chain",
                        lambda **kwargs: chains.get_philosopher_prompt() | model)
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
        with collect("von-neumann") as evidence:
            assert [chunk async for chunk in service.get_streaming_response(*args)] == ["概率取决于收益。"]
            assert evidence.model_calls == 2
            assert [(a["phase"], a["status"]) for a in evidence.attempts] == [
                ("initial", "rejected"), ("revision", "returned")
            ]
            assert len(evidence.sources) == 1
        result = (await graph.aget_state(config)).values
        assert "均匀混合" not in str(result) and "等概率混合" not in str(result)
        assert result["turn_index"] == 1 and result["emotion"] == "thinking"
        assert len([m for m in result["messages"] if m.type == "human"]) == 1

    asyncio.run(exercise())


@pytest.mark.parametrize("revision", [False, True])
def test_bounded_model_wait_and_stage(monkeypatch, revision):
    chain = AsyncMock()

    async def stall(*args):
        if revision and chain.ainvoke.await_count == 1:
            return AIMessage(content="任何固定出招都会被对手利用。<calm>")
        await asyncio.sleep(3)
        pytest.fail("timeout did not cancel the model")

    chain.ainvoke.side_effect = stall
    monkeypatch.setattr(nodes, "get_philosopher_response_chain", lambda **kwargs: chain)
    monkeypatch.setattr(nodes, "context", lambda *_: "")
    monkeypatch.setattr(nodes, "FIRST_REPLY_SECONDS", .02)
    monkeypatch.setattr(nodes, "FOLLOWUP_SECONDS", .02)
    state = dict(philosopher_id="von-neumann", philosopher_name="John von Neumann",
                 philosopher_context="", philosopher_style="", philosopher_perspective="",
                 messages=[HumanMessage(content="无鞍点时如何选择混合策略？")])
    with collect("von-neumann") as evidence, pytest.raises(TimeoutError):
        asyncio.run(nodes.conversation_node(state, {}))
    assert evidence.model_calls == chain.ainvoke.await_count == 1 + revision
    assert evidence.attempts[-1]["phase"] == ("revision" if revision else "initial")
    assert evidence.attempts[-1]["status"] == "timeout"
    assert "固定出招" not in str(evidence.timing())


def test_tool_followup_cannot_start_another_model_call(monkeypatch):
    from philoagents.domain.readings import UnsupportedAnswer

    chain = AsyncMock()
    chain.ainvoke.return_value = AIMessage(content="等概率混合保证最优。<calm>")
    monkeypatch.setattr(nodes, "get_philosopher_response_chain", lambda **kwargs: chain)
    state = dict(philosopher_id="von-neumann", philosopher_name="John von Neumann",
                 philosopher_context="", philosopher_style="", philosopher_perspective="",
                 messages=[HumanMessage(content="混合策略怎么选？"),
                           ToolMessage(content="Other evidence", tool_call_id="more")])
    with pytest.raises(UnsupportedAnswer):
        asyncio.run(nodes.conversation_node(state, {}))
    chain.ainvoke.assert_awaited_once()


def test_sourced_question_drops_opening_but_followup_keeps_context(monkeypatch):
    from philoagents.application.conversation_service.workflow import chains

    from langchain_core.runnables import RunnableLambda
    model = AsyncMock()
    model.ainvoke.return_value = AIMessage(
        content='{"status":"answered","source":1,"quote":"English passage","reply":"《资本论》讨论剩余劳动。"}')
    factory = Mock()
    factory.bind.return_value = RunnableLambda(model.ainvoke)
    monkeypatch.setattr(chains, "get_chat_model", lambda: factory)
    monkeypatch.setattr(nodes, "context", lambda *_: "Reference\nEnglish passage")
    opening = AIMessage(content="无关的开场白")
    question = HumanMessage(content="资本家怎样获得剩余价值？请说明依据的作品。")
    state = dict(philosopher_id="marx", philosopher_name="Karl Marx", philosopher_context="",
                 philosopher_style="直率", philosopher_perspective="劳动", summary="旧摘要",
                 messages=[opening, question])
    private = Mock(return_value=[])
    monkeypatch.setattr(nodes.companions, "directives", private)
    config = {"configurable": {"companion_id": "private"}}
    asyncio.run(nodes.conversation_node(state, config))
    factory.bind.assert_called_once_with(temperature=0.1, response_format={"type": "json_object"})
    prompt = model.ainvoke.call_args.args[0].to_string()
    assert "无关的开场白" not in prompt and "旧摘要" not in prompt
    assert "剩余劳动" in prompt and "English passage" in prompt and question.content in prompt
    assert state["messages"] == [opening, question] and state["summary"] == "旧摘要"
    private.assert_not_called()
    state["messages"].extend([AIMessage(content="前一个回复"), HumanMessage(content="刚才这句的出处呢？")])
    asyncio.run(nodes.conversation_node(state, config))
    assert "前一个回复" in model.ainvoke.call_args.args[0].to_string()
    private.assert_called_once()
