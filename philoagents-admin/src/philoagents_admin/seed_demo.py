"""Deterministic synthetic dataset generator for local testing and UI preview.

Never used in production. Covers all 12 philosophers, touch/desktop devices,
multiple visits, cross-day retention (D1/D3/D7), failures, cards/sharing,
WebSocket latency, HTTP fallbacks (no first_ms), FPS, and SQLite budget rows.
"""

from __future__ import annotations

import hashlib
import random
from datetime import date, datetime, time, timedelta, timezone

from .cast import PHILOSOPHER_IDS
from .stats_bridge import TZ

_WEIGHTS = [
    22,  # socrates
    14,  # plato
    10,  # aristotle
    13,  # confucius
    8,  # newton
    7,  # hegel
    12,  # marx
    15,  # nietzsche
    11,  # turing
    7,  # von-neumann
    9,  # kant
    8,  # keynes
]


def generate_demo_data(
    today: date | None = None, seed: int = 20261227, days: int = 30
) -> tuple[list[dict], dict[str, int]]:
    rng = random.Random(seed)
    now_sh = datetime.now(TZ)
    anchor_today = today or now_sh.date()
    start_day = anchor_today - timedelta(days=days - 1)
    events: list[dict] = []
    budget: dict[str, int] = {}

    def make_actor(idx: int) -> str:
        return hashlib.sha256(f"demo-actor-{seed}-{idx}".encode()).hexdigest()

    def ts(day: date, hour: int, minute: int, second: int = 0) -> datetime:
        dt = datetime.combine(day, time(hour, minute, second), TZ)
        if day == anchor_today and dt > now_sh:
            # Keep synthetic today events strictly in the past relative to current time.
            delta_s = max(
                30, int((now_sh - datetime.combine(day, time.min, TZ)).total_seconds())
            )
            dt = datetime.combine(day, time.min, TZ) + timedelta(
                seconds=rng.randint(0, delta_s)
            )
        return dt.astimezone(timezone.utc)

    actor_seq = 0
    active_cohort_pool: list[tuple[str, str, date]] = []

    for offset in range(days):
        cur_day = start_day + timedelta(days=offset)
        # Mild growth curve across the 30 days.
        new_count = rng.randint(10, 18) + (offset // 6) * 2
        if cur_day.weekday() >= 5:
            new_count += 5
        day_actors: list[tuple[str, str]] = []

        # Returning actors from previous cohorts (simulating realistic D1/D3/D7 retention).
        for actor, dev, first_d in active_cohort_pool:
            age = (cur_day - first_d).days
            prob = (
                0.28
                if age == 1
                else (0.14 if age == 3 else (0.09 if age == 7 else 0.03))
            )
            if rng.random() < prob:
                day_actors.append((actor, dev))

        for _ in range(new_count):
            actor_seq += 1
            actor = make_actor(actor_seq)
            dev = "touch" if rng.random() < 0.62 else "desktop"
            active_cohort_pool.append((actor, dev, cur_day))
            day_actors.append((actor, dev))

        day_replies = 0
        for actor, dev in day_actors:
            visits_today = 2 if rng.random() < 0.16 else 1
            for _v in range(visits_today):
                visit = f"visit-{len(events)}"
                hour = rng.choices(
                    list(range(24)),
                    weights=[
                        1,
                        1,
                        1,
                        0,
                        0,
                        0,
                        1,
                        2,
                        4,
                        5,
                        6,
                        7,
                        8,
                        7,
                        6,
                        6,
                        7,
                        8,
                        10,
                        12,
                        13,
                        12,
                        8,
                        4,
                    ],
                )[0]
                minute = rng.randint(0, 50)
                t0 = ts(cur_day, hour, minute)
                events.append(
                    {
                        "actor": actor,
                        "visit": visit,
                        "at": t0,
                        "name": "enter",
                        "device": dev,
                    }
                )
                # FPS sample (~78% of visits stay roaming 5s+).
                if rng.random() < 0.78:
                    fps_val = (
                        max(14, min(60, int(rng.gauss(39, 10))))
                        if dev == "touch"
                        else max(28, min(144, int(rng.gauss(60, 16))))
                    )
                    events.append(
                        {
                            "actor": actor,
                            "visit": visit,
                            "at": t0 + timedelta(seconds=6),
                            "name": "fps",
                            "device": dev,
                            "fps": fps_val,
                        }
                    )
                if rng.random() < 0.86:
                    # Pick 1–3 philosophers to talk to.
                    sp_count = rng.choices([1, 2, 3], weights=[68, 24, 8])[0]
                    chosen = []
                    while len(chosen) < sp_count:
                        c = rng.choices(PHILOSOPHER_IDS, weights=_WEIGHTS)[0]
                        if c not in chosen:
                            chosen.append(c)
                    cursor = t0 + timedelta(seconds=12)
                    for sp in chosen:
                        events.append(
                            {
                                "actor": actor,
                                "visit": visit,
                                "at": cursor,
                                "name": "opened",
                                "device": dev,
                                "speaker": sp,
                            }
                        )
                        if rng.random() < 0.84:
                            # Vary engagement depth per philosopher so scatter plot shows real contrast.
                            deep_bonus = (
                                0.08
                                if sp in {"socrates", "nietzsche", "marx", "turing"}
                                else 0.0
                            )
                            r_roll = rng.random()
                            if r_roll < 0.14 + deep_bonus:
                                n_turns = rng.randint(10, 22)
                            elif r_roll < 0.42:
                                n_turns = rng.randint(3, 9)
                            elif r_roll < 0.72:
                                n_turns = rng.randint(2, 3)
                            else:
                                n_turns = 1
                            for _turn in range(n_turns):
                                cursor = cursor + timedelta(seconds=rng.randint(18, 45))
                                if rng.random() < 0.04:
                                    events.append(
                                        {
                                            "actor": actor,
                                            "visit": visit,
                                            "at": cursor,
                                            "name": "failure",
                                            "device": dev,
                                            "speaker": sp,
                                        }
                                    )
                                    continue
                                ev = {
                                    "actor": actor,
                                    "visit": visit,
                                    "at": cursor,
                                    "name": "reply",
                                    "device": dev,
                                    "speaker": sp,
                                }
                                # ~6% HTTP fallback (no first_ms sample).
                                if rng.random() >= 0.06:
                                    base_ms = 680 if dev == "desktop" else 760
                                    ms = max(
                                        220,
                                        min(6500, int(rng.lognormvariate(6.65, 0.52))),
                                    )
                                    if ms < 300:
                                        ms = base_ms // 2
                                    ev["first_ms"] = ms
                                events.append(ev)
                                day_replies += 1
                            # Sharing proxy events (no speaker field, matching production schema!).
                            if n_turns >= 2 and rng.random() < 0.24:
                                cursor = cursor + timedelta(seconds=8)
                                events.append(
                                    {
                                        "actor": actor,
                                        "visit": visit,
                                        "at": cursor,
                                        "name": "card",
                                        "device": dev,
                                    }
                                )
                                if rng.random() < 0.62:
                                    events.append(
                                        {
                                            "actor": actor,
                                            "visit": visit,
                                            "at": cursor + timedelta(seconds=3),
                                            "name": "save_click",
                                            "device": dev,
                                        }
                                    )
                                if rng.random() < 0.38:
                                    events.append(
                                        {
                                            "actor": actor,
                                            "visit": visit,
                                            "at": cursor + timedelta(seconds=5),
                                            "name": "share_click",
                                            "device": dev,
                                        }
                                    )
                                    if rng.random() < 0.72:
                                        events.append(
                                            {
                                                "actor": actor,
                                                "visit": visit,
                                                "at": cursor + timedelta(seconds=9),
                                                "name": "share_resolved",
                                                "device": dev,
                                            }
                                        )

        # Keep a handful of recent events in the last 5 minutes for realistic active estimate.
        if cur_day == anchor_today:
            for k in range(3):
                recent_at = (now_sh - timedelta(seconds=30 + k * 55)).astimezone(
                    timezone.utc
                )
                actor = make_actor(9000 + k)
                events.append(
                    {
                        "actor": actor,
                        "visit": f"visit-{len(events)}",
                        "at": recent_at,
                        "name": "enter",
                        "device": "touch" if k < 2 else "desktop",
                    }
                )

        # Synthetic budget usage in 1e-7 CNY (daily limit 100_000_000 = 10 CNY).
        cny = min(9.6, max(0.35, day_replies * 0.018 + rng.uniform(0.4, 1.8)))
        if cur_day == anchor_today:
            cny = 6.42  # Demonstrate caution band (>=60% and <80%) clearly in preview.
        budget[cur_day.isoformat()] = int(round(cny * 10_000_000))

    return events, budget
