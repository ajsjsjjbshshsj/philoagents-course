import asyncio
import json

import pytest
from langchain_core.messages import AIMessage
from pydantic import ValidationError

from philoagents.application import roundtable as rt


async def reply(speaker, topic, lines, cmd):
    return rt.Line(line="谁能支配时间？", point="时间由谁分配", emotion="thinking")


def act(room=None, **kwargs):
    cmd = rt.Command(**kwargs, revision=room["revision"] if room else 0)
    return asyncio.run(rt.advance(room, cmd, reply))


def test_seat_order_and_interruption():
    room = act(action="open", text="躺平", guests=["socrates", "marx", "nietzsche"])
    room = act(room, action="next")
    room = act(room, action="speak", target="socrates", text="请再想想", challenge=True)
    assert [event["speaker"] for event in room["lines"]] == ["socrates", "marx", "socrates"]
    assert room["lines"][-1]["player"] == "请再想想" and room["lines"][-1]["challenge"]
    assert act(room, action="next")["lines"][-1]["speaker"] == "marx"
    ended = act(room, action="end")
    assert ended["ended"] and ended["lines"] == room["lines"]
    with pytest.raises(ValueError):
        act(ended, action="next")
    fresh = act(ended, action="open", guests=["marx", "nietzsche"], text="新题")
    assert len(fresh["lines"]) == 1 and fresh["revision"] == ended["revision"] + 1


@pytest.mark.parametrize("seats", [["socrates"], ["unknown", "marx"], ["marx", "marx"], list(rt.SEATS)])
def test_no_extra_guests_or_forged_state(seats):
    with pytest.raises(ValidationError):
        rt.Command(action="open", guests=seats, text="加班")
    with pytest.raises(ValidationError):
        rt.Command.model_validate({"action": "next", "lines": [], "speaker": "marx"})


def test_limits_and_no_side_effects_after_failure():
    for prefix in ("玩家，", "你，", "首位发言，", "朋友先生，"):
        assert rt.Line(line=prefix + "准时下班是第一步。", point="时间").visible()["line"] == "准时下班是第一步。"
    room = act(action="open", guests=["socrates", "nietzsche"], text="工作")
    with pytest.raises(ValueError):
        act(room, action="speak", target="marx", text="你好")
    with pytest.raises(ValueError):
        act(room, action="open", text="替换", guests=["marx", "socrates"])
    with pytest.raises(ValueError):
        rt.Line(line="<think>隐藏", point="不行").visible()
    async def failed(*_):
        raise TimeoutError()
    with pytest.raises(TimeoutError):
        asyncio.run(rt.advance(room, rt.Command(action="next"), failed))
    assert len(room["lines"]) == 1
    for _ in range(rt.LIMIT - 1):
        room = act(room, action="next")
    assert room["ended"] and len(room["lines"]) == rt.LIMIT
    with pytest.raises(ValueError):
        act(room, action="next")


def test_live_chain_scopes_retrieval_and_keeps_only_public_text(monkeypatch):
    from philoagents.application.conversation_service.workflow import chains
    from philoagents.application.rag import english

    models, lookups, messages = [], [], []

    override = None

    class Fake:
        def bind(self, **kwargs):
            assert kwargs["response_format"] == {"type": "json_object"}
            return self

        async def ainvoke(self, data):
            messages.append(data)
            line = "这个条件是谁定的？" if len(messages) == 1 else "他能决定工时，却不能决定明天还有没有工作。"
            return AIMessage(content=json.dumps(dict(line=override or line, point="选择权", emotion="serious")),
                             additional_kwargs={"reasoning_content": "PRIVATE"})

    monkeypatch.setattr(chains, "get_chat_model", lambda critical: models.append(critical) or Fake())
    monkeypatch.setattr(english, "context", lambda who, query: lookups.append((who, query)) or "本人参考")
    room = asyncio.run(rt.advance(None, rt.Command(action="open", guests=["socrates", "marx"], text="议题甲")))
    cmd = rt.Command(action="speak", text="发言乙", target="marx", challenge=True, revision=1)
    after = asyncio.run(rt.advance(room, cmd))
    assert models == [False, True]
    assert lookups == [("socrates", "议题甲"), ("marx", "发言乙")]
    assert "议题甲" not in messages[-1][0].content and "发言乙" not in messages[-1][0].content
    assert all(s in messages[-1][1].content for s in ("议题甲", "发言乙", "苏格拉底", "本人参考"))
    assert "PRIVATE" not in str(after) and "本人参考" not in str(after)
    assert "反例" in messages[-1][0].content and "陈述句" in messages[-1][0].content
    with pytest.raises(ValueError, match="Duplicate"):
        asyncio.run(rt.advance(after, rt.Command(action="next", revision=2)))
    override = "1847年他们已经做过这个试验。"
    with pytest.raises(ValueError, match="historical"):
        asyncio.run(rt.advance(after, rt.Command(action="next", revision=2)))


def test_all_cast_can_take_every_position():
    from philoagents.domain.cast import PORTRAITS

    assert set(rt.SEATS) == PORTRAITS == set(rt.ANGLES)
    for index in range(len(rt.SEATS)):
        seats = list((rt.SEATS * 2)[index:index + 3])
        room = act(action="open", text="应不应该告诉他？", guests=seats)
        for _ in range(3):
            room = act(room, action="next")
        assert [row["speaker"] for row in room["lines"]] == seats + seats[:1]
