"""Daily trial budget. Integer units of 0.0000001 CNY, date of admission UTC+8."""

import asyncio
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from threading import Lock

import httpx

from philoagents.config import settings

DB = settings.TRIAL_BUDGET_DB
LIMIT = 100_000_000
TZ = timezone(timedelta(hours=8))
OUTPUT = 2048
NOTICE = "今日试玩额度不足，请于北京时间零点后再来。"
DASHSCOPE = "https://dashscope.aliyuncs.com/compatible-mode/v1"
TOKENHUB = "https://tokenhub.tencentmaas.com/v1"
FLASH = "glm-5.3-flash"
STRONG = "glm-5.3"
QWEN4 = "qwen4-35b-a3b"
# Units per token, assuming no free credits or cache discounts.
# https://cloud.tencent.com/document/product/1823/130055
PRICES = {
    (DASHSCOPE, "qwen3.8-flash"): (8, 27),
    # Beijing, standard inference. https://help.aliyun.com/zh/model-studio/qwen4-35b-a3b
    (DASHSCOPE, QWEN4): (4, 24),
    (TOKENHUB, FLASH): (8, 28),
    (TOKENHUB, STRONG): (80, 280),
}


def chat_parameters(*, critical=False):
    base = settings.QWEN_BASE_URL.rstrip("/")
    model = settings.QWEN_MODEL
    if base == TOKENHUB and model == FLASH:
        return dict(model=STRONG if critical else FLASH, extra_body={"reasoning_effort": "low"})
    if base == DASHSCOPE and model in ("qwen3.8-flash", QWEN4):
        return dict(model=model, extra_body={"enable_thinking": False})
    raise ValueError("Unsupported chat endpoint or model")


def day():
    return datetime.now(TZ).date().isoformat()


def change(date, amount):
    with closing(sqlite3.connect(DB, timeout=3)) as conn, conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS daily (day TEXT PRIMARY KEY, used INTEGER NOT NULL CHECK(used>=0))"
        )
        conn.execute("INSERT OR IGNORE INTO daily VALUES (?,0)", (date,))
        result = conn.execute(
            "UPDATE daily SET used=used+? WHERE day=? AND used+?<=?",
            (amount, date, amount, LIMIT),
        )
        return result.rowcount == 1


def embedding_allowed(model):
    if not DB:
        return True
    # SiliconFlow BAAI/bge-m3 is free. Refuse unknown models when metering.
    try:
        return model == "BAAI/bge-m3" and change(day(), 0) and remaining()
    except sqlite3.Error:
        return False


def remaining():
    with closing(sqlite3.connect(DB)) as conn:
        row = conn.execute("SELECT used FROM daily WHERE day=?", (day(),)).fetchone()
        inp, out = PRICES[settings.QWEN_BASE_URL.rstrip("/"), settings.QWEN_MODEL]
        return not row or row[0] < LIMIT - OUTPUT * out - 4096 * inp


class Hold:
    def __init__(self, request):
        payload = json.loads(request.content)
        base = settings.QWEN_BASE_URL.rstrip("/")
        prices = PRICES.get((base, payload.get("model")))
        if (
            not prices
            or request.method != "POST"
            or request.url != httpx.URL(base + "/chat/completions")
            or payload.get("n", 1) != 1
            or payload.get("enable_search")
            or (base == DASHSCOPE and (
                payload.get("model") != settings.QWEN_MODEL
                or payload.get("enable_thinking") is not False or "reasoning_effort" in payload
            ))
            or (base == TOKENHUB and (
                payload.get("reasoning_effort") != "low" or "enable_thinking" in payload
            ))
            or payload.get("max_completion_tokens", payload.get("max_tokens")) != OUTPUT
        ):
            raise ValueError("Unpriced model request")
        # Text only. Allow extra room for chat templates and tool schemas.
        size = len(request.content) * 2 + 4096 + 64 * len(payload["messages"])
        self.input_price, self.output_price = prices
        self.amount = size * self.input_price + OUTPUT * self.output_price
        self.date = day()
        self.stream = payload.get("stream", False)
        self.buf = bytearray()
        request.headers["accept-encoding"] = "identity"
        self.accepted = change(self.date, self.amount)

    def finish(self):
        # No refund on missing usage, cancellation, or ambiguous upstream errors.
        if not self.accepted:
            return
        self.accepted = False
        try:
            lines = (
                [
                    line[5:]
                    for line in self.buf.splitlines()
                    if line.startswith(b"data:") and line[5:].strip() != b"[DONE]"
                ]
                if self.stream
                else [self.buf]
            )
            for line in reversed(lines):
                usage = json.loads(line).get("usage")
                if not usage:
                    continue
                inp, out = usage["prompt_tokens"], usage["completion_tokens"]
                if type(inp) is not int or type(out) is not int or inp <= 0 or out < 0:
                    return
                actual = inp * self.input_price + out * self.output_price
                if actual <= self.amount:
                    change(self.date, actual - self.amount)
                else:
                    # Stop further calls on an unexpected billing discrepancy.
                    with closing(sqlite3.connect(DB)) as conn, conn:
                        conn.execute(
                            "UPDATE daily SET used=used+? WHERE day=?",
                            (actual - self.amount, self.date),
                        )
                return
        except (ValueError, KeyError, TypeError, AttributeError, sqlite3.Error):
            return


