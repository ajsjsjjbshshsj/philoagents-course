import hashlib
import json

import numpy as np
import pytest

from philoagents.application.conversation_service.turn_evidence import collect
from philoagents.application.rag import english, library, reranker
from philoagents.domain.source_checks import parse_decision
from philoagents.domain.temporary_reply import InsufficientEvidence


def answer(quote, reply="这段文字讲了守信的条件。"):
    return json.dumps(dict(status="answered", source=1, reply=reply, quote=quote))


def test_an_actual_quote_from_the_wrong_book_or_chapter_cannot_commit():
    passage = "《论语·学而》 1.13\n信近于义，言可复也。"
    for question in ("《论语》12.23 怎么说？", "《论语·颜渊》如何谈朋友？", "《论语·学而》第十二章说了什么？"):
        with pytest.raises(InsufficientEvidence):
            parse_decision(answer("信近于义"), [passage], question=question)
    with pytest.raises(InsufficientEvidence):
        parse_decision(answer("信近于义", "这句话出自《论语·子路》。"), [passage])
    with pytest.raises(InsufficientEvidence):
        parse_decision(answer("mechanisms of exchange"), ["Chapter 17\nmechanisms of exchange"],
                       question="第六章如何解释？")


def test_focus_checks_selected_window_and_redacted_span():
    quote = "trust and friendship"
    passages = ["Reference\n" + "words " * 200 + quote]
    def weak(q, docs):
        assert q == "交友的条件" and quote in docs[0] and len(docs[0]) <= 480
        return [-7.1]
    with pytest.raises(InsufficientEvidence):
        parse_decision(answer(quote), passages, question="交友的条件", scorer=weak)
    proof = {}
    parse_decision(answer(quote), passages, question="交友的条件", proof=proof, scorer=lambda *_: [1.2])
    assert proof["offset"] == 1000 and proof["length"] == 18
    assert proof["spanSHA256"] == hashlib.sha256(b"trustandfriendship").hexdigest()
    assert "trust" not in str(proof) and proof["type"] == "text"


def test_reject_secondary_attribution():
    with pytest.raises(InsufficientEvidence):
        parse_decision(answer("the common condition", "我在《一部书》中说过。"),
                       ["斯坦福哲学百科（解读）\nthe common condition"])


def test_mixed_short_chapters_and_misattributed_literal_are_not_evidence():
    mixed = "Analects — BOOK I\nCHAP. I. Learning a skill. CHAP. II. Training by example."
    with pytest.raises(InsufficientEvidence):
        parse_decision(answer("training by example"), [mixed], question="求学的道理是什么？",
                       scorer=lambda *_: [5.0])
    single = ["《论语·学而》 1.1\n学而时习之，不亦说乎？", "《论语·学而》 1.3\n巧言令色，鲜矣仁。"]
    with pytest.raises(InsufficientEvidence):
        parse_decision(answer("学而时习之"), single, question="“巧言令色”说明什么？")
    assert parse_decision(answer("巧言令色"), single[::-1], question="“巧言令色”说明什么？")[2] == 1


def test_direct_requires_real_confidence_and_publishes_only_final_sources(monkeypatch):
    class Direct:
        def retrieve(self, *args, **kwargs):
            kwargs["diagnostics"]["best_logit"] = score
            return [(dict(philosopher_id="kant", section="one", title="A", text="the evidence"), 1)]
    monkeypatch.setattr(english, "_lexicon", lambda _: Direct())
    with collect("kant") as evidence:
        score = -4
        assert not english.direct_context("kant", "依据呢？", np.ones(1))
        assert not evidence.sources
        score = 2
        assert "the evidence" in english.direct_context("kant", "依据呢？", np.ones(1))
        assert evidence.rerank["direct"] and len(evidence.sources) == 1


def test_continuation_follows_second_hit_and_does_not_cross_section(monkeypatch):
    rows = [dict(title="Study", section="I" if i < 3 else "II", _position=i, source="source", text=text)
            for i, text in enumerate(("initial point", "Why so?", "Here is the argument.", "Different study"))]
    lex = library.Lexicon(rows)
    lex.matrix = np.array([[.86], [.81], [.30], [.20]])
    monkeypatch.setattr(reranker, "logits", lambda q, docs: [1 if d in ("initial point", "Why so?") else -8
                                                           for d in docs])
    info = {}
    hits = lex.retrieve("", [], question="why?", query=np.ones(1), diagnostics=info)
    assert [r for r, _ in hits] == rows[:3]
    assert info["adjacent"] == 1


def test_checked_out_catalog_has_text_verification_without_download():
    chapters = library._CATALOG.with_name("chapters.json")
    catalog = json.loads(chapters.read_bytes())
    hashes = json.loads(chapters.with_name("chapter-digests.json").read_bytes())
    assert len(hashes) == len(catalog["works"])
    assert [len(t) for t in hashes] == [w["count"] for w in catalog["works"]]
    assert all(len(h) == 64 for group in hashes for h in group)
    windows = chapters.with_suffix(".windows.i8").read_bytes()
    assert hashlib.sha256(windows).hexdigest() == catalog["windows"]["sha256"]
    if chapters.with_suffix(".json.gz").exists():
        _, docs = library._load(chapters)
        assert hashes == [[hashlib.sha256(t["text"].encode()).hexdigest() for t in book] for book in docs]
        edvac = next(doc for w, doc in zip(catalog["works"], docs) if w.get("format") == "typeset")
        assert not any("FIGURE " in p["text"] or "CLOCK PULSE" in p["text"] for p in edvac)
        assert any("central clock" in p["text"] for p in edvac)
        equations = " ".join(p["text"] for p in edvac)
        assert all(s in equations for s in ("27^{2} = 729", "2^{−27}", "10^{−8}"))
        computing = next(doc for w, doc in zip(catalog["works"], docs) if w["source"].endswith("/turing.pdf"))
        text = " ".join(p["text"] for p in computing)
        assert all(s not in text for s in ("MACffiNERY", "im mortal", "be tween", "universal ma-"))
        assert all(s in text for s in ("universal machines", "immortal soul", "10^{150,000}"))
        assert {p["section"] for p in edvac} == {f"Section {n}" for n in range(1, 16)}
        zh = next(doc for w, doc in zip(catalog["works"], docs) if w.get("format") == "zh")
        assert len(zh) == 512 and all(p["language"] == "zh" for p in zh)
        laws = next(doc for w, doc in zip(catalog["works"], docs) if w.get("format") == "laws")
        assert len({p["section"] for p in laws}) == 6
