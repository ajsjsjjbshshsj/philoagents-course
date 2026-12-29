import numpy as np
import pytest

from philoagents.application.rag import library, reranker
from philoagents.domain.source_checks import check_source_reply
from philoagents.domain.temporary_reply import InsufficientEvidence


def test_title_cannot_rescue_wrong_body_and_neighbors_need_scores(monkeypatch):
    rows = [dict(source="a", section="one", title="Materials", text=text, _position=i)
            for i, text in enumerate(["unrelated", "copper wire coil", "second relevant piece"])]
    index = library.Lexicon(rows)
    index.matrix = np.asarray([[0.1], [0.7], [0.1]])
    info = {}

    def search(values):
        def logits(query, docs):
            assert "材料" not in query
            assert docs == [rows[i]["text"] for i in (1, 0, 2)]
            return values

        monkeypatch.setattr(reranker, "logits", logits)
        return index.retrieve("Materials|copper wire|coil", [], query=np.ones(1),
                              question="《材料》中的线圈？", diagnostics=info)

    assert not search([-6, -8, -7])
    assert info["selected"] == 0 and info["evaluated"] == 3
    assert [hit[0] for hit in search([1, -8, 2])] == [rows[1], rows[2]]


def test_no_window_across_editions_or_page_gaps():
    rows = [dict(source="a", section="one", title="Book", text=str(i), page=page,
                 _position=i, _edition=edition) for i, (edition, page) in
            enumerate([("a", 1), ("b", 2), ("b", 6), ("b", 7)])]
    index = library.Lexicon(rows)
    assert not index.near[0] and not index.near[1]
    assert index.near[2] == [3]


@pytest.mark.parametrize("text", ["这是我的 obligation。", "见第3.2–3.4节。", "见§3.5。"])
def test_boundary_and_language(text):
    with pytest.raises(InsufficientEvidence):
        check_source_reply("如何区分？", text, "3.2 a complete sentence\n3.4 a different sentence\n3.5")


def test_full_sections_and_acronyms_are_allowed():
    check_source_reply("如何区分？", "见《Some other title》第3.2–3.3节和CPU。",
                       "3.2 a full sentence\n3.3 a different sentence")
    check_source_reply("请给出英文术语。", "这里用的是 obligation。", "")
