"""A first-turn reflection needs no quotation. A request for a source still does."""
import asyncio
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from philoagents.application.conversation_service.turn_evidence import collect
from philoagents.application.conversation_service.workflow import nodes
from philoagents.application.rag.english import with_requested_original
from philoagents.domain.cast import PORTRAITS
from philoagents.domain.dialogue_style import research_question, value_example
from philoagents.domain.temporary_reply import InsufficientEvidence


@pytest.mark.parametrize("question", [
    "你觉得什么是勇气？", "什么是勇气？", "勇气是什么？", "什么是正义？", "什么是爱？",
    "你认为，什么是真正的幸福？", "在你看来，自由是什么？", "换个话题，什么是友谊？",
    "你觉得什么是勇气？能举个例子吗？", "什么是值得过的人生？",
    "人活着的意义是什么？", "What is courage?", "What is justice to you?",
    "换个问题，什么是成长？", "你怎么看待幸福？", "你心中人生的价值是什么？",
])
def test_open_ideas_are_not_research_requests(question):
    assert not research_question(question)


@pytest.mark.parametrize("question", [
    "请给出勇气的出处。", "你觉得什么是勇气？请提供来源。", "什么是勇气？请引用原文。",
    "《理想国》里什么是正义？", "亚里士多德认为什么是勇气？", "什么是有效需求？",
    "什么是剩余价值？", "什么是三段论？", "什么是万有引力？", "What is courage? Cite the source.",
])
def test_facts_and_attribution_stay_in_research(question):
    assert research_question(question)


@pytest.mark.parametrize("text, expected", [
    ("如果明知会输还不肯退，算勇敢还是逞强？", True),
    ("假如一个人一直不肯松手，这算坚持还是执念？", True),
    ("如果按《理想国》来看，算勇敢还是逞强？", False),
    ("如果根据原文来判断，算勇敢还是逞强？", False),
    ("如果我上次说的情况发生了，算勇敢还是逞强？", False),
    ("如果输赢已定，算勇敢还是逞强？注明出处。", False),
])
def test_value_example_requires_prior_reflection(text, expected):
    assert value_example(text, "你认为勇气是什么？") is expected
    assert not value_example(text, "什么是剩余价值？")


def test_only_display_explicitly_requested_curated_text():
    question = "《论语·为政》2.15 里，学与思是什么关系？请给出原文和出处。"
    original = "学而不思则罔，思而不学则殆。"
    passage = "《论语·为政》 — 2.15（原文节选）\n" + original
    body = "学和思不可偏废。"
    answer = with_requested_original(question, passage, body)
    assert answer == f"「{original}」{body}"
    assert with_requested_original(question, passage, answer) == answer
    assert with_requested_original(question, passage + "无关内容", body) == body
    assert with_requested_original(question, passage.replace("2.15", "2.17"), body) == body
    assert with_requested_original("学与思有什么关系？", passage, body) == body
    assert with_requested_original("学与思有什么关系？不用原文。", passage, body) == body


def state_for(speaker, messages):
    return dict(philosopher_id=speaker, philosopher_name="Socrates" if speaker == "socrates" else speaker,
                philosopher_style="", philosopher_perspective="", philosopher_context="",
                messages=messages)


@pytest.mark.parametrize("speaker", sorted(PORTRAITS))
@pytest.mark.parametrize("first", [True, False])
def test_reflection_is_single_call_without_search_or_unverified_sources(monkeypatch, speaker, first):
    messages = [] if first else [HumanMessage(content="我在犹豫要不要辞职。"), AIMessage(content="说说看。")]
    messages.append(HumanMessage(content="你觉得什么是勇气？"))
    answer = AsyncMock()
    answer.ainvoke.return_value = AIMessage(content="【对白】害怕的时候还有得选。<thinking>")
    monkeypatch.setattr(nodes, "get_philosopher_response_chain", lambda **opts: answer)
    monkeypatch.setattr(nodes, "can_expand", lambda *_: True)
    monkeypatch.setattr(nodes.companions, "directives", lambda *_: [])
    for name in ("prefetch", "context", "direct_context", "_plan"):
        monkeypatch.setattr(nodes, name, lambda *a, **kw: pytest.fail("unexpected search"))
    with collect(speaker) as evidence:
        result = asyncio.run(nodes.conversation_node(state_for(speaker, messages),
                             {"configurable": {"companion_id": "guest"}}))
    assert result["messages"].content == "害怕的时候还有得选。"
    assert result["emotion"] == "thinking"
    assert evidence.model_calls == 1 and not evidence.sources and not evidence.decision
    inputs, cfg = answer.ainvoke.call_args.args
    assert cfg["metadata"]["live_dialogue"]
    assert any("不编亲身经历" in d.content for d in inputs["turn_directive"])
    assert not inputs["philosopher_context"] and "辞职" not in str(inputs["messages"])


def test_value_example_keeps_the_question_and_answer_when_retrieval_is_empty(monkeypatch):
    messages = [HumanMessage(content="你觉得什么是勇气？"), AIMessage(content="看他害怕时做什么。"),
                HumanMessage(content="如果明知会输还不肯退，算勇敢还是逞强？")]
    chain = AsyncMock()
    chain.ainvoke.return_value = AIMessage(content="【对白】得看他为什么不退。<thinking>")
    monkeypatch.setattr(nodes, "get_philosopher_response_chain", lambda **kw: chain)
    monkeypatch.setattr(nodes.companions, "directives", lambda *_: [])
    monkeypatch.setattr(nodes, "context", lambda *_: pytest.fail("unexpected search"))
    with collect("socrates") as evidence:
        asyncio.run(nodes.conversation_node(state_for("socrates", messages),
                    {"configurable": {"companion_id": "guest"}}))
    assert evidence.model_calls == 1 and not evidence.sources
    inputs = chain.ainvoke.call_args.args[0]
    assert any("改变你判断的条件" in d.content for d in inputs["turn_directive"])
    sent = inputs["messages"]
    assert [m.content for m in sent if isinstance(m, HumanMessage)] == [messages[0].content, messages[2].content]


def test_explicit_source_followup_is_not_recast_as_opinion(monkeypatch):
    messages = [HumanMessage(content="什么是勇气？"), AIMessage(content="害怕也可以做出选择。"),
                HumanMessage(content="你刚才那句请提供来源。")]
    monkeypatch.setattr(nodes, "context", lambda *_: "")
    monkeypatch.setattr(nodes, "can_expand", lambda *_: True)
    monkeypatch.setattr(nodes, "get_philosopher_response_chain",
                        lambda **kw: pytest.fail("no sources available"))
    with collect("socrates") as evidence, pytest.raises(InsufficientEvidence):
        asyncio.run(nodes.conversation_node(state_for("socrates", messages), {}))
    assert not evidence.model_calls and evidence.decision["reason"] == "no_candidates"
