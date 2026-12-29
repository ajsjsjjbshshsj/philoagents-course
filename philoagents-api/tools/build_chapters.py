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


def _typeset_text(page):
    """Keep TeX super/subscripts distinct even after compatibility normalization."""
    runs = []

    def collect(text, cm, tm, font, size):
        if text:
            runs.append((text, tm[5], size))

    raw = page.extract_text(visitor_text=collect)
    if "".join(r[0] for r in runs) != raw:
        raise ValueError("Unexpected typeset text order")
    # In this pinned edition, regular type is 10 pt and scripts are 7 pt.
    # Use ASCII markers because NFKC folds superscript digits into plain digits.
    out = []
    baseline = None
    previous = None
    for text, y, size in runs:
        shift = y - baseline if baseline is not None else 0
        mark = ""
        if size >= 9 and text.strip():
            baseline = y
        elif 6.8 < size < 7.2 and text.strip():
            if 2.7 < shift < 4.6:
                mark = "^"
            elif -3.1 < shift < -1.3:
                mark = "_"
        if mark != previous:
            if previous:
                out.append("}")
            if mark:
                out.append(mark + "{")
        out.append(text.lstrip(" ") if mark else text)
        previous = mark
    if previous:
        out.append("}")
    return "".join(out)


def edvac_parts(pdf):
    seen = []
    active = None
    for page in range(9, len(pdf.pages) + 1):
        lines = _typeset_text(pdf.pages[page - 1]).splitlines()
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


def _turing_pages(pdf):
    """Remove running heads and the facing-page slivers on this SHA-pinned scan."""
    ends = {3: 43, 4: 41, 5: 45, 6: 44, 8: 44, 14: 44, 22: 43, 24: 44}
    pages = []
    for number, page in enumerate(pdf.pages, 1):
        lines = page.extract_text().splitlines()[:ends.get(number)]
        if number > 1:
            header = next(i for i, line in enumerate(lines[:2]) if "INTELLIGENCE" in line)
            lines = lines[header + 1:]
        text = "\n".join(lines).strip()
        text = re.sub(r"(?<=\w)\xad\s*\n\s*(?=\w)", "", text)
        if pages and pages[-1].endswith("-") and re.match("[a-z]", text):
            # Keep the whole word on the page on which it begins.
            end = re.match("[a-z]+", text).end()
            pages[-1] = pages[-1][:-1] + text[:end]
            text = text[end:].lstrip()
        pages.append(text)
    # Corrections for the pinned scan only. The state tables and powers on
    # printed pp. 17–18 are not recoverable from line wrapping alone.
    corrections = {
        "stilI": "still", "wiII": "will", "wiIl": "will", "alI": "all", "n~mber": "number",
        "L~casian": "Lucasian", "tim~s": "times", "think.l ": "think. [1] ",
        "transmigrlltion": "transmigration", "there .. are": "there are", " ..idea": " idea",
        "Needless to say..": "Needless to say,", "anything else. ~": "anything else.",
        'to dO,"3': 'to do," [3]', "discretestate": "discrete-state",
    }
    for i, page in enumerate(pages):
        for error, reading in corrections.items():
            page = page.replace(error, reading)
        pages[i] = page
    pages[6] = (pages[6].replace("1200 once", "120° once").replace("fron; outside", "from outside")
                .replace("ql, q2 or qa", "q_1, q_2 or q_3").replace("io or i1", "i_0 or i_1"))
    pages[6] = re.sub(r"Last State .*?(?=The output signals)",
                      "Last State: q_1 q_2 q_3. Input i_0: q_2 q_3 q_1. Input i_1: q_1 q_2 q_3. ",
                      pages[6], flags=re.S)
    pages[6] = re.sub(r"State q, .*?(?=This example)", "State: q_1 q_2 q_3. Output: o_0 o_0 o_1. ",
                      pages[6], flags=re.S)
    pages[7] = (pages[7].replace("2165,000", "2^{165,000}").replace("1050,000", "10^{50,000}")
                .replace("101oox50x30", "10^{100×50×30}").replace("10150,000", "10^{150,000}"))
    return pages


def pdf_parts(work, file):
    pdf = PdfReader(file)
    if work.get("format") == "typeset":
        yield from edvac_parts(pdf)
        return
    cleaned = _turing_pages(pdf) if work["source"].endswith("/turing.pdf") else None
    boundaries = work["sections"]
    active = None
    for page in range(boundaries[0][1], boundaries[-1][1] + 1 if work["stop"] else len(pdf.pages) + 1):
        text = cleaned[page-1] if cleaned else pdf.pages[page-1].extract_text()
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
