import asyncio
from unittest.mock import AsyncMock, Mock

import httpx
import numpy as np
import pytest
from langchain_core.messages import HumanMessage, AIMessage
from pydantic import ValidationError

from philoagents.application.conversation_service.workflow import nodes, tools
from philoagents.application.rag import english as e
from philoagents.application.rag.siliconflow import HostedEncoder
from philoagents.config import Settings, settings


def test_prompt_without_tracing_stays_offline(monkeypatch):
    from philoagents.domain import prompts

    monkeypatch.setattr(prompts, "tracing_enabled", lambda: False)
    with monkeypatch.context() as ctx:
        ctx.setattr(prompts.opik, "Prompt", Mock(side_effect=AssertionError("network")))
        prompt = prompts.Prompt("offline", "local text")
        prompts.opik.Prompt.assert_not_called()
    assert prompt.prompt == "local text"


@pytest.fixture
def cloud(monkeypatch):
    monkeypatch.setattr(settings, "EMBEDDING_PROVIDER", "siliconflow")
    monkeypatch.setattr(settings, "SILICONFLOW_API_KEY", "test-only")
    api = HostedEncoder()
    monkeypatch.setattr(e, "hosted", api)
    monkeypatch.setattr(
        e, "encoder", Mock(side_effect=AssertionError("local model loaded"))
    )
    docs = [dict(text="The test passage", section="A", title="A")]
    index = {"socrates": (docs, np.eye(1, e.DIM, dtype=np.float32))}
    monkeypatch.setattr(e, "_index", index)
    monkeypatch.setattr(e, "get_database", lambda: None)
    monkeypatch.setattr(e, "read_index", lambda db: index)
    e.load_index()
    yield api
    api.close()


def response(request):
    assert request.headers["authorization"] == "Bearer test-only"
    return httpx.Response(
        200,
        json={"model": e.MODEL, "data": [{"index": 0, "embedding": [4] + [0] * 1023}]},
    )


def test_default_and_provider_validation():
    assert (
        Settings(_env_file=None, EMBEDDING_PROVIDER="local").EMBEDDING_PROVIDER
        == "local"
    )
    with pytest.raises(ValidationError):
        Settings(_env_file=None, EMBEDDING_PROVIDER="wrong")


def test_local_startup(monkeypatch):
    monkeypatch.setattr(settings, "EMBEDDING_PROVIDER", "local")
    monkeypatch.setattr(e, "encoder", Mock())
    monkeypatch.setattr(e, "get_database", lambda: None)
    monkeypatch.setattr(e, "read_index", lambda db: {"socrates": None})
    monkeypatch.setattr(e, "_index", {})
    e.load_index()
    e.encoder.assert_called_once()


def test_cloud_lookup_and_skip(cloud):
    handler = Mock(side_effect=response)
    cloud._client = httpx.Client(transport=httpx.MockTransport(handler))
    assert e.context("socrates", "你好") == ""
    assert e.context("unknown", "什么是善") == ""
    assert "test passage" in e.context("socrates", "什么是善")
    assert handler.call_count == 1
    assert cloud.query("question", e.MODEL, e.DIM)[0] == 1
    e.encoder.assert_not_called()


@pytest.mark.parametrize(
    "error",
    [401, 429, 503, "timeout", "broken", "wrong-model", "empty", "nan", "zero", "size"],
)
def test_fail_open_then_recover(cloud, error):
    def fail(req):
        if isinstance(error, int):
            return httpx.Response(error, text="not logged")
        if error == "timeout":
            raise httpx.ReadTimeout("timeout")
        if error == "broken":
            return httpx.Response(200, text="not-json")
        if error == "wrong-model":
            return httpx.Response(
                200, json={"model": "other", "data": [{"embedding": [1] * 1024}]}
            )
        if error == "empty":
            return httpx.Response(200, json={"data": []})
        v = {"zero": [0] * 1024, "nan": ["NaN"] * 1024, "size": [1] * 512}[error]
        return httpx.Response(200, json={"data": [{"embedding": v}]})

    handler = Mock(side_effect=fail)
    cloud._client = httpx.Client(transport=httpx.MockTransport(handler))
    assert not e.context("socrates", "如何生活")
    assert not cloud.available()
    assert "没有匹配" in tools.retrieve_philosopher_context.invoke(
        {"query": "ethics", "state": {"philosopher_id": "socrates"}}
    )
    assert handler.call_count == 1
    cloud._retry_at = 0
    handler.side_effect = response
    assert "test passage" in e.context("socrates", "如何生活")
    assert cloud.available()


def test_no_key_no_legacy_local_model(cloud, monkeypatch):
    monkeypatch.setattr(settings, "SILICONFLOW_API_KEY", "")
    assert not e.context("socrates", "如何生活")
    assert cloud._client is None
    assert "没有可用" in tools.retrieve_philosopher_context.invoke(
        {"query": "ethics", "state": {"philosopher_id": "descartes"}}
    )


def test_chat_continues_after_timeout(cloud, monkeypatch):
    cloud._client = httpx.Client(
        transport=httpx.MockTransport(Mock(side_effect=httpx.ConnectTimeout("offline")))
    )
    chain = AsyncMock()
    chain.ainvoke.return_value = AIMessage(content="继续聊。<calm>")
    monkeypatch.setattr(nodes, "get_philosopher_response_chain", lambda: chain)
    state = dict(
        philosopher_id="socrates",
        philosopher_name="Socrates",
        philosopher_context="baseline",
        philosopher_style="brief",
        philosopher_perspective="ask",
        messages=[HumanMessage(content="人应该怎么生活？")],
    )
    result = asyncio.run(nodes.conversation_node(state, {}))
    assert chain.ainvoke.call_args.args[0]["philosopher_context"] == "baseline"
    assert "继续聊" in result["messages"].content
    assert result["emotion"] == "calm"
