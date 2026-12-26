"""Build an incremental English index for the portrait cast without using a chat model."""

import argparse
import json
import re
import httpx
from pymongo import ReplaceOne
from philoagents.application.data.primary_works import excerpts
from philoagents.application.data.portrait_sources import ArticleClient, chunks, digest
from philoagents.application.rag import english
from philoagents.infrastructure.mongo.database import get_database


def relevant(speaker, part):
    section = part["section"].lower()
    if section in {
        "notes",
        "glossary",
        "citation",
        "acknowledgments",
        "acknowledgements",
        "references",
        "bibliography",
    }:
        return False
    if part["source"].endswith("/1844/manuscripts/labour.htm"):
        return section == "estranged labour" and "\ufffd" not in part["body"]
    if part["source"].endswith("/1867-c1/ch24.htm"):
        return (
            section.startswith("separation of surplus-value")
            and "\ufffd" not in part["body"]
        )
    if speaker == "von-neumann":
        # Both articles also cover many topics unrelated to his work.
        if part["source"].endswith("/turing-machine/"):
            return "modern computer" in section
        return bool(
            re.search(r"von neumann|minimax|zero.sum|two.person", part["body"], re.I)
        )
    if speaker == "socrates" and part["source"].endswith("/plato-ethics-shorter/"):
        return bool(re.search(r"elenchus|socrates|socratic", part["body"], re.I))
    return True


def passages(client, speaker, urls):
    docs = {}
    for url in urls:
        count = 0
        for part in chunks(client.fetch(url), url, limit=1100):
            text = part["body"]
            if not relevant(speaker, part) or len(re.findall("[a-zA-Z]", text)) < 50:
                continue
            count += 1
            row = dict(
                philosopher_id=speaker,
                model=english.MODEL,
                language="en",
                source=url,
                title=part["title"],
                section=part["section"],
                text=text,
            )
            key = digest(json.dumps(row, sort_keys=True))
            docs.setdefault(text, dict(_id=key, **row))
        if not count:
            raise ValueError(f"No eligible passages from {url}")
    return list(docs.values())


def primary_passages(client, speaker, works):
    docs = {}
    for work in works:
        url = work["url"]
        parts = list(excerpts(work, client.fetch(url), english.CACHE))
        if not parts:
            raise ValueError(f"No usable text for {url}")
        for part in parts:
            row = dict(
                philosopher_id=speaker,
                model=english.MODEL,
                language="en",
                source=url,
                title=work["title"],
                primary=not work.get("summary", False),
                **part,
            )
            if work.get("recorded"):
                row.update(recorded=True, primary=False)
            if work.get("ocr"):
                row["ocr"] = True
            if "authors" in work:
                row["authors"] = work["authors"]
            key = digest(json.dumps(row, sort_keys=True))
            docs.setdefault(
                " ".join(row["text"].casefold().split()), dict(_id=key, **row)
            )
    return list(docs.values())


def seed(db, speaker, docs, batch_size):
    if not docs or any(d["philosopher_id"] != speaker for d in docs):
        raise ValueError("Expected nonempty speaker-specific documents")
    collection = db[english.COLLECTION]
    ids = [row["_id"] for row in docs]
    existing = set(
        collection.distinct(
            "_id",
            {
                "_id": {"$in": ids},
                "model": english.MODEL,
                "embedding": {"$size": english.DIM},
            },
        )
    )
    pending = sorted(
        (r for r in docs if r["_id"] not in existing), key=lambda d: len(d["text"])
    )
    for start in range(0, len(pending), batch_size):
        rows = pending[start : start + batch_size]
        vectors = english.encode(
            [r["section"] + "\n" + r["text"] for r in rows], batch_size
        )
        collection.bulk_write(
            [
                ReplaceOne(
                    {"_id": r["_id"]}, dict(r, embedding=v.tolist()), upsert=True
                )
                for r, v in zip(rows, vectors, strict=True)
            ]
        )
        if (start // batch_size + 1) % 10 == 0:
            print(speaker, start + len(rows), "/", len(pending), flush=True)
    # Switch to the new set only after every batch has succeeded.
    db[english.COLLECTION + "_active"].replace_one(
        {"_id": speaker},
        {"_id": speaker, "model": english.MODEL, "ids": ids},
        upsert=True,
    )
    return len(pending)


def main():
    sources = json.loads((english.ROOT / "data/portrait_sources.json").read_bytes())
    works = json.loads((english.ROOT / "data/primary_works.json").read_bytes())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("speaker", choices=["all", *sources])
    parser.add_argument("--refresh", action="store_true", help="Refresh cached HTML")
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument(
        "--dry-run", action="store_true", help="Prepare and count passages only"
    )
    args = parser.parse_args()
    if args.batch_size < 1:
        parser.error("Expected positive batch size")
    speakers = list(sources) if args.speaker == "all" else [args.speaker]
    db = None if args.dry_run else get_database()
    with httpx.Client(timeout=25) as http:
        client = ArticleClient(http, english.CACHE, args.refresh)
        for speaker in speakers:
            docs = passages(client, speaker, sources[speaker])
            docs.extend(primary_passages(client, speaker, works.get(speaker, [])))
            print(speaker, len(docs), "passages", flush=True)
            if db is not None:
                count = seed(db, speaker, docs, args.batch_size)
                print(speaker, count, "encoded", flush=True)


if __name__ == "__main__":
    main()
