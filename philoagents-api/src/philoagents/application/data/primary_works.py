"""Extract curated primary sources, retaining edition, chapter or physical PDF page."""

import io
import re
import unicodedata
from html import escape
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from pypdf import PdfReader

from philoagents.application.data.portrait_sources import chunks


def clean(text):
    return " ".join(unicodedata.normalize("NFKC", text).replace("\xad", "").split())


def html_sections(work, html):
    if urlsplit(work["url"]).hostname == "people.csail.mit.edu":
        html = re.sub(r"(?i)(?=<p\b)", "</p>", html)
    soup = BeautifulSoup(html, "html.parser")
    for el in soup.select(
        "script, style, nav, footer, table, .footnote, .pagenum, .fnanchor, .pg-footer"
    ):
        el.decompose()
    host = urlsplit(work["url"]).hostname
    title = work["title"]
    section = title
    if host == "www.marxists.org":
        active = True
        header = soup.find("h1")
        if not header:
            raise ValueError(f"Missing chapter title: {work['url']}")
        section = clean(header.get_text(" "))
        start = header.find_next_siblings(["p", "h3"])
    else:
        start = soup.find_all(["h2", "h3", "p"])
        active = "chapters" not in work and host != "people.csail.mit.edu"
    for tag in start:
        text = clean(tag.get_text(" "))
        if not text:
            continue
        if "chapters" in work:
            if tag.name == "h2":
                match = re.match(r"CHAPTER ([IVX]+)\b", text, re.I)
                if match:
                    active = match[1].upper() in work["chapters"]
                    section = text
                elif text.lower() in ("index", "the end"):
                    break
                elif active:
                    section += " — " + text
                continue
            if tag.name == "h3" and text.lower().startswith("footnotes"):
                active = False
        if (
            host == "www.marxists.org"
            and "footnotes" in text.lower()
            and tag.name == "h3"
        ):
            break
        if host == "people.csail.mit.edu":
            if re.match(r"^(Section 1|[0-9]+ Part 2)\b", text):
                continue
            if text == "References" or text.startswith("5. The arithmetic organ"):
                break
            if re.match(r"^[1-6]\. [A-Z]", text):
                active = True
                section = text
                continue
        if (
            active
            and tag.name == "p"
            and len(text) > 40
            and not text.startswith(("Contents |", "Hosted by", "*** END OF"))
        ):
            yield section, None, text


def scan_sections(work, data, cache):
    from philoagents.application.data.primary_ocr import read_scans

    pages = [n for start, end in work["pages"] for n in range(start, end + 1)]
    for number, text in read_scans(data, pages, cache, work["ocr"]):
        if work["ocr"] == "facing":
            if number == 1:
                text = text.partition("INTRODUCTION")[2]
            text = re.sub(
                r"(?im)^\s*(?:\d+|von neumann|theory of games of strategy.*)\s*$",
                "",
                text,
            )
        elif "vorticity.de/" in work["url"]:
            text = text.partition("Abstract")[2].partition("I. Introduction")[0]
            text = text.replace("cquation", "equation").replace("réle", "role")
        elif work.get("summary"):
            text = text.partition("George E. Forsythe")[2].lstrip(" \n{")
            text = re.sub(r"\n768\n", " ", text)
        text = re.sub(r"(?<=[a-z])-\s*\n(?=[a-z])", "", text)
        paragraphs = [
            line
            for line in re.split(r"\n\s*\n", text)
            if len(re.findall(r"[A-Za-z]{3,}", line)) >= 9
        ]
        yield work["title"], number, clean(" ".join(paragraphs))


def pdf_sections(work, data):
    url = work["url"]
    reader = PdfReader(io.BytesIO(data))
    for start, end in work["pages"]:
        if not (1 <= start <= end <= len(reader.pages)):
            raise ValueError(f"Check PDF page range for {url}")
        for number in range(start, end + 1):
            text = reader.pages[number - 1].extract_text().strip()
            if url.endswith("/Hegel/PhilosophyRight.pdf"):
                text = re.sub(r"^(?:The Philosophy of Right/\d+|\d+/G\. W\. F\. Hegel)\s*", "", text)
                if number == 10:
                    _, boundary, text = text.partition("Author’s Preface")
                    if not boundary:
                        raise ValueError("Unexpected Dyde edition")
                text = re.sub(r"(?<=[a-z])-\s*\n(?=[a-z])", "", text)
                if number == 10:
                    text = text.lstrip(". \n")
                if number == 272:
                    text, boundary, _ = text.partition("The End.")
                    if not boundary:
                        raise ValueError("Unexpected end of Dyde edition")
                section = next(label for end_page, label in (
                    (20, "Author’s Preface"), (50, "Introduction"), (95, "Abstract Right"),
                    (131, "Morality"), (137, "The Ethical System"), (153, "The Family"),
                    (193, "The Civic Community"), (261, "The State"),
                    (265, "International Law"), (272, "World-History"),
                ) if number <= end_page)
                yield section, number, clean(text)
                continue
            if url.endswith("vonneumann1951.pdf"):
                text = text.split("DISCUSSION")[0]
                text = re.sub(
                    r"\b(?:2[89]\d|3[012]\d)\s+J\. VON NEUMANN\b|GENERAL AND LOGICAL THEORY OF AUTOMATA\s*_?\s*\d{3}",
                    " ",
                    text,
                )
            if url.endswith("von_Neumann_1955.pdf"):
                if number == 1:
                    text = text.split("Atomic Energy Commission", 1)[-1]
                else:
                    text = re.sub(
                        r"^(?:Science and Society|6\d\d The Neumann Compendium).*?\n.*?\n",
                        "",
                        text,
                    )
            if url.endswith("keynes-roosevelt-1933.pdf") and number == 1:
                text = text[text.index("Dear Mr. President") :]
            if url.endswith("pierce_1952.pdf") and number > 9:
                text = text.partition("\n")[2]
            if url.endswith("01_vonneumann.pdf"):
                text = re.sub(r"^.*?First Draft of .*?EDVAC.*?\n", "", text)
            if url.endswith("VonNeumannGrowthFixedPoint.pdf"):
                text = text.split("1 This paper was first published")[0]
                text = re.sub(
                    r"^(?:THE REVIEW OF ECONOMIC STUDIES|A MODEL OF GENERAL ECONOMIC EQUILIBRIUM).*?\n",
                    "",
                    text,
                )
            text = re.sub(r"(?<=[A-Za-z])[-\xad]\s*\n\s*(?=[a-z])", "", text)
            text = re.sub(r"(?m)^\s*\d{1,3}\s*$", "", text)
            yield work["title"], number, clean(text)


