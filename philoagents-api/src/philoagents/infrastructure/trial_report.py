"""Read-only daily trial report. Run inside the API container."""

import argparse
import json
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from math import ceil

from .analytics import collection

TZ = timezone(timedelta(hours=8))


def summarize(events, target, today):
    visits = defaultdict(set)
    counts = defaultdict(Counter)
    speakers = defaultdict(set)
    turns = Counter()
    timings = []
    samples = []
    for event in events:
        actor, name = event["actor"], event["name"]
        # PyMongo returns naive UTC timestamps by default.
        at = event["at"]
        day = (
            (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).astimezone(TZ).date()
        )
        if name == "enter":
            visits[day].add(actor)
        if day != target:
            continue
        counts[actor][name] += 1
        if name == "reply":
            speakers[actor].add(event["speaker"])
            turns[actor, event["visit"], event["speaker"]] += 1
            if "first_ms" in event:
                timings.append(event["first_ms"])
        if name == "fps" and event["device"] == "touch":
            samples.append(event["fps"])

    players = visits[target]

    def players_with(name):
        return sum(counts[p][name] > 0 for p in players)

    def reached(n):
        return len(
            {p for (p, _, _), total in turns.items() if total >= n and p in players}
        )

    def pct(n, denom):
        return round(n * 100 / denom, 2) if denom else None

    metrics = {
        "opened": players_with("opened"),
        "replied": reached(1),
        "three_turns": reached(3),
        "ten_turns": reached(10),
        "two_speakers": sum(len(speakers[p]) >= 2 for p in players),
        **{
            name: players_with(name)
            for name in (
                "card",
                "save_click",
                "share_click",
                "share_resolved",
                "failure",
            )
        },
    }
    tomorrow = target + timedelta(days=1)
    returned = len(players & visits[tomorrow]) if tomorrow < today else None
    return {
        "day": target.isoformat(),
        "players": len(players),
        "unique": metrics,
        "pct_of_players": {k: pct(v, len(players)) for k, v in metrics.items()},
        "returned_next_day": returned,
        "next_day_pct": pct(returned, len(players)) if returned is not None else None,
        "first_chunk_samples": len(timings),
        "first_chunk_p95_ms": sorted(timings)[ceil(0.95 * len(timings)) - 1]
        if timings
        else None,
        "touch_fps_samples": len(samples),
        "touch_ge_30fps_pct": pct(sum(v >= 30 for v in samples), len(samples)),
    }


def main():
    parser = argparse.ArgumentParser()
    today = datetime.now(TZ).date()
    parser.add_argument(
        "day", type=date.fromisoformat, nargs="?", default=today - timedelta(days=2)
    )
    target = parser.parse_args().day
    if not today - timedelta(days=29) <= target <= today:
        parser.error("Choose a day within the last 30 days")
    start = datetime.combine(target, time.min, TZ)
    rows = collection().find(
        {"at": {"$gte": start, "$lt": start + timedelta(days=2)}}, {"_id": 0}
    )
    print(json.dumps(summarize(rows, target, today), indent=2))


if __name__ == "__main__":
    main()
