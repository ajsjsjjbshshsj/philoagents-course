"""Offline smoke server. Run from repo root with philoagents-api/src in PYTHONPATH."""

import os
import secrets
from pathlib import Path
from unittest.mock import patch

os.environ.update(
    MONGO_URI="mongodb://127.0.0.1:27962/?directConnection=true&serverSelectionTimeoutMS=3000",
    MONGO_DB_NAME="phase2_local",
    SESSION_SECRET=secrets.token_hex(32),
    ANALYTICS_ENABLED="true",
    CORS_ORIGINS="http://127.0.0.1:18962",
    TRIAL_BUDGET_DB="",
    QWEN_API_KEY="",
    SILICONFLOW_API_KEY="",
    OPIK_TRACKING="false",
    COMET_API_KEY="",
    LANGCHAIN_TRACING_V2="false",
    LANGSMITH_TRACING="false",
    EMBEDDING_PROVIDER="local",
    HF_HUB_OFFLINE="1",
)
import uvicorn
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.language_models.fake_chat_models import FakeListChatModel


class LocalModel(FakeListChatModel):
    def bind_tools(self, *args, **kwargs):
        return self


with patch(
    "philoagents.application.conversation_service.workflow.nodes.get_tools",
    return_value=[],
):
    from philoagents.infrastructure.api import app
    from philoagents.application.conversation_service.workflow import chains, nodes
    from philoagents.domain.emotion import DIALOGUE_START

nodes.context = lambda *_: ""
chains.get_tools = lambda: []
chains.get_chat_model = lambda: LocalModel(
    responses=[DIALOGUE_START + "假如无人替你打分，你还会做出同样的选择吗？<thinking>"]
)


@app.get("/3d.html", response_class=HTMLResponse)
def preview():
    html = Path("philoagents-ui/dist/3d.html").read_text(encoding="utf8")
    return html.replace(
        "<head>", "<head><script>window.PHILOAGENTS_API_URL=location.origin</script>"
    ).replace("开始漫游", "开始漫游 · 本地模拟回复")


app.mount("/", StaticFiles(directory=Path("philoagents-ui/dist"), html=True))
if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=18962, access_log=False)
