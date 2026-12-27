"""Strictly read-only SQLite reader for /ledger/daily.sqlite.

Units in daily(day, used): integer 1e-7 CNY (千万分之一元).
Daily limit defaults to 100_000_000 (10.00 CNY), Asia/Shanghai admission date.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote

from .stats_bridge import date_list, pct

UNITS_PER_CNY = 10_000_000


def units_to_cny(units: int) -> float:
    return round(units / UNITS_PER_CNY, 4)


def status_level(used_pct: float) -> str:
    if used_pct >= 100:
        return "exhausted"
    if used_pct >= 80:
        return "warning"
    if used_pct >= 60:
        return "caution"
    return "normal"


def _sqlite_ro_uri(db_path: str) -> str:
    resolved = Path(db_path).resolve()
    encoded = quote(resolved.as_posix(), safe="/:")
    return f"file:{encoded}?mode=ro"


def read_budget_rows(
    db_path: str, start_day: date, end_day: date
) -> tuple[dict[str, int], str | None]:
    """Read daily(day, used) rows strictly read-only with short timeouts.

    Never creates tables, writes, checkpoints, or holds long transactions.
    """
    if not db_path:
        return {}, "未配置预算账本路径"
    path = Path(db_path)
    if not path.is_file():
        return {}, "预算账本文件不可用或尚未挂载"
    uri = _sqlite_ro_uri(db_path)
    try:
        with closing(
            sqlite3.connect(uri, uri=True, timeout=2.0, isolation_level=None)
        ) as conn:
            conn.execute("PRAGMA query_only = ON")
            conn.execute("PRAGMA busy_timeout = 2000")
            rows = conn.execute(
                "SELECT day, used FROM daily WHERE day >= ? AND day <= ? ORDER BY day ASC",
                (start_day.isoformat(), end_day.isoformat()),
            ).fetchall()
            result: dict[str, int] = {}
            for day_str, used in rows:
                if isinstance(day_str, str) and isinstance(used, int) and used >= 0:
                    result[day_str] = used
            return result, None
    except sqlite3.Error as exc:
        return {}, f"读取预算账本失败（{type(exc).__name__}）"


def summarize_budget(
    rows: dict[str, int],
    today: date,
    limit_units: int,
    error: str | None = None,
) -> dict:
    limit_cny = units_to_cny(limit_units)
    today_str = today.isoformat()
    today_units = rows.get(today_str, 0)
    today_used_cny = units_to_cny(today_units)
    remaining_units = max(0, limit_units - today_units)
    remaining_cny = units_to_cny(remaining_units)
    used_pct = pct(today_units, limit_units) or 0.0
    recorded = today_str in rows and error is None

    def series(num_days: int) -> list[dict]:
        days = date_list(today - timedelta(days=num_days - 1), today)
        out = []
        for d in days:
            key = d.isoformat()
            u = rows.get(key)
            has_row = u is not None
            val = u or 0
            p = pct(val, limit_units) or 0.0
            out.append(
                {
                    "day": key,
                    "used_units": val if has_row else None,
                    "used_cny": units_to_cny(val) if has_row else None,
                    "used_pct": p if has_row else None,
                    "status": status_level(p) if has_row else "no_data",
                    "has_record": has_row,
                }
            )
        return out

    last7 = series(7)
    last30 = series(30)
    recorded_7 = [r["used_units"] for r in last7 if r["has_record"]]
    recorded_30 = [r["used_units"] for r in last30 if r["has_record"]]
    avg7_units = (sum(recorded_7) / len(recorded_7)) if recorded_7 else None
    avg30_units = (sum(recorded_30) / len(recorded_30)) if recorded_30 else None

    return {
        "available": error is None,
        "error": error,
        "as_of_day": today_str,
        "unit_note": "账本整数单位为 0.0000001 元（千万分之一元），含未结算/中断请求的预占额度。",
        "disclaimer": "预算账本覆盖全部受管 API 调用，统计事件仅覆盖主动同意的 3D 玩家，禁止相除作为单玩家成本；非云厂商最终账单。",
        "daily_limit_units": limit_units,
        "daily_limit_cny": limit_cny,
        "today": {
            "day": today_str,
            "has_record": today_str in rows,
            "used_units": today_units if recorded else None,
            "used_cny": today_used_cny if recorded else None,
            "remaining_cny": remaining_cny if recorded else None,
            "used_pct": used_pct if recorded else None,
            "status": status_level(used_pct) if recorded else None,
        },
        "avg_daily_7d_cny": round(avg7_units / UNITS_PER_CNY, 4)
        if avg7_units is not None
        else None,
        "avg_daily_30d_cny": round(avg30_units / UNITS_PER_CNY, 4)
        if avg30_units is not None
        else None,
        "estimated_monthly_cny": round((avg7_units / UNITS_PER_CNY) * 30, 2)
        if avg7_units is not None
        else None,
        "recorded_days_7d": len(recorded_7),
        "recorded_days_30d": len(recorded_30),
        "trend_7d": last7,
        "trend_30d": last30,
    }
