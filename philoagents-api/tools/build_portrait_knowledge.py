"""Build supplemental portrait notes. Run with --help from philoagents-api."""

import argparse
import json
from pathlib import Path

import httpx

from philoagents.application.data.portrait_sources import (
    INDEX,
    ArticleClient,
    chunks,
    discover,
    write_json,
)

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "data/portrait_sources.json"
CACHE = ROOT / ".knowledge-cache"


def fetch(client, urls, path):
    parts = {}
    for url in urls:
        for item in chunks(client.fetch(url), url):
            parts.setdefault(item["body"], item)
    if not parts:
        raise ValueError("No configured sources")
    write_json(path, list(parts.values()))
    print(f"{len(parts)} unique chunks -> {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    suggest = commands.add_parser(
        "discover", help="Suggest SEP article URLs for an English name"
    )
    suggest.add_argument("name")
    suggest.add_argument("--refresh", action="store_true")
    sources = json.loads(SOURCES.read_text(encoding="utf-8"))
    for action in ("fetch", "extract", "publish"):
        sub = commands.add_parser(action)
        sub.add_argument("speaker", choices=sorted(sources))
        if action == "fetch":
            sub.add_argument("--refresh", action="store_true", help="Ignore saved HTML")
        if action == "extract":
            sub.add_argument(
                "--start", type=int, default=0, help="First chunk, zero-based"
            )
            sub.add_argument(
                "--limit", type=int, default=1, help="Maximum chunks to process"
            )
        if action == "publish":
            sub.add_argument("draft", type=Path, help="Reviewed JSON file from extract")
            sub.add_argument(
                "--seed", action="store_true", help="Also sync the configured MongoDB"
            )
    args = parser.parse_args()
    if args.action == "discover":
        with httpx.Client(timeout=25) as http:
            client = ArticleClient(http, CACHE, args.refresh)
            print(
                json.dumps(
                    discover(client.fetch(INDEX), args.name),
                    ensure_ascii=False,
                    indent=2,
                )
            )
        return
    speaker = args.speaker
    urls = sources[speaker]
    folder = CACHE / speaker
    path = folder / "chunks.json"
    if args.action == "fetch":
        with httpx.Client(timeout=25) as http:
            fetch(ArticleClient(http, CACHE, args.refresh), urls, path)
        return

    from philoagents.application.data.portrait_notes import extract, publish

    if not path.is_file():
        parser.error(f"Missing source chunks. Run fetch {speaker} first.")
    parts = json.loads(path.read_text(encoding="utf-8"))
    if not parts or any(part["source"] not in urls for part in parts):
        parser.error("Sources changed. Run fetch again.")
    if args.action == "extract":
        if not 0 <= args.start < len(parts) or args.limit < 1:
            parser.error("Invalid --start or --limit")
        draft, calls = extract(
            speaker, parts[args.start : args.start + args.limit], folder
        )
        print(f"{calls} new model calls. Review {draft}")
    else:
        count = publish(speaker, parts, args.draft)
        print(f"Added {count} notes to the local catalog")
        if args.seed:
            from philoagents.application.rag.portrait_knowledge import COLLECTION, seed
            from philoagents.infrastructure.mongo.database import get_database

            db = get_database()
            print(f"Synced {seed(db[COLLECTION])} notes in {db.name}.{COLLECTION}")


if __name__ == "__main__":
    main()
