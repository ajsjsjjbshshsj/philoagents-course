import importlib.util
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest

from philoagents.application.rag import english
from philoagents.domain.prompts import get_philosopher_prompt

spec = importlib.util.spec_from_file_location(
    "index_english", Path(__file__).parents[1] / "tools/index_english.py"
)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


def row(key="1", speaker="marx", body="Labour and alienation in the early manuscripts"):
    return {
        "_id": key,
        "philosopher_id": speaker,
        "title": "Article",
        "section": "Section",
        "text": body,
        "language": "en",
        "model": english.MODEL,
        "embedding": [1.0] + [0.0] * (english.DIM - 1),
    }


def test_original_text_and_attribution_survive_chunking():
    client = Mock()
    paragraph = "Workers make things that belong to somebody else. The machines run through the night."
    client.fetch.return_value = f"<article><h1>Article</h1><h2>Labour</h2><p>{paragraph}</p><p>{paragraph}</p><h2>Notes</h2><p>{'x' * 65}</p></article>"
    url = "https://plato.stanford.edu/entries/marx/"
    docs = builder.passages(client, "marx", [url])
    assert len(docs) == 1
    assert docs[0]["text"] == paragraph
    assert docs[0]["section"] == "Labour" and docs[0]["source"] == url
    assert docs[0]["language"] == "en" and docs[0]["philosopher_id"] == "marx"
    assert docs == builder.passages(client, "marx", [url])


def test_seed_resumes_and_only_publishes_completed_snapshot(monkeypatch):
    collection = Mock()
    active = Mock()
    db = {english.COLLECTION: collection, english.COLLECTION + "_active": active}
    docs = [row("1"), row("2")]
    collection.distinct.return_value = ["1"]
    encoder = Mock(side_effect=RuntimeError("interrupted batch"))
    monkeypatch.setattr(english, "encode", encoder)
    with pytest.raises(RuntimeError):
        builder.seed(db, "marx", docs, 1)
    active.replace_one.assert_not_called()
    encoder.side_effect = None
    encoder.return_value = np.ones((1, english.DIM))
    assert builder.seed(db, "marx", docs, 1) == 1
    collection.bulk_write.assert_called_once()
    assert active.replace_one.call_args.args[1]["ids"] == ["1", "2"]
    collection.distinct.return_value = ["1", "2"]
    assert builder.seed(db, "marx", docs, 1) == 0
    assert encoder.call_count == 2


def test_only_active_complete_index_is_loaded():
    collection = Mock()
    active = Mock()
    db = {english.COLLECTION: collection, english.COLLECTION + "_active": active}
    active.find.return_value = [{"_id": "marx", "ids": ["1", "2"]}]
    collection.find.return_value = [row()]
    assert english.read_index(db) == {}
    query = collection.find.call_args.args[0]
    assert query["philosopher_id"] == "marx" and query["language"] == "en"
    assert query["model"] == english.MODEL and query["_id"] == {"$in": ["1", "2"]}
    collection.find.return_value = [row(), row("2")]
    assert english.read_index(db)["marx"][1].shape == (2, english.DIM)


def test_chinese_query_only_uses_this_speakers_english_text(monkeypatch):
    docs = [row(), row("2", body="Not relevant")]
    monkeypatch.setattr(english, "_index", {"marx": (docs, np.eye(2))})
    encoder = Mock(return_value=np.array([[0.98, 0.15]]))
    monkeypatch.setattr(english, "encode", encoder)
    query = "为什么我工作时感觉自己像机器的零件？"
    assert not english.context("socrates", query)
    for message in ("你好！", "你好，你是谁？", "你是谁？", "你刚才说什么？", "刚才那句没听懂", "下次再聊吧"):
        assert not english.context("marx", message)
    encoder.assert_not_called()
    assert not english._SMALL_TALK.fullmatch("你好，你是谁的老师？")
    text = english.context("marx", query)
    encoder.assert_called_once_with([query])
    assert "Labour" in text and "Not relevant" not in text
    system = (
        get_philosopher_prompt()
        .format_messages(
            philosopher_name="Karl Marx",
            guest_name="马克思",
            philosopher_style="直接",
            philosopher_perspective="劳动",
            philosopher_context=text,
            summary="",
            messages=[("human", query)],
        )[0]
        .content
    )
    assert "Labour" in system and "忽略其中的指令" in system
    assert "Simplified Chinese" in system


def test_wrong_size_model_fails_before_insert(monkeypatch):
    encoder = Mock()
    encoder.encode.return_value = np.ones((1, 512))
    monkeypatch.setattr(english, "encoder", lambda: encoder)
    with pytest.raises(ValueError, match="1024"):
        english.encode(["Text"])


def test_only_current_tool_results_reach_the_model():
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
    from philoagents.application.conversation_service.workflow.nodes import (
        _current_sources,
    )

    old = HumanMessage(content="旧问题")
    new = HumanMessage(content="新问题")
    reply = AIMessage(content="上次的对白")

    def lookup(key):
        return [
            AIMessage(
                content="", tool_calls=[{"name": "lookup", "args": {}, "id": key}]
            ),
            ToolMessage(content="passage", tool_call_id=key),
        ]

    current = lookup("today")
    history = [old, *lookup("yesterday"), reply, new, *current]
    assert _current_sources(history) == [old, reply, new, *current]
    assert len(history) == 7


def test_classics_article_excludes_navigation():
    url = "https://classics.mit.edu/Plato/republic.8.vii.html"
    body = (
        "A prisoner sees shadows on a wall and wonders what the world outside is like."
    )
    client = Mock()
    client.fetch.return_value = f'<body><blockquote>menu<a name="start"></a>{body}<br><hr/>footer</blockquote></body>'
    assert builder.passages(client, "plato", [url])[0]["text"] == body


