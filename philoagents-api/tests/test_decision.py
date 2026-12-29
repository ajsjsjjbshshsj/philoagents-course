import json

import numpy as np
import pytest

from philoagents.application.rag import library, reranker
from philoagents.domain.source_checks import parse_decision
from philoagents.domain.temporary_reply import InsufficientEvidence

PASSAGES = ["Experiment, Book IV\nA public description of movement in the object."]
OK = dict(status="answered", source=1, quote="description of movement in the object",
          reply="第四卷分析了物体的运动。", emotion="serious")


@pytest.mark.parametrize("raw", [
    "", "【对白】有些信息。只是手头的材料不足。", "[]", "{}", '{"status":"insufficient"}',
    json.dumps({**OK, "status": "insufficient"}),
    json.dumps({**OK, "status": "unknown"}),
    json.dumps({**OK, "reply": "我曾经写过这个问题。可手头的材料还不足以回答。"}),
    json.dumps({**OK, "source": True}),
    json.dumps({**OK, "source": 2}),
    json.dumps({**OK, "quote": "Experiment, Book IV"}),
    json.dumps({**OK, "quote": "a quote from a different work"}),
    json.dumps({**OK, "reply": "详见第五卷。"}),
])
def test_no_commit_without_positive_grounded_status(raw):
    with pytest.raises(InsufficientEvidence):
        parse_decision(raw, PASSAGES)


def test_quote_is_private_and_encyclopedia_is_labelled():
    raw = json.dumps(OK)
    assert parse_decision(raw, PASSAGES) == (OK["reply"], "serious", 1)
    body, _, _ = parse_decision(raw, ["斯坦福哲学百科（解读）" + PASSAGES[0]])
    assert body.startswith("据斯坦福哲学百科的解读") and OK["quote"] not in body


def test_suppress_duplicate_before_inference_and_limit_scope(monkeypatch):
    text = "A lever connected to the wheel allows adjustment of the moving weight. " * 4
    rows = [dict(title=title, text=body, section="section", source=url)
            for title, body, url in [
                ("Machines", text, "a"),
                ("Machines", text[20:] + "Other words.", "b"),
                ("Machines", "A counterbalance lowers the moving weight.", "c"),
                ("Machines", text + "other", "https://plato.stanford.edu/entries/a"),
                ("Attention", "The wheel and weight of the moving lever.", "d"),
            ]]
    index = library.Lexicon(rows)
    index.matrix = np.ones((len(rows), 1))
    info = {}
    calls = []

    def score(question, items):
        calls.extend(items)
        return [1] * len(items)

    monkeypatch.setattr(reranker, "logits", score)
    hits = index.retrieve("Machines|lever wheel|weight", [], question="《机械》讲了什么？",
                          query=np.ones(1), diagnostics=info)
    assert len(calls) == 2 and info["deduplicated"] == 1 and info["scoped"]
    assert not any(r["source"] in {"d", "https://plato.stanford.edu/entries/a"} for r, _ in hits)
    assert not index.retrieve("Missing|lever wheel|weight", [], question="《缺失》中的杠杆？",
                              query=np.ones(1))
