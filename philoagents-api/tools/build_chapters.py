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

# Token-level errata from a second OCR pass on this specific scan. Keep
# corrections out of search queries and out of other editions.
_EDVAC = {
    "tngger ctrcuzts,": "trigger circuits,",
    "obserie": "observe",
    "sniallei": "smaller",
    "telescopzng operatzons,": "telescoping operations,",
    "typc’b nnd": "types and",
    "vaciiiiiii tiitwb iiiiil ot hc~ c.irc.iiit deiiitwts fr.oiil 111~": "vacuum tubes and other circuit elements from the",
    "performalice. c,tc.. -411": "performance, etc. All",
    "woiild pro(lii(,c% ail iii\\-olvcd aiid opacliie sitiiat,ioii iii": "would produce an involved and opaque situation in",
    "oricmtation": "orientation",
    "TW iir(’ IIO\\V att (xiiiptiiig n-ordtl \\IC 11ardly possil)lc.": "we are now attempting would be hardly possible.",
    "orticr": "order",
    "VY, \\vi11 hie": "we will base",
    "c.oiisitlt,ratioiis oil R hypotlictiral elrwcnt .": "considerations on a hypothetical element.",
    "likc": "like",
    "vacunni t ul)cl t’.~. likrh R trioil(, nith": "vacuum tube e.g. like a triode with",
    "(mt ity. v-itliont": "entity. without",
    "iiito tl(~tailed": "into detailed",
    "elrct>ro- iiiagiietir c.onsideratioiis. \\\\C r.wwiphilsixe:": "electromagnetic considerations. We re-emphasize:",
    "siriiplificat ioii": "simplification",
    "orily ttinporary.": "only temporary,",
    "iiiakc": "make",
    "prescnt": "present",
    "tiisciission": "discussion",
    "c’loiiients": "elements",
    "havc": "have",
    "electroiiiagnetic": "electromagnetic",
    "t inie": "time",
    "decisioiis": "decisions",
    "prcliniiiiary tiiscussiori": "preliminary discussion",
    "thc": "the",
    "acrordingly eliniinated.": "accordingly eliminated.",
    "hunian": "human",
    "tiisciisscd": "discussed",
    "t,he": "the",
    "erid": "end",
    "piirposc": "purpose",
    "thrre:": "there:",
    "tht.": "the",
    "preliniinary": "preliminary",
    "t lierc4ore": "therefore",
    "thest.": "these",
    "stiiiiiili. arid": "stimuli, and",
    "synaptrc": "synaptic",
    "rnark": "mark",
    "t,hr": "the",
    "elect,rornagnetic": "electromagnetic",
    "t,ime": "time",
    "arid": "and",
    "udder": "adder",
    "nom": "From",
    "nith thrl strncturc": "with the structure",
    "ueq": "very",
    "autornatrc": "automatic",
    "compvtzng": "computing",
    "l09iral": "logical",
    "thew concvpts niay": "these concepts may",
    "automatzc computzng": "automatic computing",
    "(iisuall?": "(usually",
    "c.ornposite) devicr.": "composite) device,",
    "considrrablr": "considerable",
    "solvc": "solve",
    "part,ial": "partial",
    "indepcndent": "independent",
    "minierically.": "numerically.",
    "instruct,ions": "instructions",
    "opclration": "operation",
    "includr": "include",
    "inforniation": "information",
    "occnr iri": "occur in",
    "somc": "some",
    "vitiat,e": "vitiate",
    "arzthmetzcal": "arithmetical",
    "speczfic": "specific",
    "elastzc,": "elastic,",
    "oftintermediate": "of intermediate",
    "t hirtl rrbniark:": "third remark:",
    "colisiderable nienioIy. I~Iiik": "considerable memory. While",
    "ineiiiory": "memory",
    "whirh": "which",
    "solnewhat": "somewhat",
    "iievertlieless teniptiiig": "nevertheless tempting",
    "entirc nicniory": "entire memory",
    "csveii": "even",
    "fniict ions": "functions",
    "ahove. ‘This": "above. This",
    "\\vi11 bc corisidrred": "will be considered",
    "rrirrr~oi.,y ronstitutes": "memory constitutes",
    "thr7d speczfic": "third specific",
    "(togcrher": "(together",
    "nssoriatirlp": "associative",
    "ncrvous": "nervous",
    "uflerent": "afferent",
    "rrrotor": "motor",
    "eflerent": "efferent",
    "Thesc arr": "These are",
    "iiipt": "input",
    "nunierical": "numerical",
    "part,s": "parts",
    "inlist": "must",
    "effwtcd": "effected",
    "origiual": "original",
    "uiean": "mean",
    "inore": "more",
    "hunlan": "human",
    "recordang": "recording",
    "devzce:": "device:",
    "First Draft of H Report on the EDVAC 3": "",
    "To sun up": "To sum up"
}
_MISREAD = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(_EDVAC, key=len, reverse=True))) + r")(?!\w)")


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
    boundaries = work["sections"]
    edvac = "EDVAC" in work["title"]
    active = None
    for page in range(boundaries[0][1], boundaries[-1][1] + 1 if work["stop"] else len(pdf.pages) + 1):
        text = pdf.pages[page-1].extract_text()
        if edvac:
            text = _MISREAD.sub(lambda m: _EDVAC[m[0]], text)
        text = re.sub(r"(?m)^\s*(?:\d+\s+)?First Draft of a Report on the EDVAC[^\n]*\n", "", text)
        text = re.sub(r"(?m)^\s*\d+\s*$", "", text)
        for number, start in boundaries:
            if start != page:
                continue
            prefix = rf"{number}\.1" if edvac else rf"{number}\."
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
    (ROOT / "chapters.json.gz").write_bytes(gzip.compress(raw, mtime=0))
    print(len(docs), "sources", sum(map(len, docs)), "passages", checksum)


if __name__ == "__main__":
    main()
