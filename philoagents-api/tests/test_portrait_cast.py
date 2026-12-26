import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from langchain_core.messages import AIMessage
from langgraph.prebuilt import ToolNode

from philoagents.application.conversation_service.workflow.tools import get_tools
from philoagents.application.rag import portrait_knowledge as knowledge
from philoagents.domain.cast import GUESTS, PORTRAITS
from philoagents.domain.philosopher_factory import PhilosopherFactory
from philoagents.domain.prompts import get_philosopher_prompt
from philoagents.infrastructure import chat_history as history


def test_sources_cover_exactly_the_portrait_roster():
    assert len(PORTRAITS) == 12 and PORTRAITS == set(knowledge.NOTES)
    documents = list(knowledge.documents())
    assert len({doc["_id"] for doc in documents}) == len(documents)
    for speaker, notes in knowledge.NOTES.items():
        assert len(notes) >= 4
        for note in notes:
            assert note["source"].startswith("https://")
            assert note in knowledge.search(speaker, note["keywords"])


@pytest.mark.parametrize("speaker", sorted(GUESTS))
def test_personal_card_and_opening(monkeypatch, speaker):
    guest = GUESTS[speaker]
    person = PhilosopherFactory.get_philosopher(speaker)
    assert person.name == guest.name
    assert len(set(guest.replies)) == 4
    rows = []
    db = Mock()
    db.update_one.side_effect = lambda key, update, upsert: rows.append(update["$setOnInsert"])
    monkeypatch.setattr(history, "_collection", lambda: db)
    monkeypatch.setattr(history, "get_turns", lambda *args, **kwargs: rows[-1:])
    for _ in range(2):
        assert history.open_portrait("player", speaker)["assistant_message"] == guest.opening
    assert rows[0]["philosopher_id"] == speaker and db.update_one.call_count == 1
    system = get_philosopher_prompt().format_messages(
        philosopher_name=person.name, guest_name=guest.zh,
        philosopher_style=person.style, philosopher_perspective=person.perspective,
        philosopher_context="匹配的资料", summary="上次的约定", messages=[("human", "你好")],
    )[0].content
    for item in (person.name, guest.zh, guest.style, "【对白】", "匹配的资料", "上次的约定"):
        assert item in system
    assert "古雅典" not in system


def test_injected_speaker_limits_tool_search(monkeypatch):
    from philoagents.application.conversation_service.workflow import tools

    def lookup_source(speaker,query):
        return "white light" if speaker=="newton" and query=="三棱镜" else ""
    monkeypatch.setattr(tools,"context",lookup_source)
    message = AIMessage(content="", tool_calls=[{
        "name": "retrieve_philosopher_context", "args": {"query": "三棱镜"}, "id": "fact-1"
    }])
    lookup = ToolNode(get_tools())
    def run(speaker):
        result = asyncio.run(lookup.ainvoke({"philosopher_id": speaker, "messages": [message]}))
        return result["messages"][0].content
    assert "white light" in run("newton")
    assert "white light" not in run("marx")


def test_seed_is_idempotent_and_does_not_touch_other_records(monkeypatch):
    records = {"unrelated": {"keep": True}}
    def upsert(key, update, upsert):
        assert upsert
        records[key["_id"]] = update["$set"]
    def find(query, projection):
        return [
            {"_id": key, **row} for key, row in records.items()
            if row.get("model") == query["model"] and row.get("embedding")
        ]
    collection = SimpleNamespace(create_index=lambda field: None, update_one=upsert, find=find)
    vector = SimpleNamespace(tolist=lambda: [1.0, 0.0])
    monkeypatch.setattr(knowledge, "encoder", lambda: SimpleNamespace(
        encode=lambda rows, **kwargs: [vector for _ in rows]
    ))
    assert knowledge.seed(collection) == len(records) - 1
    assert knowledge.seed(collection) == 0
    first = next(knowledge.documents())
    records[first["_id"]]["text"] = "stale"
    assert knowledge.seed(collection) == 1
    assert records[first["_id"]]["text"] == first["text"]
    assert records["unrelated"] == {"keep": True}


def test_semantic_lookup_is_speaker_scoped(monkeypatch):
    import numpy as np
    key = knowledge.NOTES["keynes"][1]["keywords"]
    monkeypatch.setattr(knowledge, "_vectors", {("keynes", key): [1.0, 0.0]})
    monkeypatch.setattr(knowledge, "encoder", lambda: SimpleNamespace(
        encode=lambda *args, **kwargs: np.array([1.0, 0.0])
    ))
    assert "削减消费" in knowledge.context("keynes", "所有人都把钱包锁上")
    assert not knowledge.context("confucius", "所有人都把钱包锁上")


def test_portrait_misses_do_not_fall_back_to_another_corpus(monkeypatch):
    from philoagents.application.conversation_service.workflow import tools
    atlas = Mock()
    monkeypatch.setattr(tools, "_atlas", atlas)
    monkeypatch.setattr(tools, "context", lambda *args: "")
    output = tools.retrieve_philosopher_context.invoke({
        "state": {"philosopher_id": "turing"}, "query": "图灵生平"
    })
    assert "没有匹配" in output
    atlas.assert_not_called()
