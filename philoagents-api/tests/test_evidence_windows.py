import asyncio
from unittest.mock import AsyncMock

import numpy as np
import pytest
from langchain_core.messages import AIMessage, HumanMessage

from philoagents.application.conversation_service.turn_evidence import collect
from philoagents.application.conversation_service.workflow import nodes
from philoagents.application.rag import library
from philoagents.domain.temporary_reply import InsufficientEvidence, failure_reason, temporary_reply


def passage(text, position, source="a", section="one"):
    return dict(text=text, title="Observations", source=source, section=section, _position=position)


def test_window_requires_contiguity_same_edition_and_same_section():
    rows = [
        passage("opening", 0),
        passage("enamel reflects light", 1),
        passage("closing", 2),
        passage("later argument", 3, section="two"),
        passage("another edition", 1, source="b"),
    ]
    index = library.Lexicon(rows)
    hits = index.retrieve("| enamel reflects | light", [])
    assert [row for row, _ in hits] == rows[1:2] + rows[:1] + rows[2:3]
    assert 3 not in index.near[2] and not index.near[4]


def test_rerank_same_object_by_focus_not_frequency():
    rows = [passage("needle needle magnetic north", None),
            passage("needle magnetic attraction iron", None)]
    index = library.Lexicon(rows)
    index.matrix = np.array([[0.61], [0.6]])
    assert index.retrieve("| magnetic needle | attraction iron", [], query=np.ones(1))[0][0] is rows[1]
    assert not index.retrieve("| sunflower | pollen", [], query=np.zeros(1))


def test_transcription_short_tokens_and_chapter_numbers():
    terms = set(library._terms("Tsze-kung Ch'iu Yu 7.19", True))
    assert {"zi", "qiu", "yu", "7", "19"} <= terms
    assert "edvac" in set(library._terms("EDVAC", False))
    assert "ca" in set(library._terms("CA CC", False))


def test_source_request_uses_planner_even_with_reviewed_note(monkeypatch):
    state = dict(philosopher_id="plato", philosopher_name="Plato", philosopher_context="",
                 philosopher_style="", philosopher_perspective="",
                 messages=[HumanMessage(content="洞喻与教育有什么联系？请说明出处。")])
    planner = AsyncMock()
    planner.ainvoke.return_value = AIMessage(content="Republic | cave | education")
    monkeypatch.setattr(nodes, "get_chat_model", lambda **kw: planner)
    monkeypatch.setattr(nodes, "can_expand", lambda *_: True)
    answer = AsyncMock()
    answer.ainvoke.return_value = AIMessage(
        content='{"status":"answered","source":1,"quote":"Relevant material","reply":"读一读《理想国》。"}')
    monkeypatch.setattr(nodes, "get_philosopher_response_chain", lambda **kw: answer)
    plans = []

    def context(name, question, plan):
        plans.append(plan)
        return "Reference\nRelevant material"

    monkeypatch.setattr(nodes, "context", context)
    with collect("plato") as evidence:
        asyncio.run(nodes.conversation_node(state, {}))
        assert [a["phase"] for a in evidence.attempts] == ["search", "answer"]
        assert evidence.sources[0]["summary"]
        assert plans == ["Republic | cave | education"]
        facts = answer.ainvoke.call_args.args[0]["philosopher_context"]
        assert "Relevant material" in facts and "核对要点" in facts


@pytest.mark.parametrize("facts,calls", [("", 1), ("unclear passage", 2)])
def test_no_support_stops_before_commit_and_never_displays_unrelated_guide(monkeypatch, facts, calls):
    state = dict(philosopher_id="plato", philosopher_name="Plato", philosopher_context="",
                 philosopher_style="", philosopher_perspective="",
                 messages=[HumanMessage(content="请列出城市交通时刻表的出处。")])
    chain = AsyncMock()
    chain.ainvoke.side_effect = [AIMessage(content="| timetable | bus"),
                                 AIMessage(content='{"status":"insufficient","reply":"先说明背景，仍无法确认。"}')]
    monkeypatch.setattr(nodes, "get_chat_model", lambda **kw: chain)
    monkeypatch.setattr(nodes, "can_expand", lambda *_: True)
    monkeypatch.setattr(nodes, "get_philosopher_response_chain", lambda **kw: chain)
    monkeypatch.setattr(nodes, "context", lambda *_: facts)
    with collect("plato") as evidence:
        with pytest.raises(InsufficientEvidence) as exc:
            asyncio.run(nodes.conversation_node(state, {}))
        assert evidence.model_calls == calls
        assert evidence.decision["reason"] == ("model_declined" if facts else "no_candidates")
        result = temporary_reply("plato", failure_reason(exc.value))
        assert result["reason"] == "insufficient_evidence"
        assert "未保存" in result["notice"] and "导读" not in result["notice"]
