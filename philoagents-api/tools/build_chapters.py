"""Materialize public source chapters at image build time, never in a request."""

import argparse
import gzip
import hashlib
import html
import json
import re
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1] / "src/philoagents/application/rag"

# The ANU typeset edition has 22 illustrations whose labels interrupt sentences.
# First prose line after each figure (zero-based, pinned to the PDF and pypdf).
_AFTER_FIGURE = (7, 42, 41, 13, 33, 8, 39, 14, 49, 40, 12, 45, 28, 24, 30, 6, 36, 4, 34, 7, 15, 44)


def edvac_parts(pdf):
    seen = []
    active = None
    for page in range(9, len(pdf.pages) + 1):
        lines = pdf.pages[page - 1].extract_text().splitlines()
        if page != 9:
            if "First Draft of a Report" not in lines[0]:
                raise ValueError(f"Unknown page header {page}")
            lines[0] = ""
        for i, line in enumerate(lines):
            if match := re.fullmatch(r"FIGURE (\d+)", line):
                figure = int(match[1])
                end = _AFTER_FIGURE[figure - 1]
                if not i < end < len(lines) or len(lines[end]) < 20:
                    raise ValueError(f"Diagram boundary changed at {figure}")
                seen.append(figure)
                lines[i:end] = [""] * (end - i)
        text = "\n".join(lines)
        # A circle drawn with the copyright glyph denotes an E-element.
        text = text.replace("©", "○").replace("cf.{}.", "").replace("EDV AC", "EDVAC")
        text = re.sub(r"(?m)^>\s*>\s*>\s*>", "[diagram]", text)
        text = re.sub(r"(?m)^> ,", "[diagram],", text)
        sections = re.split(r"(?m)^(\d+\.0 [A-Z].+)$", text)
        for i in range(0, len(sections), 2):
            if i:
                active = "Section " + sections[i-1].split(".")[0]
            if active:
                yield from segments(sections[i], active, page)
    if seen != list(range(1, 23)) or active != "Section 15":
        raise ValueError("Unexpected EDVAC edition")


def normalize(text):
    text = re.sub(r"(?<=[a-z])-\s*\n(?=[a-z])", "", text)
    return " ".join(unicodedata.normalize("NFKC", text).replace("\xad", "").split())


def segments(text, section, page=None):
    text = normalize(text)
    while text:
        end = len(text)
        if end > 1024:
            stops = list(re.finditer(r"""[.?!]['’”"]*(?=\s)""", text[:1025]))
            end = stops[-1].end() if stops and stops[-1].end() > 280 else text.rfind(" ", 0, 1024)
            if end < 1:
                end = 1024
        if text[:end].strip():
            yield dict(text=text[:end].strip(), section=section, **({"page": page} if page else {}))
        text = text[end:].strip()


def pdf_parts(work, file):
    pdf = PdfReader(file)
    if work.get("format") == "typeset":
        yield from edvac_parts(pdf)
        return
    boundaries = work["sections"]
    active = None
    for page in range(boundaries[0][1], boundaries[-1][1] + 1 if work["stop"] else len(pdf.pages) + 1):
        text = pdf.pages[page-1].extract_text()
        text = re.sub(r"(?m)^\s*(?:\d+\s+)?First Draft of a Report on the EDVAC[^\n]*\n", "", text)
        text = re.sub(r"(?m)^\s*\d+\s*$", "", text)
        for number, start in boundaries:
            if start != page:
                continue
            prefix = rf"{number}\."
            match = re.search(rf"(?m)^\s*{prefix}\s+[A-Z]", text)
            if not match:
                raise ValueError(f"Missing heading {number} on page {page} of {work['title']}")
            if active:
                yield from segments(text[:match.start()], active, page)
            if number == work["stop"]:
                return
            text = text[match.start():]
            active = f"Section {number}"
        if active:
            yield from segments(text, active, page)