def blocked():
    return httpx.Response(
        403, json={"error": {"message": NOTICE, "code": "trial_budget"}}
    )


class MeteredStream(httpx.SyncByteStream):
    def __init__(self, source, hold):
        self.source, self.hold = source, hold

    def __iter__(self):
        for chunk in self.source:
            self.hold.buf.extend(chunk)
            yield chunk
        self.hold.finish()

    def close(self):
        self.source.close()


class AsyncMeteredStream(httpx.AsyncByteStream):
    def __init__(self, source, hold):
        self.source, self.hold = source, hold

    async def __aiter__(self):
        async for chunk in self.source:
            self.hold.buf.extend(chunk)
            yield chunk
        await asyncio.to_thread(self.hold.finish)

    async def aclose(self):
        await self.source.aclose()


class Metered(httpx.HTTPTransport):
    def handle_request(self, request):
        hold = Hold(request)
        if not hold.accepted:
            return blocked()
        response = super().handle_request(request)
        if response.is_success:
            response.stream = MeteredStream(response.stream, hold)
        return response


class AsyncMetered(httpx.AsyncHTTPTransport):
    async def handle_async_request(self, request):
        hold = await asyncio.to_thread(Hold, request)
        if not hold.accepted:
            return blocked()
        response = await super().handle_async_request(request)
        if response.is_success:
            response.stream = AsyncMeteredStream(response.stream, hold)
        return response


def check_storage():
    if settings.TRIAL_BUDGET_REQUIRED and not DB:
        raise RuntimeError("Production requires a persistent budget ledger")
    if DB:
        if (settings.QWEN_BASE_URL.rstrip("/"), settings.QWEN_MODEL) not in PRICES or settings.QWEN_MODEL == STRONG:
            raise RuntimeError("No budget pricing for this model or region")
        if DB == ":memory:":
            raise RuntimeError("Budget must persist across requests")
        change(day(), 0)


# Reuse the metered transport for successive generations in this worker.
# Hold and settlement are still constructed independently for each request.
_client_lock = Lock()
_clients = None


def _metered_clients():
    global _clients
    with _client_lock:
        if _clients is None:
            limits = httpx.Limits(max_connections=32, max_keepalive_connections=8, keepalive_expiry=30)
            _clients = (
                httpx.Client(transport=Metered(limits=limits), timeout=60),
                httpx.AsyncClient(transport=AsyncMetered(limits=limits), timeout=60),
            )
        return _clients


async def close_clients():
    global _clients
    with _client_lock:
        clients, _clients = _clients, None
    if clients:
        clients[0].close()
        await clients[1].aclose()


def model_options():
    if not DB:
        if settings.TRIAL_BUDGET_REQUIRED:
            raise RuntimeError("Budget ledger is required")
        return {}
    sync, asynchronous = _metered_clients()
    return dict(
        max_tokens=OUTPUT,
        stream_usage=True,
        max_retries=0,
        http_client=sync,
        http_async_client=asynchronous,
    )
