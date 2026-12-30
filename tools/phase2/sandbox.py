"""Offline smoke server. Run from repo root with philoagents-api/src in PYTHONPATH."""

import hashlib
import json
import os
import re
import secrets
from pathlib import Path
from unittest.mock import patch

import uvicorn
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

PORT = int(os.environ.get("PHASE2_SANDBOX_PORT", "18962"))
DIST = Path(os.environ.get("PHASE2_PREVIEW_DIST", "philoagents-ui/dist"))

os.environ.update(
    MONGO_URI="mongodb://127.0.0.1:27962/?directConnection=true&serverSelectionTimeoutMS=3000",
    MONGO_DB_NAME="phase2_local",
    SESSION_SECRET=secrets.token_hex(32),
    ANALYTICS_ENABLED="true",
    CORS_ORIGINS=f"http://127.0.0.1:{PORT}",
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

# Import the test model after disabling tracing for this process.
from langchain_core.language_models.fake_chat_models import FakeListChatModel  # noqa: E402


class LocalModel(FakeListChatModel):
    def bind_tools(self, *args, **kwargs):
        return self

    async def ainvoke(self, input, config=None, **kwargs):
        # Offline examples exercise topic, angle and stance isolation deterministically.
        if not debate_turn() and hasattr(input, "to_messages"):
            text = input.to_messages()[-1].content
            match = re.fullmatch(r"今日一问「([^」]+)」.*?我的选择：(.*?) 想听你谈谈「([^」]+)」。.*", text)
            if match:
                title, stance, angle = match.groups()
                prompts = (
                    "要是代价由另一方承担呢？",
                    "若你最在意的结果落了空，你还肯选它吗？",
                    "什么证据会让你改主意？",
                    "你愿意让所有人照这个理由行事吗？",
                    "要是只有你知道这次选择，事情还一样吗？",
                    "过十年再看，你觉得最难舍弃的是什么？",
                )
                index = hashlib.sha256(text.encode()).digest()[0] % len(prompts)
                self.responses = [
                    f"【对白】谈到「{title}」，我在意的是「{angle}」。"
                    f"你说「{stance[:32]}」{prompts[index]}\n<questioning>"
                ]
        return await super().ainvoke(input, config, **kwargs)


with patch(
    "philoagents.application.conversation_service.workflow.nodes.get_tools",
    return_value=[],
):
    from philoagents.infrastructure.api import app
    from philoagents.application.conversation_service.workflow import chains, nodes
    from philoagents.domain.emotion import DIALOGUE_START
    from philoagents.domain.debate import current as debate_turn

nodes.context = lambda *_: ""
chains.get_tools = lambda: []
def simulated_model(temperature=0.7, *, critical=False):
    match = debate_turn()
    if match and match.number == 2:
        return LocalModel(responses=['{"condition":"代价得由别人来担","question":"你还会这么选吗"}'])
    if match and match.final:
        # Exercise server-side evidence selection without a paid model.
        return LocalModel(responses=[
            json.dumps(dict(reason=2, counter=3, scope=4, loss=match.exchanges[1][1],
                            answer=match.exchanges[2][0], emotion="thinking",
                            reply="这条界线我听清了，先前那个例子得重新掂量。"), ensure_ascii=False)
        ])
    line = (
        "说一个你亲眼见过的例子，看看这个道理能走多远。",
        "换个位置，要是代价由别人来担呢？",
        "这一点我认。你会把界线画在哪儿？",
    )[match.number - 1] if match else "假如无人替你打分，你还会做出同样的选择吗？"
    return LocalModel(responses=[DIALOGUE_START + line + "<thinking>"])


chains.get_chat_model = simulated_model

from roundtable_preview import simulated  # noqa: E402

app.state.simulated_table = simulated


@app.get("/3d.html", response_class=HTMLResponse)
def preview():
    html = (DIST / "3d.html").read_text(encoding="utf8")
    return html.replace(
        "<head>", "<head><script>window.PHILOAGENTS_API_URL=location.origin</script>"
    ).replace("开始漫游", "开始漫游 · 本地模拟回复")


app.mount("/", StaticFiles(directory=DIST, html=True))
if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=PORT, access_log=False)
