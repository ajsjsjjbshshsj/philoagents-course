"""Run the Chinese retrieval probes, or inspect sources for one custom question."""

import argparse
import json
import re

from philoagents.application.rag import english


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--speaker")
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--holdout", action="store_true", help="Run eight extra everyday questions"
    )
    group.add_argument(
        "--primary", action="store_true", help="Run the Keynes / von Neumann probes"
    )
    group.add_argument(
        "--classics",
        action="store_true",
        help="Run fifty questions for the other ten speakers",
    )
    parser.add_argument("--query", help="Use with --speaker to inspect one question")
    args = parser.parse_args()
    if args.query and not args.speaker:
        parser.error("--query requires --speaker")
    english.load_index()
    if args.speaker and args.speaker not in english._index:
        parser.error("No active index for this speaker")
    if args.query:
        for row, score in english.search(args.speaker, args.query):
            print(
                f"{score:.3f} {english.reference(row)} {row['source']}\n{row['text']}\n"
            )
        return
    dataset = "primary_queries.json" if args.primary else "english_queries.json"
    if args.classics:
        dataset = "classics_queries.json"
    if args.holdout:
        dataset = "primary_holdout.json"
    probes = json.loads((english.ROOT / "data" / dataset).read_bytes())
    if args.speaker:
        probes = [q for q in probes if q["speaker"] == args.speaker]
    if not probes:
        parser.error("No probes for this speaker in this set")
    hits = returned = recorded_hits = primary_hits = 0
    for q in probes:
        results = english.search(q["speaker"], q["query"])
        assert all(
            r["philosopher_id"] == q["speaker"] and r["language"] == "en"
            for r, _ in results
        )
        ok = any(re.search(q["terms"], r["text"], re.I) for r, _ in results)
        hits += int(ok)
        primary_hits += int(any(row.get("primary") for row, _ in results))
        recorded_hits += int(any(row.get("recorded") for row, _ in results))
        returned += int(bool(results))
        print(
            q["speaker"],
            q["query"],
            "match" if ok else "review",
            *[f"{score:.3f} {english.reference(row)}" for row, score in results],
        )
    print(f"Questions: {len(probes)}, returned: {returned}, keyword in top 2: {hits}")
    print(f"Questions returning primary material: {primary_hits}")
    print(f"Questions returning attributed accounts: {recorded_hits}")
    print("Keyword presence is only a diagnostic. Review the passages for relevance.")


if __name__ == "__main__":
    main()
