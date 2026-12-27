import importlib
from pathlib import Path

import httpx
import numpy as np
import pytest


@pytest.fixture
def sf(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "tools"))
    return importlib.import_module("compare_siliconflow")


def test_query_normalization(sf):
    def response(req):
        assert str(req.url) == sf.URL and b"BAAI/bge-m3" in req.content
        return httpx.Response(
            200, json={"data": [{"embedding": [3, 4] + [0] * 1022, "index": 0}]}
        )

    with httpx.Client(transport=httpx.MockTransport(response)) as client:
        v, elapsed, n = sf.request(client, "test")
    assert n == 0 and elapsed >= 0
    np.testing.assert_allclose(v[:2], [0.6, 0.8])


def test_no_credentials_in_error(sf):
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda req: httpx.Response(401, text="DO_NOT_LOG")
        )
    ) as client:
        with pytest.raises(RuntimeError, match="^SiliconFlow HTTP 401$"):
            sf.request(client, "test")


@pytest.mark.parametrize(
    "body",
    [
        {"model": "unexpected", "data": [{"embedding": [1] * 1024}]},
        {"data": [{"embedding": [1] * 768}]},
        {"data": []},
    ],
)
def test_reject_incompatible_response(sf, body):
    with httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json=body))
    ) as client:
        with pytest.raises(ValueError):
            sf.request(client, "test")
