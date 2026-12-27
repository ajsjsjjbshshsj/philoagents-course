import hashlib
import json
from unittest.mock import Mock

import httpx
import pytest

from philoagents.application.data import primary_works as works
from philoagents.application.data.primary_ocr import read_scans
from philoagents.application.data.portrait_sources import ArticleClient, validate_url
from philoagents.application.rag import english

TEXT = "A cash purchase by one household creates an income for another household in this example of ordinary market transactions between neighbors."


def test_manifest_and_questions():
    base = english.ROOT / "data"
    manifest = json.loads((base / "primary_works.json").read_bytes())
    urls = set()
    for speaker, entries in manifest.items():
        for work in entries:
            url = work["url"]
            assert work["title"] and url not in urls
            urls.add(url)
            path = validate_url(url).path
            assert path.endswith(".pdf") == bool(work.get("pages"))
            assert all(0 < a <= b for a, b in work.get("pages", []))
    main = json.loads((base / "primary_queries.json").read_bytes())
    extra = json.loads((base / "primary_holdout.json").read_bytes())
    assert len({q["query"] for q in main + extra}) == len(main) + len(extra)
    classics = json.loads((base / "classics_queries.json").read_bytes())
    assert len(manifest) == 12
    assert len({q["query"] for q in classics}) == len(classics) == 50
    for speaker, entries in manifest.items():
        if speaker in {"keynes", "von-neumann"}:
            assert sum(q["speaker"] == speaker for q in main) >= 12
        else:
            assert sum(q["speaker"] == speaker for q in classics) == 5
        if speaker in {"confucius", "socrates"}:
            assert all(w["recorded"] and w["authors"] for w in entries)


def test_classic_boundaries_and_sampling():
    work = dict(
        url="https://www.gutenberg.org/book.htm",
        title="Book",
        edition="classic",
        start="^Book I$",
        stop="^Appendix",
        limit=3,
    )
    body = "".join(f"<h3>Part {i}</h3><p>{TEXT}</p>" for i in range(5))
    html = f"<h2>Introduction</h2><p>{TEXT}</p><h2>Book I</h2>{body}<h2>Appendix</h2><p>{TEXT}</p>"
    assert [p["section"] for p in works.excerpts(work, html)] == [
        "Part 0",
        "Part 2",
        "Part 4",
    ]
    extra = html.replace("<h3>Part 1</h3><p>", "<h3>Part 1</h3><p>Education. ")
    assert [
        p["section"] for p in works.excerpts(dict(work, include=["education"]), extra)
    ] == ["Part 0", "Part 1", "Part 2", "Part 4"]
    assert not list(works.excerpts(dict(work, start="Missing"), html))
    with pytest.raises(ValueError, match="at least two"):
        list(works.excerpts(dict(work, limit=1), html))


def test_pdf_cache_checks_signature(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "philoagents.application.data.portrait_sources.time.sleep", lambda _: None
    )
    url = "https://www.mit.edu/report.pdf"

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        data = b"%PDF-1.4" if request.url.path == "/report.pdf" else b"<html>error"
        return httpx.Response(
            200, content=data, headers={"Content-Type": "application/pdf"}
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        client = ArticleClient(http, tmp_path)
        assert client.fetch(url) == b"%PDF-1.4"
        assert client.fetch(url) == b"%PDF-1.4"
        with pytest.raises(ValueError, match="Invalid PDF"):
            client.fetch("https://www.mit.edu/error.pdf")


def test_only_curated_chapters_and_no_footnotes():
    work = dict(url="https://www.gutenberg.org/book.htm", title="Book", chapters=["VI"])
    html = f"<h2>Chapter V</h2><p>{TEXT}</p><h2>Chapter VI</h2><h2>Europe</h2><p>{TEXT}</p><h3>Footnotes:</h3><p>{TEXT}</p>"
    parts = list(works.excerpts(work, html))
    assert (
        len(parts) == 1
        and parts[0]["section"] == "Chapter VI — Europe"
        and parts[0]["text"] == TEXT
    )


def test_pdf_page_range_and_discussion_boundary(monkeypatch):
    work = dict(
        url="https://www.dna.caltech.edu/vonneumann1951.pdf",
        title="Automata",
        pages=[[2, 2]],
    )
    reader = Mock()
    reader.pages = [Mock(), Mock()]
    reader.pages[1].extract_text.return_value = TEXT + " DISCUSSION " + TEXT
    monkeypatch.setattr(works, "PdfReader", lambda _: reader)
    assert list(works.excerpts(work, b"")) == [
        dict(page=2, text=TEXT, section="Automata")
    ]
    reader.pages[0].extract_text.assert_not_called()
    work["pages"] = [[2, 3]]
    with pytest.raises(ValueError, match="page range"):
        list(works.excerpts(work, b""))


def test_ocr_low_confidence_and_attribution(tmp_path):
    data = b"scan"
    folder = tmp_path / "ocr-pages" / hashlib.sha256(data).hexdigest() / "facing"
    folder.mkdir(parents=True)
    for page, confidence in [(1, 63), (2, 90)]:
        (folder / f"{page}.json").write_text(
            json.dumps(dict(text=TEXT, confidence=confidence))
        )
    assert list(read_scans(data, [1, 2], tmp_path, "facing")) == [(2, TEXT)]
    label = english.reference(
        dict(title="Report", section="Report", page=2, authors="Two authors", ocr=True)
    )
    assert (
        label.count("Report") == 1
        and "Two authors" in label
        and "PDF p. 2" in label
        and "OCR" in label
    )


def test_saying_typeset_as_heading_and_archive_navigation():
    work = dict(
        url="https://www.gutenberg.org/book.htm",
        title="Analects",
        edition="classic",
        start="^Book I$",
    )
    html = f'<h2>Book I</h2><h5>CHAPTER I. 1. The Master said, {TEXT}</h5><p class="footer">{TEXT}</p><p class="pagenote">{TEXT}</p>'
    assert list(works.excerpts(work, html)) == [
        dict(section="Book I", text=f"CHAPTER I. 1. The Master said, {TEXT}")
    ]


def test_mit_excerpt_trims_broken_anchor():
    work = dict(
        url="https://classics.mit.edu/Plato/meno.html", title="Meno", edition="classic"
    )
    html = f'<blockquote><a name="start"></a></blockquote><blockquote>{TEXT} incomplete <A NAME="'
    assert list(works.excerpts(work, html)) == [dict(section="Meno", text=TEXT)]