def html_parts(file, work):
    raw = file.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeError:
        text = raw.decode("cp1252", errors="replace")
    def plain(value):
        return normalize(html.unescape(re.sub("<[^>]+>", " ", value)))

    if work.get("format") == "zh":
        for n, chapter in enumerate(json.loads(text), 1):
            name = chapter["chapter"].removesuffix("篇")
            for m, paragraph in enumerate(chapter["paragraphs"], 1):
                yield dict(text=paragraph.strip(), section=f"《论语·{name}》 {n}.{m}", language="zh")
        return
    if work.get("format") == "laws":
        prose = plain(text).replace("\u200b", "")
        body = prose[prose.index("COROLLARY I."):prose.index("SCHOLIUM.")]
        sections = re.split(r"COROLLARY ([IVX]+)\.", body)
        if sections[1::2] != ["I", "II", "III", "IV", "V", "VI"]:
            raise ValueError("Incomplete Principia corollaries")
        for n, content in zip(sections[1::2], sections[2::2], strict=True):
            yield from segments(content, f"Axioms, or Laws of Motion — Corollary {n}")
        return
    if work.get("format") == "mit":
        body = re.search(r'<a name="start"></a>(.*?)<a name="end"></a>', text, re.I | re.S)
        if not body:
            raise ValueError(f"Missing book markers in {file.name}")
        yield from segments(plain(body[1]), work["title"])
        return
    if work.get("format") == "capital":
        title = re.search(r"<h3[^>]*>(.*?)</h3>", text, re.I | re.S)
        chapter = plain(title[1])
        body = re.split(r'<p class="information"|<h[34][^>]*>\s*Footnotes', text[title.end():],
                        flags=re.I)[0]
        body = re.sub(r'<a [^>]*href="#n\d+"[^>]*>.*?</a>', "", body, flags=re.I | re.S)
        sections = re.split(r"<h[34][^>]*>(.*?)</h[34]>", body, flags=re.I | re.S)
        sub = ""
        for i in range(0, len(sections), 2):
            if i:
                heading = plain(sections[i-1])
                sub = heading if heading.lower().startswith("section") else f"{sub} {heading}".strip()
            paragraphs = re.findall(r"<p(?:\s[^>]*)?>(.*?)(?=</p>|<p[ >]|\Z)", sections[i], re.I | re.S)
            content = plain(" ".join(paragraphs))
            if len(content) > 120 and not content.startswith("Contents"):
                yield from segments(content, " — ".join(filter(None, (chapter, sub))))
        return

    heading = re.search(r"<h1[^>]*>(.*?)</h1>", text, re.I | re.S)
    section = plain(heading[1])
    body = text[heading.end():]
    if file.name == "newton.htm":
        body = body[body.lower().index("<h3>definitions"):]
    body = re.split(r"<hr class=.end|</body>|<p class=.next", body, flags=re.I)[0]
    pieces = re.split(r"<h[234][^>]*>(.*?)</h[234]>", body, flags=re.I | re.S)
    for i in range(0, len(pieces), 2):
        sub = plain(pieces[i-1]) if i else ""
        paragraphs = re.findall(r"<p(?:\s[^>]*)?>(.*?)(?=</p>|<p[ >]|\Z)", pieces[i], re.S | re.I)
        content = plain(" ".join(paragraphs))
        if len(content) >= 30:
            yield from segments(content, " — ".join(filter(None, (section, sub))))


def prepare(work, directory, update):
    url = work["source"]
    prefix = work["format"] + "-" if work.get("format") else ""
    file = directory / (prefix + url.split("/")[-1])
    if work.get("local"):
        file = Path(__file__).parent / "editions" / work["local"]
    if not file.exists():
        for attempt in range(3):
            try:
                with urlopen(Request(url, headers={"User-Agent": "PhiloAgents/1.0"}), timeout=60) as f:
                    body = f.read(20_000_000)
                file.write_bytes(body)
                break
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(2 ** attempt)
    if file.suffix.lower() == ".pdf":
        if hashlib.sha256(file.read_bytes()).hexdigest() != work["sha256"]:
            raise ValueError(f"PDF edition mismatch {url}")
        parts = list(pdf_parts(work, file))
    else:
        parts = list(html_parts(file, work))
    if not parts:
        raise ValueError(f"No chapter text for {url}")
    digest = hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()
    if update:
        work.update(count=len(parts), partsSHA256=digest)
    if digest != work["partsSHA256"]:
        raise ValueError(f"Changed chapter text: {url}")
    return parts


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--cache", type=Path, required=True)
    cli.add_argument("--update", action="store_true")
    args = cli.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    catalog = ROOT / "chapters.json"
    meta = json.loads(catalog.read_bytes())
    with ThreadPoolExecutor(max_workers=3) as pool:
        docs = list(pool.map(lambda work: prepare(work, args.cache, args.update), meta["works"]))
    raw = json.dumps(docs, ensure_ascii=False, separators=(",", ":")).encode()
    checksum = hashlib.sha256(raw).hexdigest()
    if args.update:
        catalog.write_text(json.dumps(dict(sha256=checksum, works=meta["works"]),
                                      indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    elif checksum != meta["sha256"]:
        raise ValueError("Chapter digest mismatch")
    digests = [[hashlib.sha256(row["text"].encode()).hexdigest() for row in rows] for rows in docs]
    index = ROOT / "chapter-digests.json"
    if args.update:
        index.write_text(json.dumps(digests, indent=1) + "\n", encoding="utf8")
    elif digests != json.loads(index.read_bytes()):
        raise ValueError("Chapter text fingerprints differ")
    (ROOT / "chapters.json.gz").write_bytes(gzip.compress(raw, mtime=0))
    print(len(docs), "sources", sum(map(len, docs)), "passages", checksum)


if __name__ == "__main__":
    main()
