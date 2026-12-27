from datetime import date, datetime, timedelta
import json
import sqlite3

import pytest

from philoagents_admin.analytics_engine import dashboard
from philoagents_admin.budget import read_budget_rows, summarize_budget, status_level
from philoagents_admin.seed_demo import generate_demo_data
from philoagents_admin.stats_bridge import TZ, summarize_day

now = datetime(2026, 1, 15, 12, tzinfo=TZ)
today = now.date()
day = date(2026, 1, 10)


def evt(name, visit="first", sp="plato", offset=0, **kw):
    return dict(
        name=name,
        actor="pseudonymous",
        visit=visit,
        speaker=sp,
        at=datetime(2026, 1, 10, 12, tzinfo=TZ) + timedelta(days=offset),
        device="touch",
        **kw,
    )


def report(rows, start=day, end=day):
    return dashboard(rows, start, end, now, summarize_budget({}, today, 100000000))


def test_parity_and_limits():
    rows = (
        [evt("enter")] * 2
        + [evt("opened")]
        + [evt("reply", first_ms=i) for i in range(10)]
    )
    rows += [evt("reply", sp="kant"), evt("enter", offset=1), evt("fps", fps=45)]
    data = report(rows)
    daily = data["overview"]["daily"][0]
    assert daily == dict(summarize_day(rows, day, today), is_today=False)
    assert daily["players"] == daily["unique"]["ten_turns"] == 1
    assert daily["first_chunk_p95_ms"] == 9 and daily["first_chunk_samples"] == 10
    assert daily["next_day_pct"] == 100
    assert data["performance"]["latency"]["replies_without_first_ms"] == 1
    assert data["behavior"]["turn_stats"]["two_speakers_pct"] == 100
    raw = json.dumps(data)
    for field in ('"actor"', '"visit"', "pseudonymous", '"_id"', '"ip"', '"message"'):
        assert field not in raw


@pytest.mark.parametrize("field", [{"visit": "second"}, {"sp": "kant"}, {"offset": 1}])
def test_no_cross_session(field):
    rows = (
        [evt("enter"), evt("opened")] + [evt("reply")] * 2 + [evt("reply", **field)] * 8
    )
    data = report(rows, end=day + timedelta(days=1))
    funnel = data["behavior"]["funnel"]
    assert funnel["strict"][3]["players"] == 0
    assert funnel["canonical"][5]["players"] == 0
    assert data["behavior"]["turn_stats"]["one_turn_only_pct"] == 0


def test_missing_events():
    data = report([evt("enter"), evt("save_click"), evt("card"), evt("reply")])
    assert data["retention"]["sharing"]["save_from_card_pct"] == 0
    assert data["behavior"]["funnel"]["strict"][2]["players"] == 0
    assert data["overview"]["daily"][0]["unique"]["replied"] == 1
    assert report([])["performance"]["latency"]["p95_ms"] is None
    assert report([])["overview"]["daily"][0]["next_day_pct"] is None


def test_time_boundaries():
    rows = [dict(evt("enter"), at=datetime(2026, 1, 13, 16)), evt("enter", offset=5)]
    result = report(rows, today - timedelta(days=1), today)
    assert result["overview"]["daily"][0]["players"] == 1
    assert result["retention"]["retention"]["d1"]["pct"] is None
    assert not result["retention"]["retention"]["cohorts"][0]["cells"][1]["observable"]
    assert (
        report([], today - timedelta(days=29), today)["cast"]["philosophers"][0][
            "delta_replied_players"
        ]["value"]
        is None
    )


def test_wal_and_units(tmp_path):
    path = tmp_path / "ledger.db"
    assert read_budget_rows(str(path), day, today)[1] and not path.exists()
    con = sqlite3.connect(path)
    try:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("CREATE TABLE daily(day TEXT PRIMARY KEY,used INTEGER)")
        con.execute("INSERT INTO daily VALUES(?,64200000)", (today.isoformat(),))
        con.commit()
        con.execute("UPDATE daily SET used=1")
        rows, error = read_budget_rows(str(path), day, today)
        assert not error
        result = summarize_budget(rows, today, 100000000)
        assert result["today"]["used_cny"] == 6.42
        assert result["today"]["remaining_cny"] == 3.58
        assert [status_level(v) for v in [59, 60, 80, 100]] == [
            "normal",
            "caution",
            "warning",
            "exhausted",
        ]
    finally:
        con.close()


def test_demo():
    rows, _ = generate_demo_data()
    assert len({e["speaker"] for e in rows if e["name"] == "reply"}) == 12
    assert {e["device"] for e in rows} == {"touch", "desktop"}
