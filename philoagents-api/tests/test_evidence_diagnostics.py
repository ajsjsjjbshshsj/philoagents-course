import asyncio
import json
from unittest.mock import AsyncMock

import numpy as np
import pytest
from langchain_core.messages import AIMessage, HumanMessage

from philoagents.application.conversation_service.turn_evidence import collect
from philoagents.application.conversation_service.workflow import nodes
from philoagents.application.rag import english, library, reranker
from philoagents.domain.source_checks import EvidenceRejection, check_source_reply, parse_decision
from philoagents.domain.temporary_reply import InsufficientEvidence, failure_reason

FACTS = "Observation — Chapter 3\nChange the direction of the ray under these conditions."
GOOD = dict(status="answered", source=1, quote="the direction of the ray", reply="在这些条件下改变光线方向。")


@pytest.mark.parametrize("raw,code", [
    ("error", "invalid_json"),
    (json.dumps({"status": "insufficient"}), "model_declined"),
    ("[]", "invalid_schema"),
    (json.dumps({**GOOD, "source": 9}), "invalid_source"),
    (json.dumps({**GOOD, "quote": "a plausible invention"}), "span_mismatch"),
    (json.dumps({**GOOD, "reply": "出自第六章。"}), "chapter_conflict"),
    (json.dumps({**GOOD, "reply": "【对白】内容"}), "reply_format"),
])
def test_distinct_redacted_rejection(raw, code):
    with pytest.raises(EvidenceRejection) as exc:
        parse_decision(raw, [FACTS])
    assert exc.value.code == code and failure_reason(exc.value) == "insufficient_evidence"


def test_only_unambiguous_json_and_checked_quotes():
    fence = "\x60\x60\x60json\n" + json.dumps(GOOD) + "\n\x60\x60\x60"
    assert parse_decision(fence, [FACTS])[0] == GOOD["reply"]
    with pytest.raises(EvidenceRejection, match="invalid_json"):
        parse_decision("other answer " + fence, [FACTS])
    with pytest.raises(EvidenceRejection, match="language"):
        check_source_reply("说明理由", "这段中的 passage", FACTS)


def state():
    return dict(philosopher_id="newton", philosopher_name="Newton", philosopher_context="",
                philosopher_style="", philosopher_perspective="",
                messages=[HumanMessage(content="说明如何改变光线的方向。请给出出处。")])


@pytest.mark.parametrize("retry", [True, False])
def test_direct_revision_is_single_checked_and_draft_free(monkeypatch, retry):
    chain = AsyncMock()
    refused = AIMessage(content=json.dumps(dict(status="insufficient", reply="private draft")))
    chain.ainvoke.side_effect = [refused, AIMessage(content=json.dumps(GOOD)) if retry else refused]
    monkeypatch.setattr(nodes, "can_expand", lambda *_: True)
    monkeypatch.setattr(nodes, "prefetch", lambda *_: {})
    monkeypatch.setattr(nodes, "direct_context", lambda *_: FACTS)
    monkeypatch.setattr(nodes, "get_philosopher_response_chain", lambda **kw: chain)
    monkeypatch.setattr(reranker, "logits", lambda *args: [1.7])
    with collect("newton") as evidence:
        if retry:
            result = asyncio.run(nodes.conversation_node(state(), {}))
            assert result["messages"].content == GOOD["reply"]
            assert evidence.decision["status"] == "answered"
        else:
            with pytest.raises(InsufficientEvidence):
                asyncio.run(nodes.conversation_node(state(), {}))
            assert evidence.decision == {"status": "insufficient", "reason": "model_declined"}
        assert evidence.model_calls == 2 and chain.ainvoke.await_count == 2
        assert [x["phase"] for x in evidence.attempts] == ["answer", "revision"]
        assert evidence.attempts[0]["reason"] == "model_declined"
        assert "private draft" not in str(evidence.timing()) + str(chain.ainvoke.call_args)


