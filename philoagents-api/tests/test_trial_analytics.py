from datetime import date, datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from pymongo.errors import DuplicateKeyError

from philoagents.config import settings
from philoagents.infrastructure import analytics, session
from philoagents.infrastructure.trial_report import summarize


def payload(**kwargs):
    return (
        dict(event_id=str(uuid4()), visit=str(uuid4()), device="touch", name="enter")
        | kwargs
    )


@pytest.mark.parametrize(
    "extra",
    [
        {"player_id": "fake"},
        {"message": "text"},
        {"name": "unknown"},
        {"name": "reply", "speaker": "fake"},
        {"name": "reply"},
        {"name": "fps", "fps": 999},
        {"first_ms": 1},
        {"ip": "test"},
    ],
)
def test_only_allow_listed_fields(extra):
    with pytest.raises(ValidationError):
        analytics.Event(**payload(**extra))


def test_endpoint(monkeypatch):
    with patch(
        "philoagents.application.conversation_service.workflow.nodes.get_tools",
        return_value=[],
    ):
        from philoagents.infrastructure import api
    client = TestClient(api.app)
    player = str(uuid4())
    monkeypatch.setattr(settings, "SESSION_SECRET", "unit-test")
    monkeypatch.setattr(settings, "ANALYTICS_ENABLED", False)
    data = payload()
    assert client.post("/events", json=data).status_code == 404
    monkeypatch.setattr(settings, "ANALYTICS_ENABLED", True)
    monkeypatch.setattr(api.app.state, "analytics_ready", True, raising=False)
    assert client.post("/events", json=data).status_code == 401
    headers = {"Authorization": "Bearer " + session.issue(player)[0]}
    with patch.object(analytics, "collection") as table:
        table.return_value.insert_one.side_effect = [None, DuplicateKeyError("repeat")]
        for _ in range(2):
            assert client.post("/events", json=data, headers=headers).status_code == 204
        first, second = [
            c.args[0] for c in table.return_value.insert_one.call_args_list
        ]
        assert first["_id"] == second["_id"]
        assert player not in str(first)
        assert set(first) == {"_id", "visit", "at", "actor", "device", "name"}
    monkeypatch.setattr(api, "allow", lambda *args: (False, 1))
    assert client.post("/events", json=data, headers=headers).status_code == 429


def test_report_timezone_and_distinct_players():
    target = date(2026, 5, 2)
    at = datetime(2026, 5, 1, 16, 1)
    row = dict(actor="a", visit="v", at=at, name="enter", device="touch")
    rows = [
        row,
        row,
        dict(row, actor="b"),
        dict(row, at=at + timedelta(days=1)),
        dict(row, name="fps", fps=30),
        dict(row, name="card"),
    ]
    reply = dict(row, name="reply", speaker="socrates")
    rows.extend(dict(reply, first_ms=i * 100) for i in range(1, 11))
    rows.append(dict(reply, speaker="plato"))
    rows.extend(dict(reply, actor="b", visit=str(i)) for i in range(10))
    out = summarize(rows, target, date(2026, 5, 4))
    assert out["players"] == 2 and out["unique"]["ten_turns"] == 1
    assert out["unique"]["two_speakers"] == 1
    assert out["next_day_pct"] == 50 and out["first_chunk_p95_ms"] == 1000
    assert out["touch_ge_30fps_pct"] == 100
    assert out["unique"]["save_click"] == 0 and out["unique"]["card"] == 1
    assert summarize(rows, target, date(2026, 5, 3))["next_day_pct"] is None
