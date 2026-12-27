"""Pure stdlib trial statistics helpers shared by CLI reports and the admin API.

No database, LLM, RAG, or game runtime imports belong in this module.
All day boundaries use Asia/Shanghai (UTC+8).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from math import ceil
from typing import Iterable

TZ = timezone(timedelta(hours=8))
RETENTION_DAYS = 30
ACTIVE_WINDOW_MINUTES = 5
FUNNEL_TURN_THRESHOLDS = (1, 3, 5, 10, 20)
EVENT_NAMES = (
    "enter",
    "opened",
    "reply",
    "failure",
    "card",
    "save_click",
    "share_click",
    "share_resolved",
    "fps",
)


def to_shanghai(at: datetime) -> datetime:
    """Convert naive-UTC or tz-aware datetime to Asia/Shanghai."""
    return (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).astimezone(TZ)


def day_bounds_utc(start_day: date, end_day: date) -> tuple[datetime, datetime]:
    """Return [start_utc, end_utc) for inclusive Asia/Shanghai date range."""
    start = datetime.combine(start_day, time.min, TZ).astimezone(timezone.utc)
    end = datetime.combine(end_day + timedelta(days=1), time.min, TZ).astimezone(
        timezone.utc
    )
    return start, end


def pct(num: int | float, denom: int | float, digits: int = 2) -> float | None:
    return round(num * 100 / denom, digits) if denom else None


def percentile(values: list[int | float], q: float) -> int | float | None:
    """Nearest-rank percentile matching trial_report.py (ceil(q * n) - 1)."""
    if not values:
        return None
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, ceil(q * len(ordered)) - 1))
    return ordered[idx]


def median(values: list[int | float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return float(ordered[mid])
    return round((ordered[mid - 1] + ordered[mid]) / 2, 2)


def summarize_day(events: Iterable[dict], target: date, today: date) -> dict:
    """Compute the exact canonical daily summary matching trial_report.py."""
    visits: dict[date, set[str]] = defaultdict(set)
    counts: dict[str, Counter] = defaultdict(Counter)
    speakers: dict[str, set[str]] = defaultdict(set)
    turns: Counter = Counter()
    timings: list[int] = []
    samples: list[int] = []
    for event in events:
        actor, name = event["actor"], event["name"]
        at = to_shanghai(event["at"])
        day = at.date()
        if name == "enter":
            visits[day].add(actor)
        if day != target:
            continue
        counts[actor][name] += 1
        if name == "reply":
            speakers[actor].add(event["speaker"])
            turns[actor, event["visit"], event["speaker"]] += 1
            if "first_ms" in event and event["first_ms"] is not None:
                timings.append(event["first_ms"])
        if (
            name == "fps"
            and event.get("device") == "touch"
            and event.get("fps") is not None
        ):
            samples.append(event["fps"])

    players = visits[target]

    def players_with(name: str) -> int:
        return sum(counts[p][name] > 0 for p in players)

    def reached(n: int) -> int:
        return len(
            {p for (p, _, _), total in turns.items() if total >= n and p in players}
        )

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
        "first_chunk_p95_ms": percentile(timings, 0.95),
        "touch_fps_samples": len(samples),
        "touch_ge_30fps_pct": pct(sum(v >= 30 for v in samples), len(samples)),
    }


def date_list(start_day: date, end_day: date) -> list[date]:
    days = (end_day - start_day).days
    if days < 0:
        raise ValueError("start_day must be <= end_day")
    return [start_day + timedelta(days=i) for i in range(days + 1)]
