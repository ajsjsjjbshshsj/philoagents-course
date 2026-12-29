"""Build the offline lexical supplement, without a chat or embedding service."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path

from philoagents.application.data.portrait_sources import digest
from philoagents.application.data.primary_works import extract

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "src/philoagents/application/rag"


def prepare(cache, manifest):
    works = json.loads((ROOT / "data/primary_works.json").read_bytes())
    documents = []
    for entry in manifest:
        speaker, title = entry["speaker"], entry["title"]
        work, = [w for w in works[speaker] if w["title"] == title]
        url = work["url"]
        ext = "pdf" if url.endswith(".pdf") else "html"
        data = (cache / ext / (digest(url) + "." + ext)).read_bytes()
        material = data if ext == "pdf" else data.decode("utf-8")
        # Do not reuse the sparse vector sampler. Keep every eligible section.
        parts = list(extract(work, material, cache))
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