def grouped(sections):
    """Keep short paragraphs together within one section and one printed page."""
    previous = None
    for section, page, text in sections:
        if (
            previous
            and previous[:2] == (section, page)
            and len(previous[2]) + len(text) < 1100
        ):
            text = previous[2] + " " + text
        elif previous:
            yield previous
        previous = (section, page, text)
    if previous:
        yield previous


def classic_sections(work, html):
    if urlsplit(work["url"]).hostname == "www.marxists.org":
        html = re.sub(r"(?i)(?=<(?:p|h[1-5])\b)", "</p>", html)
    soup = BeautifulSoup(html, "html.parser")
    for node in soup.select(
        "script,style,header,footer,nav,table,.footnote,.footnotes,.fnanchor,.pagenum,.pg-header,.pg-footer,#pg-header,#pg-footer,.endnote,.navigation,.nav,.skip,.footer,.pagenote,.information,.privacy"
    ):
        node.decompose()
    active = False
    section = work["title"]
    for node in soup.select("h1,h2,h3,h4,h5,p"):
        text = clean(node.get_text(" "))
        if not text:
            continue
        # Legge's edition typesets the first saying as a heading.
        if active and node.name == "h5" and text.startswith("CHAPTER I. 1. The Master"):
            yield section, None, text
            continue
        if active and text.startswith("©") and "The Newton Project" in text:
            break
        if node.name != "p":
            if not active:
                active = bool(re.search(work.get("start", "."), text, re.I))
                if not active:
                    continue
            if re.search(
                r"^(?:Footnotes|THE FULL PROJECT GUTENBERG|Index$|Notes$)", text, re.I
            ) or ("stop" in work and re.search(work["stop"], text, re.I)):
                break
            section = text[:150]
        elif re.search(
            r"(?i)Home Page @|Works Index|Marx-Engels Archive|Labour and Capital Index|Privacy Statement|Next Chapter|Next Section|^Section 1 -|^\(a\): Marriage|Socialist and Communist Literature",
            text,
        ):
            continue
        elif (
            active
            and len(text) > 12
            and not text.startswith(
                (
                    "Source :",
                    "Source:",
                    "Further Reading",
                    "Faculty of History",
                    "*** END OF",
                    "Transcribed",
                    "Written:",
                    "Translated:",
                    "First Published:",
                )
            )
        ):
            yield section, None, text


def excerpts(work, data, cache=None):
    """Sample across the edition, preserving source order and both ends."""
    parts = extract(work, data, cache)
    if "limit" not in work:
        yield from parts
        return
    parts = list(parts)
    limit = work["limit"]
    if limit < 2:
        raise ValueError("Sample limit must be at least two")
    if len(parts) <= limit:
        yield from parts
    else:
        selected = {round(i * (len(parts) - 1) / (limit - 1)) for i in range(limit)}
        # Preserve passages on central concepts even in a sparsely sampled book.
        concepts = [term.casefold() for term in work.get("include", [])]
        for i, part in enumerate(parts):
            if i in selected or any(
                term in part["text"].casefold() for term in concepts
            ):
                yield part


def extract(work, data, cache):
    if urlsplit(work["url"]).hostname == "classics.mit.edu":
        pieces = chunks(data, work["url"], 1100)
        for i, piece in enumerate(pieces):
            body = piece["body"]
            if i == len(pieces) - 1:
                # Some archive copies end mid-sentence or mid-anchor.
                body = re.sub(r"<[^>]*$", "", body)
                body = re.sub(r"[^.!?]*$", "", body)
            if len(body) >= 65:
                yield dict(text=body, section=work["title"])
        return
    if work.get("ocr"):
        sections = scan_sections(work, data, cache)
    elif "pages" in work:
        sections = pdf_sections(work, data)
    elif work.get("edition") == "classic":
        sections = classic_sections(work, data)
    else:
        sections = html_sections(work, data)
    for section, page, text in grouped(sections):
        if len(text) < 65 or "\ufffd" in text:
            continue
        # Keep source text as data, even if a printed equation contains HTML metacharacters.
        for piece in chunks(
            "<article><p>" + escape(text) + "</p></article>", work["url"], 1100
        ):
            body = piece["body"]
            if len(re.findall(r"[A-Za-z]{3,}", body)) < 12 or sum(
                c.isalpha() for c in body
            ) < 0.58 * len(body):
                continue
            yield dict(text=body, section=section, **({"page": page} if page else {}))
