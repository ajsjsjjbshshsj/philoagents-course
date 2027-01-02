"""Loopback-only metered dialogue preview. No credentials are copied to disk."""

from contextlib import asynccontextmanager
import asyncio
import os
import secrets
from pathlib import Path

from dotenv import dotenv_values
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
import uvicorn

ROOT = Path(__file__).resolve().parents[2]
DIST = Path(os.environ.get("PHASE2_PREVIEW_DIST", ROOT / "philoagents-ui/dist"))
PORT = int(os.environ.get("PHASE2_LIVE_PORT", "18962"))
ORIGIN = f"http://127.0.0.1:{PORT}"


def run():
    cache = Path(os.environ["PHASE2_CACHE"]).resolve(strict=True)
    ledger = Path(os.environ["PHASE2_LEDGER"]).resolve()
    if ledger.is_relative_to(ROOT) or not (cache / "models/bge-m3").is_dir():
        raise SystemExit(
            "Expected a private ledger outside the repo and a local BGE-M3 cache"
        )
    config = dotenv_values(os.environ["PHASE2_ENV"], interpolate=False, encoding="utf-8-sig")
    key = config.get("QWEN_API_KEY")
    if not key:
        raise SystemExit("Missing chat model key")
    base = config.get("QWEN_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
    model = config.get("QWEN_MODEL", "qwen3.8-flash")
    if os.environ.get("PHASE2_DASHSCOPE_QWEN4") == "1":
        if base.rstrip("/") != "https://dashscope.aliyuncs.com/compatible-mode/v1":
            raise SystemExit("Qwen4 requires a Beijing DashScope profile")
        model = "qwen4-35b-a3b"
    os.environ.update(
        MONGO_URI="mongodb://127.0.0.1:27962/?directConnection=true&serverSelectionTimeoutMS=3000",
        MONGO_DB_NAME="phase2_live",
        SESSION_SECRET=secrets.token_hex(32),
        ANALYTICS_ENABLED="true",
        CORS_ORIGINS=ORIGIN,
        TRIAL_BUDGET_DB=str(ledger),
        TRIAL_BUDGET_REQUIRED="true",
        QWEN_API_KEY=key,
        QWEN_BASE_URL=base,
        QWEN_MODEL=model,
        SILICONFLOW_API_KEY="",
        OPIK_TRACK_DISABLE="true",
        OPIK_DISABLED="true",
        COMET_API_KEY="",
        LANGCHAIN_TRACING_V2="false",
        LANGSMITH_TRACING="false",
        EMBEDDING_PROVIDER="local",
        RAG_DEVICE="cpu",
        OMP_NUM_THREADS="3",
        HF_HUB_OFFLINE="1",
        LOGURU_LEVEL="WARNING",
    )
    from philoagents.application.rag import english
    from philoagents.infrastructure import trial_budget
    from philoagents.infrastructure.api import app

    english.CACHE = cache
    trial_budget.LIMIT = (
        10_000_000  # 1 CNY per Beijing calendar day, this process only.
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])

    original_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def warmup(server):
        async with original_lifespan(server):
            if english.status()["retrieval"] != "ready":
                raise RuntimeError(
                    "The phase2_live snapshot or local encoder is missing"
                )
            hits = await asyncio.to_thread(english.search, "socrates", "德尔斐的神谕")
            if not hits:
                raise RuntimeError("BGE-M3 returned no results on the control query")
            print(
                "Local BGE-M3 control:",
                english.reference(hits[0][0]),
                round(hits[0][1], 3),
                flush=True,
            )
            yield

    app.router.lifespan_context = warmup

    @app.get("/3d.html")
    def preview():
        html = (DIST / "3d.html").read_text(encoding="utf8")
        html = html.replace(
            "<head>",
            "<head><script>window.PHILOAGENTS_API_URL=location.origin</script>",
        )
        provider = "腾讯云 TokenHub" if base.rstrip("/") == trial_budget.TOKENHUB else "阿里云百炼"
        html = html.replace("腾讯云 TokenHub", provider).replace("阿里云百炼", provider)
        html = html.replace("开始漫游", "开始漫游 · 真实对话").replace(
            "</h1>", f"</h1><p>本机测试 · 对话内容将发往{provider} · 请勿输入隐私</p>", 1
        )
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})

    app.mount("/", StaticFiles(directory=DIST), name="local-assets")
    uvicorn.run(app, host="127.0.0.1", port=PORT, access_log=False)


if __name__ == "__main__":
    run()