def test_search_uses_up_revision_slot_and_retains_focus_rejection(monkeypatch):
    chain = AsyncMock()
    chain.ainvoke.return_value = AIMessage(content=json.dumps(GOOD))
    planner = AsyncMock()
    planner.ainvoke.return_value = AIMessage(content="| ray | angle")
    monkeypatch.setattr(nodes, "can_expand", lambda *_: True)
    monkeypatch.setattr(nodes, "prefetch", lambda *_: {})
    monkeypatch.setattr(nodes, "context", lambda *_: FACTS)
    monkeypatch.setattr(nodes, "get_chat_model", lambda **kw: planner)
    monkeypatch.setattr(nodes, "get_philosopher_response_chain", lambda **kw: chain)
    monkeypatch.setattr(reranker, "logits", lambda *args: [-7.0])
    with collect("newton") as evidence:
        with pytest.raises(EvidenceRejection):
            asyncio.run(nodes.conversation_node(state(), {}))
        assert evidence.model_calls == 2 and chain.ainvoke.await_count == 1
        assert evidence.decision == dict(status="insufficient", reason="focus_low",
                                         focus_logit=-7.0, focus_mode="full")


def test_focus_preserves_sentences_and_never_borrows_a_different_argument():
    previous = "This is the surrounding argument. " * 7
    middle = "The direction of the ray depends on the initial conditions. "
    following = "Here another subject begins. " * 12
    proof = {}

    def score(q, docs):
        assert len(docs) == 1
        excerpt, = docs
        assert len(excerpt) <= 480 and excerpt.endswith(".") and not excerpt.startswith("is the")
        assert middle.strip() in excerpt
        return [0.25]

    parse_decision(json.dumps(GOOD), ["Book\n" + previous + middle + following], question="条件", scorer=score, proof=proof)
    assert proof["focus_mode"] == "sentence"


def test_antecedent_survives_when_later_sentences_would_displace_it():
    lead = "A crucial premise " + "a" * 169 + ". "
    middle = "B" * 186 + ". "
    claim = "This establishes the result under the stated assumption. "
    tail = "Another subject " + "c" * 192 + ". "
    proof = {}

    def score(q, docs):
        assert docs == [(lead + middle + claim).strip()]
        return [1.0]

    raw = json.dumps({**GOOD, "quote": "This establishes the result"})
    parse_decision(raw, ["Reference\n" + lead + middle + claim + tail], question="论据", proof=proof, scorer=score)
    assert proof["focus_mode"] == "sentence"


def test_weak_leading_hit_cannot_skip_planner(monkeypatch):
    class Fake:
        def retrieve(self, *args, diagnostics, **kwargs):
            diagnostics.update(best_logit=1.8, lead_logit=-1.7)
            return [({}, 1.0)]
    monkeypatch.setattr(english, "_lexicon", lambda _: Fake())
    with collect("plato") as evidence:
        assert english.direct_context("plato", "依据是什么？", np.ones(1)) == ""
        assert not evidence.sources and not evidence.rerank["direct"]


def test_preview_reuses_only_identical_pairs(monkeypatch):
    calls = []

    def score(q, docs):
        calls.extend((q, d) for d in docs)
        return [-3.] * len(docs)

    monkeypatch.setattr(reranker, "logits", score)
    rows = [dict(title="Work", section="One", text=f"copper {i}") for i in range(10)]
    lex = library.Lexicon(rows)
    lex.matrix = np.ones((len(rows), 1))
    cache, info = {}, {}
    lex.retrieve("", [], question="query", query=np.ones(1), probe=True, score_cache=cache)
    assert len(calls) == 4
    lex.retrieve("| copper |", [], question="query", query=np.ones(1), diagnostics=info, score_cache=cache)
    assert info["reused"] == 4 and len(calls) == 6
    library._score("different", ["copper 0"], cache)
    assert len(calls) == 7


def test_partial_overlap_removed_from_shortlist_and_continuation(monkeypatch):
    shared = "a long passage about investment in developing economies and the prevailing rate of interest"
    a = shared + " following a series of rises during an unusually long period of uncertainty."
    b = "There is an additional claim regarding " + shared
    rows = [dict(title="Work", source="new", section="one", text=a),
            dict(title="Work", source="old", section="one", text="another relevant passage", _position=0),
            dict(title="Work", source="old", section="one", text=b, _position=1)]
    lex = library.Lexicon(rows)
    lex.matrix = np.ones((3, 1))
    monkeypatch.setattr(reranker, "logits", lambda _, docs: [2.0] * len(docs))
    hits = lex.retrieve("", [], question="topic", query=np.ones(1))
    assert [r for r, _ in hits] == rows[:2]