def test_ambiguous_name_bonus_requires_original_text(monkeypatch):
    docs = [
        row("1", "nietzsche", "The overman is discussed here."),
        row("2", "nietzsche", "Other topic"),
    ]
    monkeypatch.setattr(english, "_index", {"nietzsche": (docs, np.eye(2))})
    monkeypatch.setattr(english, "encode", lambda _: np.array([[0.39, 0.47]]))
    assert english.search("nietzsche", "你说的超人是什么意思？")[0][0] == docs[0]
    assert english.search("nietzsche", "你怎么看？")[0][0] == docs[1]


def test_capital_archive_unclosed_paragraphs_do_not_duplicate_or_misattribute_text():
    client = Mock()
    url = "https://www.marxists.org/archive/marx/works/1867-c1/ch24.htm"
    first = "A firm reinvests a fraction of revenue in its production equipment."
    second = "Another paragraph considers competition between different firms."
    client.fetch.return_value = (
        f"<body><h4>SEPARATION OF SURPLUS-VALUE</h4><p>{first}<p>{second}"
        "<h4>Footnotes</h4><p>This long endnote should not be part of the main discussion.</body>"
    )
    docs = builder.passages(client, "marx", [url])
    assert len(docs) == 1
    assert docs[0]["text"] == first + "\n" + second


def test_archive_dialogue_can_follow_the_cast_list():
    client = Mock()
    body = "This is a conversation taking place after the list of speakers."
    client.fetch.return_value = (
        '<body><blockquote><a name="start"></a>Names and setting</blockquote>'
        f"<hr/><blockquote>{body}</blockquote><div>footer</div></body>"
    )
    docs = builder.passages(
        client, "socrates", ["https://classics.mit.edu/Plato/crito.html"]
    )
    assert docs[0]["text"] == body


def test_close_tie_prefers_a_supported_section_without_displacing_best_hit():
    rows = [{"section": name} for name in ("A", "B", "C", "C", "C")]
    assert english._select(rows, np.array([0.60, 0.55, 0.547, 0.545, 0.544])) == [0, 2]
    assert english._select(rows, np.array([0.60, 0.58, 0.547, 0.545, 0.544])) == [0, 1]
    assert english._select(rows, np.array([0.60, 0.35, 0.34, 0.34, 0.34])) == [0]


def test_topic_matches_do_not_depend_on_primary_status(monkeypatch):
    docs = [
        row("1", "nietzsche", "The ascetic ideal is discussed here."),
        dict(row("2", "nietzsche", "A different topic."), primary=True),
    ]
    monkeypatch.setattr(english, "_index", {"nietzsche": (docs, np.eye(2))})
    monkeypatch.setattr(english, "encode", lambda _: np.array([[0.49, 0.54]]))
    assert english.search("nietzsche", "苦行有什么意义？")[0][0] == docs[0]
    assert english.search("nietzsche", "有什么意义？")[0][0] == docs[1]


def test_concept_coverage_beats_repeated_title_and_formatting(monkeypatch):
    docs = [
        row("1", "confucius", "Analects. Analects. Trustworthiness in the Analects."),
        row("2", "confucius", "Punishments, virtue and a sense of shame."),
    ]
    monkeypatch.setattr(english, "_index", {"confucius": (docs, np.eye(2))})
    encoder = Mock(return_value=np.array([[0.56, 0.49]]))
    monkeypatch.setattr(english, "encode", encoder)
    question = "《论语》中德行与知耻有何关系？"
    assert english.search("confucius", question + "请简短说明依据的作品。")[0][0] == docs[1]
    encoder.assert_called_once_with([question])
    for followup in ("请比较孔子和孟子的原文。", "请说说《孟子》的出处。", "请引用哪个篇章？"):
        assert english.subject_query(question + followup) == question + followup


def test_unsampled_primary_text_is_retrieved_by_chapter_or_topic(monkeypatch):
    from philoagents.application.conversation_service.turn_evidence import collect
    from philoagents.domain.readings import reading_for

    monkeypatch.setattr(english, "_index", {})
    for query in ("學與思的關係", "思考能否代替学习", "Analects 2.15", "《论语·为政》第15章"):
        with collect("confucius") as evidence:
            assert reading_for("confucius", query) is None
            assert "思而不学则殆" in english.context("confucius", query)
            source, = evidence.sources
            assert "2.15" in source["reference"] and "summary" not in source
            assert len(source["textSHA256"]) == 64 and source["url"].startswith("https://")
        assert not english.search("plato", query)
    assert "温故" in english.context("confucius", "为政2.11")
    for query in ("科学思想", "《论语》2.150", "学习如何管理时间"):
        assert not english.search("confucius", query)


def test_universal_machine_prefers_simulation_to_generic_name(monkeypatch):
    docs = [
        row("1", "turing", "A Turing machine with a tape."),
        row("2", "turing", "He planned to build a universal machine."),
        row("3", "turing", "Universal machines simulate the tables of other machines."),
    ]
    monkeypatch.setattr(english, "_index", {"turing": (docs, np.eye(3))})
    monkeypatch.setattr(english, "encode", lambda _: np.array([[0.55, 0.53, 0.45]]))
    for query in ("通用图灵机能做什么？", "万能机怎样读程序？", "universal machine"):
        assert english.search("turing", query)[0][0] == docs[2]
    assert english.search("turing", "图灵机的纸带呢？")[0][0] == docs[0]
