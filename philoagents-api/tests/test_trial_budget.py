import asyncio
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import httpx
import pytest

from philoagents.infrastructure import trial_budget as b


@pytest.fixture(autouse=True)
def ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(b, "DB", str(tmp_path / "daily.sqlite"))
    monkeypatch.setattr(b.settings, "QWEN_MODEL", "qwen3.8-flash")
    monkeypatch.setattr(
        b.settings, "QWEN_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"
    )


def request(**opts):
    args = dict(
        model="qwen3.8-flash", enable_thinking=False, max_tokens=2048, messages=[]
    )
    return httpx.Request(
        "POST",
        "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
        json={**args, **opts},
    )


def used(day=None):
    with closing(sqlite3.connect(b.DB)) as c:
        return c.execute(
            "SELECT used FROM daily WHERE day=?", (day or b.day(),)
        ).fetchone()[0]


def test_existing_ledger_and_rollover(monkeypatch):
    monkeypatch.setattr(b, "day", lambda: "2026-01-01")
    b.check_storage()
    assert b.change(b.day(), b.LIMIT)
    b.check_storage()
    assert not b.embedding_allowed("BAAI/bge-m3")
    assert used() == 100_000_000
    assert b.Metered().handle_request(request()).status_code == 403
    assert (
        asyncio.run(b.AsyncMetered().handle_async_request(request())).status_code == 403
    )
    monkeypatch.setattr(b, "day", lambda: "2026-01-02")
    assert b.embedding_allowed("BAAI/bge-m3")
    assert not b.embedding_allowed("unknown")
    assert used() == 0
    assert b.TZ.utcoffset(None).total_seconds() == 8 * 3600


def test_concurrent_holds(monkeypatch):
    size = b.Hold(request()).amount
    monkeypatch.setattr(b, "LIMIT", 4 * size)
    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(lambda _: b.Hold(request()).accepted, range(24))) == 3
    assert used() == 4 * size


@pytest.mark.parametrize("stream", [True, False])
def test_settle_once_on_original_day(monkeypatch, stream):
    hold = b.Hold(request(stream=stream))
    monkeypatch.setattr(b, "day", lambda: "2099-12-31")
    data = json.dumps({"usage": {"prompt_tokens": 29, "completion_tokens": 1}}).encode()
    hold.buf.extend(b"data: " + data + b"\n\ndata: [DONE]\n" if stream else data)
    hold.finish()
    hold.finish()
    assert used(hold.date) == 259


def test_preserve_hold_on_bad_usage():
    hold = b.Hold(request())
    hold.buf.extend(b'{"usage":{}}')
    hold.finish()
    assert used() == hold.amount
    with pytest.raises(ValueError):
        b.Hold(request(model="unknown"))


def test_local_and_production(monkeypatch):
    monkeypatch.setattr(b, "DB", "")
    monkeypatch.setattr(b.settings, "TRIAL_BUDGET_REQUIRED", False)
    assert b.model_options() == {}
    monkeypatch.setattr(b.settings, "TRIAL_BUDGET_REQUIRED", True)
    with pytest.raises(RuntimeError):
        b.check_storage()
    with pytest.raises(RuntimeError):
        b.model_options()


def test_pooled_clients_meter_every_request_and_close(monkeypatch):
    async def exercise():
        first = b.model_options()
        second = b.model_options()
        try:
            for key in ("http_client", "http_async_client"):
                assert first[key] is second[key]
            monkeypatch.setattr(b, "LIMIT", 1)
            for _ in range(2):
                response = await first["http_async_client"].send(request())
                assert response.status_code == 403
                assert response.json()["error"]["code"] == "trial_budget"
        finally:
            await b.close_clients()
        assert first["http_client"].is_closed and first["http_async_client"].is_closed

    asyncio.run(exercise())
