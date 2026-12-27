"""Aggregate-only analytics engine for all six dashboard pages.

Privacy guarantee: never returns actor hashes, visit IDs, raw event IDs,
player IDs, IP addresses, user agents, or chat messages.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from typing import Iterable

from .cast import PHILOSOPHER_MAP, PHILOSOPHERS, avatar_path
from .stats_bridge import (
    ACTIVE_WINDOW_MINUTES,
    FUNNEL_TURN_THRESHOLDS,
    date_list,
    median,
    pct,
    percentile,
    summarize_day,
    to_shanghai,
)


class _Normalized(list):
    """One request-scoped, projected event list shared across all views."""


def _norm_events(events: Iterable[dict]) -> list[dict]:
    """Normalize event timestamps to Asia/Shanghai once and drop malformed rows."""
    if isinstance(events, _Normalized):
        return events
    out = _Normalized()
    for ev in events:
        actor = ev.get("actor")
        name = ev.get("name")
        at = ev.get("at")
        if not actor or not name or not isinstance(at, datetime):
            continue
        sh_at = to_shanghai(at)
        out.append(
            {
                "actor": actor,
                "visit": str(ev.get("visit", "")),
                "name": name,
                "device": ev.get("device")
                if ev.get("device") in ("touch", "desktop")
                else "desktop",
                "speaker": ev.get("speaker"),
                "first_ms": ev.get("first_ms"),
                "fps": ev.get("fps"),
                "at": sh_at,
                "day": sh_at.date(),
                "hour": sh_at.hour,
            }
        )
    return out


def _range_events(norm: list[dict], start_day: date, end_day: date) -> list[dict]:
    return [e for e in norm if start_day <= e["day"] <= end_day]


def _compute_period_core(
    norm: list[dict], start_day: date, end_day: date, today: date
) -> dict:
    """Compute core KPIs across [start_day, end_day] using Asia/Shanghai days."""
    entered: set[str] = set()
    counts: dict[str, Counter] = defaultdict(Counter)
    speakers_by_actor: dict[str, set[str]] = defaultdict(set)
    turns: Counter = Counter()
    timings: list[int] = []
    touch_fps: list[int] = []

    for e in norm:
        day = e["day"]
        if not (start_day <= day <= end_day):
            continue
        actor = e["actor"]
        name = e["name"]
        if name == "enter":
            entered.add(actor)
        counts[actor][name] += 1
        if name == "reply" and e["speaker"] in PHILOSOPHER_MAP:
            speakers_by_actor[actor].add(e["speaker"])
            turns[(actor, e["visit"], e["speaker"], day)] += 1
            if isinstance(e["first_ms"], (int, float)) and e["first_ms"] >= 0:
                timings.append(int(e["first_ms"]))
        if (
            name == "fps"
            and e["device"] == "touch"
            and isinstance(e["fps"], (int, float))
        ):
            touch_fps.append(int(e["fps"]))

    def reached(n: int) -> int:
        return len(
            {
                actor
                for (actor, _, _, _), total in turns.items()
                if total >= n and actor in entered
            }
        )

    def players_with(name: str) -> int:
        return sum(counts[a][name] > 0 for a in entered)

    enter_n = len(entered)
    opened_n = players_with("opened")
    replied_n = reached(1)
    three_n = reached(3)
    ten_n = reached(10)
    card_n = players_with("card")

    # D1 retention averaged by actor-day across observable days in range.
    visits_by_day: dict[date, set[str]] = defaultdict(set)
    for e in norm:
        if e["name"] == "enter":
            visits_by_day[e["day"]].add(e["actor"])
    d1_denom = 0
    d1_num = 0
    for d in date_list(start_day, end_day):
        if d + timedelta(days=1) < today:
            p = visits_by_day[d]
            if p:
                d1_denom += len(p)
                d1_num += len(p & visits_by_day[d + timedelta(days=1)])

    return {
        "players": enter_n,
        "opened": opened_n,
        "replied": replied_n,
        "three_turns": three_n,
        "three_turns_pct": pct(three_n, enter_n),
        "ten_turns": ten_n,
        "ten_turns_pct": pct(ten_n, enter_n),
        "two_speakers": sum(len(speakers_by_actor[a]) >= 2 for a in entered),
        "card": card_n,
        "card_pct": pct(card_n, enter_n),
        "save_click": players_with("save_click"),
        "share_click": players_with("share_click"),
        "share_resolved": players_with("share_resolved"),
        "failure": players_with("failure"),
        "next_day_denom": d1_denom,
        "next_day_num": d1_num,
        "next_day_pct": pct(d1_num, d1_denom) if d1_denom else None,
        "first_chunk_samples": len(timings),
        "first_chunk_p50_ms": percentile(timings, 0.50),
        "first_chunk_p95_ms": percentile(timings, 0.95),
        "touch_fps_samples": len(touch_fps),
        "touch_ge_30fps_pct": pct(sum(v >= 30 for v in touch_fps), len(touch_fps)),
    }


def _delta(current: int | float | None, previous: int | float | None) -> dict:
    if current is None or previous is None:
        return {"value": None, "pct": None, "direction": "flat"}
    diff = round(current - previous, 2)
    rel = round((diff * 100) / previous, 2) if previous else None
    direction = "up" if diff > 0 else ("down" if diff < 0 else "flat")
    return {"value": diff, "pct": rel, "direction": direction}


def _daily_series(
    norm: list[dict], start_day: date, end_day: date, today: date
) -> list[dict]:
    """Canonical per-day series delegating directly to trial_stats.summarize_day."""
    # Pre-group by day (+ next day enter sets already included via norm passed into summarize_day).
    by_day_events: dict[date, list[dict]] = defaultdict(list)
    enters_by_day: dict[date, list[dict]] = defaultdict(list)
    for e in norm:
        by_day_events[e["day"]].append(e)
        if e["name"] == "enter":
            enters_by_day[e["day"]].append(e)
    out = []
    for d in date_list(start_day, end_day):
        subset = by_day_events[d] + enters_by_day[d + timedelta(days=1)]
        row = summarize_day(subset, d, today)
        row["is_today"] = d == today
        out.append(row)
    return out


def _build_funnel(norm: list[dict], start_day: date, end_day: date) -> dict:
    """Both canonical independent funnel (trial_report parity) and strict-order funnel."""
    scoped = _range_events(norm, start_day, end_day)
    entered: set[str] = set()
    opened_any: set[str] = set()
    turns_canonical: Counter = Counter()

    # An opening on a different visit, day or portrait cannot unlock a reply.
    visits = set()
    openings = set()
    replies_by_session: Counter = Counter()

    for e in sorted(scoped, key=lambda x: x["at"]):
        actor, name = e["actor"], e["name"]
        visit = (actor, e["visit"], e["day"])
        key = (*visit, e["speaker"])
        if name == "enter":
            entered.add(actor)
            visits.add(visit)
        elif name == "opened":
            opened_any.add(actor)
            if visit in visits:
                openings.add(key)
        elif name == "reply" and e["speaker"] in PHILOSOPHER_MAP:
            turns_canonical[key] += 1
            if key in openings:
                replies_by_session[key] += 1

    def canonical_stage(n: int) -> int:
        return len(
            {
                a
                for (a, _, _, _), c in turns_canonical.items()
                if c >= n and a in entered
            }
        )

    def strict_stage(n: int) -> int:
        return len({a for (a, _, _, _), c in replies_by_session.items() if c >= n})

    base_n = len(entered)

    def pack_steps(values: list[tuple[str, str, int]]) -> list[dict]:
        steps = []
        prev = None
        for key, label, count in values:
            drop = max(0, prev - count) if prev is not None else 0
            steps.append(
                {
                    "key": key,
                    "label": label,
                    "players": count,
                    "pct_of_enter": pct(count, base_n),
                    "step_conversion_pct": pct(count, prev)
                    if prev is not None
                    else (100.0 if count else None),
                    "drop_off": drop,
                }
            )
            prev = count
        return steps

    canonical_values = [
        ("enter", "进入游戏", base_n),
        ("opened", "打开对话", len(entered & opened_any)),
    ] + [
        (f"turn_{n}", f"完成第 {n} 轮", canonical_stage(n))
        for n in FUNNEL_TURN_THRESHOLDS
    ]

    strict_values = [
        ("enter", "进入游戏", len(entered)),
        ("opened", "打开对话", len({key[0] for key in openings})),
    ] + [
        (f"turn_{n}", f"完成第 {n} 轮", strict_stage(n)) for n in FUNNEL_TURN_THRESHOLDS
    ]

    return {
        "note": "轮数按「同一玩家 + 同一次页面访问 + 同一位哲学家 + 同一北京自然日」内的有效 reply 累计，固定开场不计入轮数。",
        "strict_note": "严格顺序漏斗要求 enter → opened → reply 时间先后成立，避免埋点丢失造成的负流失。",
        "canonical": pack_steps(canonical_values),
        "strict": pack_steps(strict_values),
    }


def _comparable_events(norm, prev_end, end_day, now):
    if end_day != now.date():
        return norm
    return [e for e in norm if e["day"] != prev_end or e["at"].time() <= now.time()]


def _build_philosophers(
    norm: list[dict],
    start_day: date,
    end_day: date,
    prev_start: date,
    prev_end: date,
    base_prefix: str,
    now_sh: datetime,
) -> list[dict]:
    def collect(s: date, e: date, events) -> dict:
        opened: dict[str, set[str]] = defaultdict(set)
        replied: dict[str, set[str]] = defaultdict(set)
        turns: dict[str, Counter] = defaultdict(Counter)
        total_replies: Counter = Counter()
        total_failures: Counter = Counter()
        timings: dict[str, list[int]] = defaultdict(list)
        daily_turns: dict[str, Counter] = defaultdict(Counter)
        daily_players: dict[str, dict[date, set[str]]] = defaultdict(
            lambda: defaultdict(set)
        )

        for ev in events:
            if not (s <= ev["day"] <= e):
                continue
            sp = ev["speaker"]
            if sp not in PHILOSOPHER_MAP:
                continue
            actor = ev["actor"]
            if ev["name"] == "opened":
                opened[sp].add(actor)
            elif ev["name"] == "reply":
                replied[sp].add(actor)
                total_replies[sp] += 1
                turns[sp][(actor, ev["visit"], ev["day"])] += 1
                daily_turns[sp][ev["day"]] += 1
                daily_players[sp][ev["day"]].add(actor)
                if isinstance(ev["first_ms"], (int, float)) and ev["first_ms"] >= 0:
                    timings[sp].append(int(ev["first_ms"]))
            elif ev["name"] == "failure":
                total_failures[sp] += 1
        return {
            "opened": opened,
            "replied": replied,
            "turns": turns,
            "total_replies": total_replies,
            "total_failures": total_failures,
            "timings": timings,
            "daily_turns": daily_turns,
            "daily_players": daily_players,
        }

    cur = collect(start_day, end_day, norm)
    prv = collect(
        prev_start, prev_end, _comparable_events(norm, prev_end, end_day, now_sh)
    )
    comparable = prev_start >= now_sh.date() - timedelta(days=29)
    days = date_list(start_day, end_day)
    rows = []
    for meta in PHILOSOPHERS:
        pid = meta["id"]
        opened_n = len(cur["opened"][pid])
        replied_n = len(cur["replied"][pid])
        total_turns = cur["total_replies"][pid]
        session_counts = list(cur["turns"][pid].values())
        avg_turns = (
            round(sum(session_counts) / len(session_counts), 2)
            if session_counts
            else None
        )
        three_n = len({a for (a, _, _), c in cur["turns"][pid].items() if c >= 3})
        ten_n = len({a for (a, _, _), c in cur["turns"][pid].items() if c >= 10})
        failures_n = cur["total_failures"][pid]
        attempts_n = total_turns + failures_n
        p_replied_n = len(prv["replied"][pid])
        p_ten_n = len({a for (a, _, _), c in prv["turns"][pid].items() if c >= 10})
        p_ten_pct = pct(p_ten_n, p_replied_n)
        ten_pct = pct(ten_n, replied_n)
        rows.append(
            {
                "id": pid,
                "zh": meta["zh"],
                "name": meta["name"],
                "avatar": avatar_path(pid, base_prefix),
                "opened_players": opened_n,
                "replied_players": replied_n,
                "total_replies": total_turns,
                "avg_turns_per_session": avg_turns,
                "three_turn_players": three_n,
                "three_turn_pct": pct(three_n, replied_n),
                "ten_turn_players": ten_n,
                "ten_turn_pct": ten_pct,
                "first_chunk_samples": len(cur["timings"][pid]),
                "first_chunk_p50_ms": percentile(cur["timings"][pid], 0.50),
                "first_chunk_p95_ms": percentile(cur["timings"][pid], 0.95),
                "failure_events": failures_n,
                "attempt_events": attempts_n,
                "failure_rate_pct": pct(failures_n, attempts_n) if attempts_n else None,
                "low_sample": replied_n < 10,
                "delta_replied_players": _delta(
                    replied_n, p_replied_n if comparable else None
                ),
                "delta_ten_turn_pct": _delta(
                    ten_pct, p_ten_pct if comparable else None
                ),
                "trend": [
                    {
                        "day": d.isoformat(),
                        "players": len(cur["daily_players"][pid][d]),
                        "replies": cur["daily_turns"][pid][d],
                    }
                    for d in days
                ],
            }
        )
    rows.sort(
        key=lambda r: (r["replied_players"], r["total_replies"], r["opened_players"]),
        reverse=True,
    )
    return rows


def _build_histogram(
    values: list[int], buckets: list[tuple[str, int, int | None]]
) -> list[dict]:
    out = []
    for label, lo, hi in buckets:
        if hi is None:
            cnt = sum(v >= lo for v in values)
        else:
            cnt = sum(lo <= v < hi for v in values)
        out.append({"label": label, "count": cnt, "pct": pct(cnt, len(values))})
    return out


def build_overview(
    raw_events: Iterable[dict],
    start_day: date,
    end_day: date,
    now_utc: datetime,
    budget_summary: dict,
    behavior: dict,
    cast: dict,
) -> dict:
    norm = _norm_events(raw_events)
    now_sh = to_shanghai(now_utc)
    today = now_sh.date()
    yesterday = today - timedelta(days=1)
    span = (end_day - start_day).days + 1
    prev_end = start_day - timedelta(days=1)
    prev_start = prev_end - timedelta(days=span - 1)

    cur_core = _compute_period_core(norm, start_day, end_day, today)
    comparable = prev_start >= today - timedelta(days=29)
    previous = _comparable_events(norm, prev_end, end_day, now_sh)
    prv_core = _compute_period_core(previous, prev_start, prev_end, today)
    daily = _daily_series(norm, start_day, end_day, today)
    today_summary = summarize_day(norm, today, today)

    # Same-time-of-day comparison for today vs yesterday so partial today is not compared to full 24h.
    cutoff_time = now_sh.time()
    today_so_far_events = [e for e in norm if e["day"] == today]
    yesterday_same_time = [
        e for e in norm if e["day"] == yesterday and e["at"].time() <= cutoff_time
    ]
    yesterday_same_enter = len(
        {e["actor"] for e in yesterday_same_time if e["name"] == "enter"}
    )
    today_enter = today_summary["players"]

    # Active players estimate: distinct actors with ANY event within last 5 minutes.
    active_cutoff = now_sh - timedelta(minutes=ACTIVE_WINDOW_MINUTES)
    active_est = len({e["actor"] for e in norm if active_cutoff <= e["at"] <= now_sh})

    funnel = behavior["funnel"]["strict"]
    philosophers = cast["philosophers"]

    kpis = [
        {
            "key": "today_players",
            "label": "今日参与玩家",
            "value": today_enter,
            "unit": "人",
            "delta": _delta(today_enter, yesterday_same_enter),
            "compare_note": f"对比昨日截至 {cutoff_time.strftime('%H:%M')}（{yesterday_same_enter} 人）",
            "sparkline": [d["players"] for d in daily],
            "tooltip": "今日北京时间零点起同意统计并触发 enter 的去重玩家数。",
        },
        {
            "key": "active_5m",
            "label": "近 5 分钟活跃估算",
            "value": active_est,
            "unit": "人",
            "delta": {"value": None, "pct": None, "direction": "flat"},
            "compare_note": "基于事件时间窗口，非实时在线人数",
            "sparkline": [d["players"] for d in daily[-7:]],
            "tooltip": "最近 5 分钟内有任何上报事件的去重玩家数估算。",
        },
        {
            "key": "replied",
            "label": "完成首轮对话",
            "value": cur_core["replied"],
            "unit": "人",
            "delta": _delta(cur_core["replied"], prv_core["replied"]),
            "compare_note": f"对比上一周期（{prv_core['replied']} 人）",
            "sparkline": [d["unique"]["replied"] for d in daily],
            "tooltip": "区间内进入游戏并至少收到 1 轮非空回复的去重人数。",
        },
        {
            "key": "three_turns_pct",
            "label": "三轮对话转化率",
            "value": cur_core["three_turns_pct"],
            "unit": "%",
            "delta": _delta(cur_core["three_turns_pct"], prv_core["three_turns_pct"]),
            "compare_note": f"{cur_core['three_turns']} / {cur_core['players']} 人",
            "sparkline": [d["pct_of_players"]["three_turns"] for d in daily],
            "tooltip": "同一次访问、同一位哲学家、同一天完成至少 3 轮有效回复的玩家占 enter 比例。",
        },
        {
            "key": "ten_turns_pct",
            "label": "十轮对话转化率",
            "value": cur_core["ten_turns_pct"],
            "unit": "%",
            "delta": _delta(cur_core["ten_turns_pct"], prv_core["ten_turns_pct"]),
            "compare_note": f"{cur_core['ten_turns']} / {cur_core['players']} 人",
            "sparkline": [d["pct_of_players"]["ten_turns"] for d in daily],
            "tooltip": "核心目标：同一次访问、同一角色、同一天聊满至少 10 轮的玩家占比。",
        },
        {
            "key": "next_day_pct",
            "label": "次日留存率 D1",
            "value": cur_core["next_day_pct"],
            "unit": "%",
            "delta": _delta(cur_core["next_day_pct"], prv_core["next_day_pct"]),
            "compare_note": (
                f"已观测 {cur_core['next_day_num']} / {cur_core['next_day_denom']} 人次"
                if cur_core["next_day_denom"]
                else "次日尚未结束，待观察"
            ),
            "sparkline": [d["next_day_pct"] for d in daily],
            "tooltip": "核心目标：当日参与者次日再次同意并 enter 的比例；未满次日显示待观察。",
        },
        {
            "key": "card_pct",
            "label": "石板生成率",
            "value": cur_core["card_pct"],
            "unit": "%",
            "delta": _delta(cur_core["card_pct"], prv_core["card_pct"]),
            "compare_note": f"{cur_core['card']} / {cur_core['players']} 人",
            "sparkline": [d["pct_of_players"]["card"] for d in daily],
            "tooltip": "核心目标：区间内成功生成至少一次对话石板的玩家占 enter 比例。",
        },
        {
            "key": "budget_today",
            "label": "今日模型预算",
            "value": budget_summary["today"]["used_cny"]
            if budget_summary["today"]["has_record"]
            else None,
            "unit": "元",
            "delta": {"value": None, "pct": None, "direction": "flat"},
            "compare_note": (
                f"上限 {budget_summary['daily_limit_cny']:.2f} 元 · 已用 {budget_summary['today']['used_pct']:.1f}%"
                if budget_summary["today"]["has_record"]
                else (budget_summary["error"] or "今日暂无账本记录")
            ),
            "sparkline": [r["used_cny"] for r in budget_summary["trend_7d"]],
            "status": budget_summary["today"]["status"]
            if budget_summary["today"]["has_record"]
            else "no_data",
            "tooltip": "来自 /ledger/daily.sqlite 只读账本，覆盖全部受管调用并包含预占。",
        },
    ]

    for item in kpis:
        if not comparable and item["key"] not in {
            "today_players",
            "active_5m",
            "budget_today",
        }:
            item["delta"] = _delta(None, None)
            if item["key"] == "replied":
                item["compare_note"] = "上一周期超出统计窗口"
        if item["key"] == "next_day_pct" and end_day >= yesterday:
            item["delta"] = _delta(None, None)
        if item["key"] == "active_5m":
            item["sparkline"] = [
                len(
                    {
                        e["actor"]
                        for e in norm
                        if now_sh - timedelta(minutes=i + 5)
                        < e["at"]
                        <= now_sh - timedelta(minutes=i)
                    }
                )
                for i in range(30, -1, -5)
            ]
        if item["key"] == "today_players":
            item["sparkline"] = [
                len(
                    {
                        e["actor"]
                        for e in today_so_far_events
                        if e["name"] == "enter" and e["hour"] <= h
                    }
                )
                for h in range(now_sh.hour + 1)
            ]
    return {
        "range": {
            "start": start_day.isoformat(),
            "end": end_day.isoformat(),
            "prev_start": prev_start.isoformat(),
            "prev_end": prev_end.isoformat(),
            "includes_today": end_day >= today,
        },
        "updated_at": now_sh.isoformat(),
        "sample_size": cur_core["players"],
        "event_count": len(_range_events(norm, start_day, end_day)),
        "today_so_far_events": len(today_so_far_events),
        "partial_day_note": (
            f"今日数据统计截至北京时间 {cutoff_time.strftime('%H:%M')}；与昨日对比采用同期时间窗口。"
            if end_day >= today
            else None
        ),
        "kpis": kpis,
        "daily": daily,
        "funnel": funnel,
        "top_philosophers": philosophers[:8],
        "latency_trend": [
            {
                "day": d["day"],
                "p95_ms": d["first_chunk_p95_ms"],
                "samples": d["first_chunk_samples"],
            }
            for d in daily
        ],
        "budget": budget_summary,
    }


def build_behavior(
    raw_events: Iterable[dict],
    start_day: date,
    end_day: date,
    now_utc: datetime,
) -> dict:
    norm = _norm_events(raw_events)
    now_sh = to_shanghai(now_utc)
    scoped = _range_events(norm, start_day, end_day)
    funnel = _build_funnel(norm, start_day, end_day)

    session_turns: Counter = Counter()
    actor_speakers: dict[str, set[str]] = defaultdict(set)
    actor_replies = Counter()
    entered_by_device: dict[str, set[str]] = defaultdict(set)
    turns_by_actor_device: dict[str, Counter] = defaultdict(Counter)
    heatmap: Counter = Counter()

    for e in scoped:
        actor = e["actor"]
        dev = e["device"]
        if e["name"] == "enter":
            entered_by_device[dev].add(actor)

        heatmap[(e["day"].isoformat(), e["hour"])] += 1
        if e["name"] == "reply" and e["speaker"] in PHILOSOPHER_MAP:
            session_turns[(actor, e["visit"], e["speaker"], e["day"])] += 1
            actor_speakers[actor].add(e["speaker"])
            actor_replies[actor] += 1
            turns_by_actor_device[dev][(actor, e["visit"], e["speaker"], e["day"])] += 1

    all_counts = list(session_turns.values())
    entered_all = entered_by_device["touch"] | entered_by_device["desktop"]
    replied_actors = set(actor_replies) & entered_all
    one_turn_only = sum(c == 1 for c in all_counts)
    two_plus_speakers = sum(len(actor_speakers[a]) >= 2 for a in entered_all)

    dist_buckets = _build_histogram(
        all_counts,
        [
            ("1 轮", 1, 2),
            ("2 轮", 2, 3),
            ("3–4 轮", 3, 5),
            ("5–9 轮", 5, 10),
            ("10–19 轮", 10, 20),
            ("20+ 轮", 20, None),
        ],
    )

    device_compare = []
    for dev, label in (
        ("touch", "触控设备 (touch)"),
        ("desktop", "桌面设备 (desktop)"),
    ):
        p = entered_by_device[dev]
        t = turns_by_actor_device[dev]
        replied_n = len({a for (a, _, _, _) in t if a in p})
        three_n = len({a for (a, _, _, _), c in t.items() if c >= 3 and a in p})
        ten_n = len({a for (a, _, _, _), c in t.items() if c >= 10 and a in p})
        device_compare.append(
            {
                "device": dev,
                "label": label,
                "players": len(p),
                "replied": replied_n,
                "replied_pct": pct(replied_n, len(p)),
                "three_turns": three_n,
                "three_turns_pct": pct(three_n, len(p)),
                "ten_turns": ten_n,
                "ten_turns_pct": pct(ten_n, len(p)),
            }
        )

    days = [d.isoformat() for d in date_list(start_day, end_day)]
    hourly_cells = [
        [h, di, heatmap[(day_str, h)]]
        for di, day_str in enumerate(days)
        for h in range(24)
    ]

    return {
        "range": {"start": start_day.isoformat(), "end": end_day.isoformat()},
        "updated_at": now_sh.isoformat(),
        "sample_size": len(entered_all),
        "session_samples": len(all_counts),
        "funnel": funnel,
        "turn_stats": {
            "avg_turns": round(sum(all_counts) / len(all_counts), 2)
            if all_counts
            else None,
            "median_turns": median(all_counts),
            "one_turn_only_sessions": one_turn_only,
            "one_turn_only_players": sum(actor_replies[a] == 1 for a in replied_actors),
            "one_turn_only_pct": pct(
                sum(actor_replies[a] == 1 for a in replied_actors), len(replied_actors)
            ),
            "two_speakers_players": two_plus_speakers,
            "two_speakers_pct": pct(two_plus_speakers, len(entered_all)),
            "replied_players": len(replied_actors),
            "distribution": dist_buckets,
        },
        "device_compare": device_compare,
        "device_note": "device 字段仅区分 touch 与 desktop，不能等同于具体手机型号或操作系统。",
        "hourly_heatmap": {
            "days": days,
            "hours": list(range(24)),
            "cells": hourly_cells,
        },
    }


def build_philosophers_page(
    raw_events: Iterable[dict],
    start_day: date,
    end_day: date,
    now_utc: datetime,
    base_prefix: str = "/admin",
) -> dict:
    norm = _norm_events(raw_events)
    now_sh = to_shanghai(now_utc)
    span = (end_day - start_day).days + 1
    prev_end = start_day - timedelta(days=1)
    prev_start = prev_end - timedelta(days=span - 1)
    rows = _build_philosophers(
        norm, start_day, end_day, prev_start, prev_end, base_prefix, now_sh
    )
    sample_size = len(
        {
            e["actor"]
            for e in _range_events(norm, start_day, end_day)
            if e["name"] == "enter"
        }
    )
    return {
        "range": {
            "start": start_day.isoformat(),
            "end": end_day.isoformat(),
            "prev_start": prev_start.isoformat(),
            "prev_end": prev_end.isoformat(),
        },
        "updated_at": now_sh.isoformat(),
        "sample_size": sample_size,
        "philosophers": rows,
        "share_note": "当前 card / save_click / share_click / share_resolved 事件不含 speaker 字段，禁止按角色强行归属分享率。",
        "failure_note": "失败率分母定义为「有效回复次数 + 失败事件次数」；低样本（实际对话人数 < 10）会标记样本不足。",
        "conversion_note": "角色三轮/十轮转化率分母为该角色「实际对话人数（至少 1 轮有效回复）」。",
    }


def build_retention_and_sharing(
    raw_events: Iterable[dict],
    start_day: date,
    end_day: date,
    now_utc: datetime,
) -> dict:
    norm = _norm_events(raw_events)
    now_sh = to_shanghai(now_utc)
    today = now_sh.date()

    visits_by_day: dict[date, set[str]] = defaultdict(set)
    first_seen: dict[str, date] = {}
    for e in sorted(norm, key=lambda x: x["at"]):
        if e["name"] == "enter":
            visits_by_day[e["day"]].add(e["actor"])
            if e["actor"] not in first_seen:
                first_seen[e["actor"]] = e["day"]

    def return_metrics(offset: int) -> dict:
        denom = 0
        num = 0
        series = []
        for d in date_list(start_day, end_day):
            p = visits_by_day[d]
            target_d = d + timedelta(days=offset)
            if target_d < today:
                r = len(p & visits_by_day[target_d]) if p else 0
                denom += len(p)
                num += r
                series.append(
                    {
                        "day": d.isoformat(),
                        "players": len(p),
                        "returned": r,
                        "pct": pct(r, len(p)),
                        "observable": True,
                    }
                )
            else:
                series.append(
                    {
                        "day": d.isoformat(),
                        "players": len(p),
                        "returned": None,
                        "pct": None,
                        "observable": False,
                    }
                )
        return {
            "pct": pct(num, denom) if denom else None,
            "returned": num,
            "base": denom,
            "series": series,
        }

    d1 = return_metrics(1)
    d3 = return_metrics(3)
    d7 = return_metrics(7)

    # First-observed cohort retention within the 30-day window (NOT historical first visit).
    cohorts: dict[date, set[str]] = defaultdict(set)
    for actor, d in first_seen.items():
        if start_day <= d <= end_day:
            cohorts[d].add(actor)
    cohort_rows = []
    for d in date_list(start_day, end_day):
        group = cohorts[d]
        cells = []
        for offset in range(0, 8):
            target_d = d + timedelta(days=offset)
            if target_d < today or (offset == 0 and d <= today):
                r = len(group & visits_by_day[target_d]) if group else 0
                cells.append(
                    {
                        "day_offset": offset,
                        "returned": r,
                        "pct": pct(r, len(group)) if group else None,
                        "observable": True,
                    }
                )
            else:
                cells.append(
                    {
                        "day_offset": offset,
                        "returned": None,
                        "pct": None,
                        "observable": False,
                    }
                )
        cohort_rows.append(
            {"cohort_day": d.isoformat(), "size": len(group), "cells": cells}
        )

    # Revisit heatmap across selected range.
    days = date_list(start_day, end_day)
    revisit_cells = []
    for yi, src_d in enumerate(days):
        base_set = visits_by_day[src_d]
        for xi, dst_d in enumerate(days):
            if dst_d < src_d or dst_d >= today and dst_d != src_d:
                continue
            overlap = len(base_set & visits_by_day[dst_d]) if base_set else 0
            revisit_cells.append(
                [xi, yi, pct(overlap, len(base_set)) if base_set else None]
            )

    # Sharing / stone card proxy metrics.
    scoped = _range_events(norm, start_day, end_day)
    entered = {e["actor"] for e in scoped if e["name"] == "enter"}
    sharing_sets: dict[str, set[str]] = {
        k: set() for k in ("card", "save_click", "share_click", "share_resolved")
    }
    daily_share: dict[date, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    after_card = {"save_click": set(), "share_click": set(), "share_resolved": set()}
    for e in sorted(scoped, key=lambda x: x["at"]):
        action, actor = e["name"], e["actor"]
        if actor in entered and action in after_card:
            parent = "share_click" if action == "share_resolved" else "card"
            if actor in sharing_sets[parent]:
                after_card[action].add(actor)
        if e["name"] in sharing_sets:
            sharing_sets[e["name"]].add(e["actor"])
            daily_share[e["day"]][e["name"]].add(e["actor"])

    base_n = len(entered)
    card_n = len(sharing_sets["card"] & entered)
    save_n = len(sharing_sets["save_click"] & entered)
    share_c_n = len(sharing_sets["share_click"] & entered)
    share_r_n = len(sharing_sets["share_resolved"] & entered)

    return {
        "range": {"start": start_day.isoformat(), "end": end_day.isoformat()},
        "updated_at": now_sh.isoformat(),
        "sample_size": base_n,
        "retention": {
            "d1": d1,
            "d3": d3,
            "d7": d7,
            "note": "当日参与者后续回访率与 trial_report.py 口径一致；Cohort 按 30 天保留窗口内首次观测 enter 日期分组，并非历史首次访问。未到达观察日期显示“待观察”。",
            "cohorts": cohort_rows,
            "revisit_heatmap": {
                "days": [d.isoformat() for d in days],
                "cells": revisit_cells,
            },
        },
        "sharing": {
            "note": "点击保存不代表保存成功，系统分享返回不代表发布成功；无法追踪真实截图、长按保存或朋友圈发布，亦无单张石板级关联 ID。",
            "players": base_n,
            "card_players": card_n,
            "card_rate_pct": pct(card_n, base_n),
            "save_click_players": save_n,
            "save_from_card_pct": pct(len(after_card["save_click"]), card_n),
            "share_click_players": share_c_n,
            "share_from_card_pct": pct(len(after_card["share_click"]), card_n),
            "share_resolved_players": share_r_n,
            "share_resolve_rate_pct": pct(len(after_card["share_resolved"]), share_c_n),
            "daily": [
                {
                    "day": d.isoformat(),
                    "card": len(daily_share[d]["card"] & visits_by_day[d]),
                    "save_click": len(daily_share[d]["save_click"] & visits_by_day[d]),
                    "share_click": len(
                        daily_share[d]["share_click"] & visits_by_day[d]
                    ),
                    "share_resolved": len(
                        daily_share[d]["share_resolved"] & visits_by_day[d]
                    ),
                }
                for d in days
            ],
        },
    }


def build_performance(
    raw_events: Iterable[dict],
    start_day: date,
    end_day: date,
    now_utc: datetime,
) -> dict:
    norm = _norm_events(raw_events)
    now_sh = to_shanghai(now_utc)
    scoped = _range_events(norm, start_day, end_day)

    latencies: list[int] = []
    latency_by_day: dict[date, list[int]] = defaultdict(list)
    latency_by_dev: dict[str, list[int]] = defaultdict(list)
    fps_by_dev: dict[str, list[int]] = defaultdict(list)
    entered: set[str] = set()
    failed_actors: set[str] = set()
    reply_no_timing = 0

    for e in scoped:
        if e["name"] == "enter":
            entered.add(e["actor"])
        elif e["name"] == "failure":
            failed_actors.add(e["actor"])
        elif e["name"] == "reply":
            if isinstance(e["first_ms"], (int, float)) and e["first_ms"] >= 0:
                ms = int(e["first_ms"])
                latencies.append(ms)
                latency_by_day[e["day"]].append(ms)
                latency_by_dev[e["device"]].append(ms)
            else:
                reply_no_timing += 1
        elif e["name"] == "fps" and isinstance(e["fps"], (int, float)):
            fps_by_dev[e["device"]].append(int(e["fps"]))

    def fps_stats(vals: list[int]) -> dict:
        return {
            "samples": len(vals),
            "avg": round(sum(vals) / len(vals), 2) if vals else None,
            "median": median(vals),
            "ge_30fps_pct": pct(sum(v >= 30 for v in vals), len(vals)),
            "low_sample": len(vals) < 10,
        }

    days = date_list(start_day, end_day)
    failed_entered = len(failed_actors & entered)
    return {
        "range": {"start": start_day.isoformat(), "end": end_day.isoformat()},
        "updated_at": now_sh.isoformat(),
        "sample_size": len(entered),
        "latency_note": "first_ms 仅统计 WebSocket 首个可见文本片段延迟，不等同于完整模型回复时间；HTTP 回退无首片段样本且绝不补零。",
        "latency": {
            "samples": len(latencies),
            "replies_without_first_ms": reply_no_timing,
            "low_sample": len(latencies) < 20,
            "p50_ms": percentile(latencies, 0.50),
            "p90_ms": percentile(latencies, 0.90),
            "p95_ms": percentile(latencies, 0.95),
            "p99_ms": percentile(latencies, 0.99),
            "histogram": _build_histogram(
                latencies,
                [
                    ("< 400ms", 0, 400),
                    ("400–800ms", 400, 800),
                    ("800–1200ms", 800, 1200),
                    ("1200–2000ms", 1200, 2000),
                    ("2000–3500ms", 2000, 3500),
                    ("3500ms+", 3500, None),
                ],
            ),
            "daily": [
                {
                    "day": d.isoformat(),
                    "samples": len(latency_by_day[d]),
                    "p50_ms": percentile(latency_by_day[d], 0.50),
                    "p95_ms": percentile(latency_by_day[d], 0.95),
                }
                for d in days
            ],
            "by_device": {
                "touch": {
                    "samples": len(latency_by_dev["touch"]),
                    "p50_ms": percentile(latency_by_dev["touch"], 0.50),
                    "p95_ms": percentile(latency_by_dev["touch"], 0.95),
                },
                "desktop": {
                    "samples": len(latency_by_dev["desktop"]),
                    "p50_ms": percentile(latency_by_dev["desktop"], 0.50),
                    "p95_ms": percentile(latency_by_dev["desktop"], 0.95),
                },
            },
        },
        "failure": {
            "players": len(entered),
            "failed_players": failed_entered,
            "failed_players_pct": pct(failed_entered, len(entered)),
        },
        "fps": {
            "touch": fps_stats(fps_by_dev["touch"]),
            "desktop": fps_stats(fps_by_dev["desktop"]),
            "touch_distribution": _build_histogram(
                fps_by_dev["touch"],
                [
                    ("< 20", 0, 20),
                    ("20–29", 20, 30),
                    ("30–44", 30, 45),
                    ("45–59", 45, 60),
                    ("60+", 60, None),
                ],
            ),
            "desktop_distribution": _build_histogram(
                fps_by_dev["desktop"],
                [
                    ("< 20", 0, 20),
                    ("20–29", 20, 30),
                    ("30–44", 30, 45),
                    ("45–59", 45, 60),
                    ("60+", 60, None),
                ],
            ),
        },
    }


def dashboard(events, start, end, now, budget):
    norm = _norm_events(e for e in events if to_shanghai(e["at"]) <= to_shanghai(now))
    behavior = build_behavior(norm, start, end, now)
    cast = build_philosophers_page(norm, start, end, now)
    return {
        "overview": build_overview(norm, start, end, now, budget, behavior, cast),
        "behavior": behavior,
        "cast": cast,
        "retention": build_retention_and_sharing(norm, start, end, now),
        "performance": build_performance(norm, start, end, now),
    }
