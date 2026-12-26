import json
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest

from philoagents.application.data import portrait_notes as notes
from philoagents.application.data import portrait_sources as sources
from philoagents.application.rag import portrait_knowledge as kb
from philoagents.domain.cast import PORTRAITS

URL = "https://plato.stanford.edu/entries/confucius/"
PARAGRAPH = (
    "An early collection of teaching stories describes lessons about music and ritual."
)
ITEM = {
    "keywords": "教学故事 音乐 礼仪",
    "text": "一部早期的教学故事集记录了关于音乐和礼仪的课程。",
    "evidence": "early collection of teaching stories",
}


def parts():
    html = f"<article><h1>Example</h1><p>{PARAGRAPH}</p><h2>Second</h2><p>{PARAGRAPH} Second.</p></article>"
    return sources.chunks(html, URL)


def test_configured_sources_and_limited_discovery():
    mapping = json.loads(
        (Path(__file__).parents[1] / "data/portrait_sources.json").read_bytes()
    )
    assert set(mapping) == PORTRAITS
    for urls in mapping.values():
        assert urls and all(sources.validate_url(url) for url in urls)
    html = """<a href="entries/confucius/">Confucius</a>
    <a href="https://example.org/entries/confucius/">Confucius</a>
    <a href="entries/turing/">Turing</a>"""
    assert sources.discover(html, "Confucius") == {URL: "Confucius"}


def test_download_policy_and_cache(tmp_path, monkeypatch):
    requests = []
    monkeypatch.setattr(sources.time, "sleep", lambda n: None)

    def handler(request):
        requests.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private/")
        if request.url.path == "/redirect":
            return httpx.Response(302, headers={"location": URL})
        return httpx.Response(200, html="<p>example</p>")

    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        client = sources.ArticleClient(http, tmp_path)
        with pytest.raises(ValueError):
            client.fetch("https://example.org/")
        with pytest.raises(ValueError):
            client.fetch("https://plato.stanford.edu/private/test")
        with pytest.raises(httpx.HTTPStatusError):
            client.fetch("https://plato.stanford.edu/redirect")
        assert client.fetch(URL) == client.fetch(URL)
        assert requests == ["/robots.txt", "/redirect", "/entries/confucius/"]
        client.refresh = True
        client.fetch(URL)
        assert requests.count("/entries/confucius/") == 2


def test_split_removes_boilerplate_and_duplicates():
    html = f"""<main><nav><p>{"navigation " * 20}</p></nav>
    <h2>One</h2><p>{PARAGRAPH}</p><p>{PARAGRAPH}</p></main>"""
    result = sources.chunks(html, URL, limit=55)
    assert " ".join(p["body"] for p in result) == PARAGRAPH
    assert all(p["section"] == "One" and len(p["body"]) <= 55 for p in result)


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    path = tmp_path / "catalog.json"
    path.write_bytes(kb.DATA.read_bytes())
    monkeypatch.setattr(kb, "DATA", path)
    monkeypatch.setattr(kb, "NOTES", json.loads(path.read_bytes()))
    return path


def test_reuses_model_results_preserves_review_and_appends_once(
    tmp_path, catalog, monkeypatch
):
    model = Mock(
        side_effect=[
            [ITEM],
            {"notes": [dict(ITEM, text=ITEM["text"] + "。", keywords="早期 课程")]},
        ]
    )
    monkeypatch.setattr(notes, "generate", model)
    original = list(kb.documents())
    data = parts()
    _, calls = notes.extract("confucius", data[:1], tmp_path)
    assert calls == 1
    path, calls = notes.extract("confucius", data, tmp_path)
    assert calls == 1
    review = json.loads(path.read_bytes())
    assert len(review["notes"]) == 1
    review["notes"][0]["text"] = ITEM["text"].replace("记录", "记述")
    sources.write_json(path, review)
    assert notes.extract("confucius", data, tmp_path) == (path, 0)
    assert model.call_count == 2
    assert notes.publish("confucius", data, path) == 1
    assert notes.publish("confucius", data, path) == 0
    assert "记述" in kb.context("confucius", "教学故事")
    assert "evidence" not in json.loads(catalog.read_bytes())["confucius"][-1]
    docs = list(kb.documents())
    assert all(row in docs for row in original)
    assert len({row["_id"] for row in docs}) == len(original) + 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("chunk_id", "stale"),
        ("source", URL + "other"),
        ("evidence", "not present in the source"),
        ("text", "一部早期的教学故事集记录了关于音乐和礼仪的课程。<calm>"),
        ("keywords", "重复 重复"),
    ],
)
def test_invalid_draft_never_partially_publishes(field, value, catalog, tmp_path):
    before = catalog.read_bytes()
    data = parts()
    valid = dict(ITEM, chunk_id=data[0]["id"], source=URL)
    path = tmp_path / "draft.json"
    sources.write_json(
        path, dict(speaker="confucius", notes=[valid, {**valid, field: value}])
    )
    with pytest.raises(ValueError):
        notes.publish("confucius", data, path)
    assert catalog.read_bytes() == before


def test_bad_evidence_is_cached_without_publishing(tmp_path, monkeypatch):
    model = Mock(
        return_value={
            "notes": [dict(ITEM, evidence="these words are not in the source")]
        }
    )
    monkeypatch.setattr(notes, "generate", model)
    for _ in range(2):
        with pytest.raises(ValueError, match="evidence"):
            notes.extract("confucius", parts(), tmp_path)
    assert model.call_count == 1
    assert not list(tmp_path.glob("draft-*.json"))
