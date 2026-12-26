import importlib.util
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest

spec = importlib.util.spec_from_file_location(
    "compare_embeddings", Path(__file__).parents[1] / "tools/compare_embeddings.py"
)
ab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ab)


def test_order_and_role():
    client = Mock()
    response = client.post.return_value
    response.status_code = 200
    rows = [
        dict(text_index=i, embedding=(2 * np.eye(1, 1024, i)[0]).tolist())
        for i in [1, 0]
    ]
    response.json.return_value = {
        "output": {"embeddings": rows},
        "usage": {"total_tokens": 5},
    }
    v, t, _ = ab.remote(client, ["one", "two"], "query")
    assert t == 5 and v[0][0] == v[1][1] == 1
    assert client.post.call_args.kwargs["json"]["parameters"] == dict(
        dimension=1024, text_type="query"
    )
    rows[0]["text_index"] = 0
    with pytest.raises(ValueError):
        ab.remote(client, ["one", "two"], "document")


@pytest.mark.parametrize("bad", [[1], [0] * 1024, [float("nan")] * 1024])
def test_invalid_vectors(bad):
    with pytest.raises(ValueError):
        ab.unit(bad)


def test_experiment_isolated():
    assert ab.COL not in ("portrait_english", "portrait_english_active")
    probes = ab.probes()
    new = [q for q in probes if q["group"] == "everyday_queries"]
    old = {q["query"] for q in probes if q["group"] != "everyday_queries"}
    assert len({q["query"] for q in new} - old) == len(new) == 100
    assert len({q["speaker"] for q in new}) == 12
