import asyncio

import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langgraph.checkpoint.memory import InMemorySaver

from philoagents.application.conversation_service import generate_response as service
from philoagents.application.conversation_service.turn_evidence import collect
from philoagents.application.conversation_service.workflow import chains, nodes
from philoagents.application.rag import english, library
from philoagents.domain.cast import PORTRAITS


def test_catalog_integrity_scope_and_attribution():
    summary = library.status()
    assert summary["works"] >= 35 and summary["passages"] >= 7100
    assert summary["passages"] == summary["vectors"]
    assert english.status()["library"] == summary
    ids = set()
    seen = {}
    for speaker in PORTRAITS:
        for row in library.passages(speaker):
            assert row["philosopher_id"] == speaker
            assert row["_id"] not in ids and len(row["_id"]) == 24
            ids.add(row["_id"])
            seen.setdefault(row["title"], set()).add(speaker)
            if row["title"] == "Meno":
                assert row["recorded"] == (speaker == "socrates")
                assert "Plato" in english.reference(row)
    assert seen["Meno"] == {"socrates", "plato"}
    assert seen["Philosophy of Right"] == {"hegel"}
    assert seen["Opticks"] == {"newton"}
    assert set().union(*seen.values()) == set(PORTRAITS)


def test_primary_text_sections_beyond_original_sampling():
    pages = {p["page"] for p in library.passages("hegel") if "page" in p}
    assert {10, 20, 21, 154, 194, 272} <= pages
    assert max(pages) == 272
    assert len({p["title"] for p in library.passages("newton")}) >= 2


def test_fusion_rejects_title_only_deduplicates_and_preserves_dense_fallback():
    def row(title, text):
        return dict(title=title, text=text)

    dense = [(row("Essay", "Water supplies"), 0.8)]
    hit = row("Treatise", "colour of the copper mirrors")
    index = library.Lexicon([
        *[r for r, _ in dense], hit, row("Treatise", "COLOUR of the copper  mirrors"),
        row("Essay", "color copper mirrors copper mirrors"),
    ])
    assert index.retrieve("Treatise | unavailable term", dense) == dense
    assert index.retrieve("Treatise | color mirror copper", dense)[0][0] is hit
    fused = index.retrieve("| copper mirrors", dense)
    assert len(fused) == 3 and dense[0] in fused
    assert index.retrieve(" | lone", []) == []


@pytest.mark.parametrize("question,plan", [
    ("请给出例子的出处。", "Work | private-search-token"),
    ("请给出例子的出处。", "malformed"),
    ("请给出例子的出处。", None),
    # Technical definitions still require evidence even without an explicit source request.
    ("什么是三段论？", "【对白】Work | private-search-token"),
    ("《理想国》中什么是正义？", "【对白】Work | private-search-token"),
])
def test_bounded_search_never_leaks_to_stream_prompt_or_memory(monkeypatch, question, plan):
    searches = []
    planner = FakeListChatModel(responses=[plan or ""])
    answer = FakeListChatModel(responses=[
        '{"status":"answered","source":1,"quote":"a public passage","reply":"试着从两个角度看。"}'
    ])
    if plan is None:
        async def slow(*args):
            raise TimeoutError

        class Timeout:
            ainvoke = slow

        planner = Timeout()
    monkeypatch.setattr(nodes, "get_chat_model", lambda **kw: planner)
    monkeypatch.setattr(nodes, "can_expand", lambda *_: True)

    def lookup(speaker, question, words):
        searches.append(words)
        return "Reference\na public passage"

    def chain(**opts):
        assert opts == {"for_sources": True, "structured": True}
        return chains.get_philosopher_prompt() | answer

    monkeypatch.setattr(nodes, "context", lookup)
    monkeypatch.setattr(nodes, "get_philosopher_response_chain", chain)
    graph = service.create_workflow_graph().compile(checkpointer=InMemorySaver())
    monkeypatch.setattr(service, "_graph", graph)

    async def exercise():
        args = (question, "plato", "Plato", "", "", "")
        with collect("plato") as evidence:
            assert [s async for s in service.get_streaming_response(*args)] == ["试着从两个角度看。"]
            assert evidence.model_calls == 2
            assert [a["phase"] for a in evidence.attempts] == ["search", "answer"]
            assert evidence.attempts[0]["status"] == ("timeout" if plan is None else "returned")
        result = (await graph.aget_state(service._thread_config("local:plato"))).values
        assert "private-search-token" not in str(result)
        assert result["turn_index"] == 1

    asyncio.run(exercise())
    assert searches == [plan if plan and "|" in plan else ""]
