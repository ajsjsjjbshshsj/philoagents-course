"""Build the offline lexical supplement, without a chat or embedding service."""

import argparse
import gzip
import hashlib
import json
import re
from pathlib import Path

from philoagents.application.data.portrait_sources import digest
from philoagents.application.data.primary_works import extract

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "src/philoagents/application/rag"


def reflow(parts):
    """Move word-boundary breaks to sentence ends, preserving edition and page."""
    groups = []
    for part in parts:
        if (groups and groups[-1]["section"] == part["section"]
                and groups[-1].get("page") == part.get("page")
                and not re.search(r"""[.!?]['"’”)]*$""", groups[-1]["text"])):
            groups[-1]["text"] += " " + part["text"]
        else:
            groups.append(part.copy())
    for part in groups:
        text = part["text"]
        while len(text) > 1240:
            ends = [m.end() for m in re.finditer(r"""[.!?]['"’”)]*(?=\s)""", text)
                    if 450 <= m.end() <= 1240]
            end = ends[-1] if ends else text.rfind(" ", 0, 1240)
            if end < 1:
                end = 1240
            yield dict(part, text=text[:end])
            text = text[end:].lstrip()
        if text:
            yield dict(part, text=text)


def selections(parts):
    """Keep a short complete illustrative sentence per selected PDF page."""
    seen = set()
    for part in parts:
        page = part["page"]
        if page in seen:
            continue
        sentences = re.split(r"(?<=[.!?])\s+", part["text"])[1:-1]
        sentences = [s for s in sentences if 95 <= len(s) <= 255 and s[0].isupper()
                     and sum(c.isalpha() for c in s) / len(s) > 0.72
                     and not re.search(r"[|{}=<>]|\d{3}", s)]
        if sentences:
            seen.add(page)
            yield dict(part, text=max(sentences, key=len))


def prepare(cache, manifest):
    works = json.loads((ROOT / "data/primary_works.json").read_bytes())
    documents = []
    for entry in manifest:
        speaker, title = entry["speaker"], entry["title"]
        work, = [w for w in works[speaker] if w["title"] == title]
        work = {**work, **{k: entry[k] for k in ("pages", "chapters") if k in entry}}
        url = work["url"]
        ext = "pdf" if url.endswith(".pdf") else "html"
        data = (cache / ext / (digest(url) + "." + ext)).read_bytes()
        material = data if ext == "pdf" else data.decode("utf-8")
        # Do not reuse the sparse vector sampler. Keep every eligible section.
        parts = reflow(extract(work, material, cache))
        parts = list(selections(parts) if entry.get("selections") else parts)
        if not parts:
            raise ValueError(f"Empty source: {title}")
        for part in parts:
            if "*** END OF" in part["text"] or "Project Gutenberg License" in part["text"]:
                raise ValueError(f"Unexpected footer: {title}")
        entry.update(source=url, sha256=hashlib.sha256(data).hexdigest(), count=len(parts))
        documents.append(parts)
    return documents


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=ROOT / ".knowledge-cache")
    args = parser.parse_args()
    catalog = OUTPUT / "library.json"
    manifest = json.loads(catalog.read_bytes())["works"]
    books = prepare(args.cache, manifest)
    raw = json.dumps(books, ensure_ascii=False, separators=(",", ":")).encode()
    result = dict(sha256=hashlib.sha256(raw).hexdigest(), works=manifest)
    (OUTPUT / "library.json.gz").write_bytes(gzip.compress(raw, mtime=0))
    catalog.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    print(len(books), "works,", sum(map(len, books)), "passages")


if __name__ == "__main__":
    main()
