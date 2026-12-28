import asyncio
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from langgraph.checkpoint.memory import InMemorySaver

from philoagents.infrastructure import companions as c


@pytest.fixture
def book(monkeypatch):
    data = {}

    def read(identity):
        return deepcopy(
            data.get(identity, dict(_id=identity, revision=0, enabled=False, notes=[]))
        )

    def replace(key, doc, upsert):
        matched = read(key["_id"])["revision"] == key["revision"]
        if matched:
            data[key["_id"]] = deepcopy(doc)
        return SimpleNamespace(matched_count=int(matched), upserted_id=None)

    monkeypatch.setattr(c, "read", read)
    monkeypatch.setattr(
        c,
        "get_database",
        lambda: {"companion_profiles": SimpleNamespace(replace_one=replace)},
    )
    return data


def test_note_permissions_and_conflicts(book):
    key = uuid4()
    identity = c.profile_id("a", "plato", key)

    def do(action, rev, **kw):
        return c.command(
            identity, c.Command(companion_key=key, action=action, revision=rev, **kw)
        )

    with pytest.raises(ValueError):
        do("save", 0, text="未开启")
    do("enable", 0)
    n = do("save", 1, text="我在准备考研")["notes"][0]
    assert "考研" not in str(c.directives(identity, "你觉得友谊是什么"))
    assert "准备考研" in c.directives(identity, "考研怎么选专业")[-1].content
    assert not c.directives(c.profile_id("b", "plato", key), "考研")
    assert not c.directives(c.profile_id("a", "kant", key), "考研")
    assert not c.directives(c.profile_id("a", "plato", uuid4()), "考研")
    with pytest.raises(c.Conflict):
        do("clear", 1)
    do("save", 2, note_id=n["id"], text="我在学画画")
    assert not c.directives(identity, "考研")
    do("disable", 3)
    assert not c.directives(identity, "画画")
    assert do("delete", 4, note_id=n["id"])["notes"] == []


def test_graph_recall_without_persisting_note(book, monkeypatch):
    with patch(
        "philoagents.application.conversation_service.workflow.nodes.get_tools",
        return_value=[],
    ):
        from philoagents.application.conversation_service import (
            generate_response as service,
        )
        from philoagents.application.conversation_service.workflow import nodes

        graph = service.create_workflow_graph().compile(checkpointer=InMemorySaver())
    assert not service._thread_config("player", "scope")["callbacks"]
    monkeypatch.setattr(service, "_graph", graph)
    monkeypatch.setattr(nodes, "context", lambda *_: "")
    book["scope"] = dict(enabled=True, notes=[dict(text="我的考研目标是历史学")])
    seen = []

    def reply(inputs):
        assert "历史学" not in str(inputs["turn_directive"])
        seen.append(inputs["messages"][-1].content)
        return AIMessage(content="慢慢来。<calm>")

    monkeypatch.setattr(
        nodes, "get_philosopher_response_chain", lambda: RunnableLambda(reply)
    )

    async def test():
        args = ("我该考研吗？", "socrates", "Socrates", "", "", "")
        _, state = await service.get_response(*args, companion_id="scope")
        assert "历史学" in seen[-1]
        assert seen[-1].endswith("【本轮发言】我该考研吗？")
        assert "历史学" not in str(state)
        await service.get_response(*args)
        assert "历史学" not in seen[-1]
        book["scope"]["enabled"] = False
        async for _ in service.get_streaming_response(*args, companion_id="scope"):
            pass
        assert "历史学" not in seen[-1]

    asyncio.run(test())


def test_recall_limits_and_topic_switch(book):
    book["x"] = dict(
        enabled=True,
        notes=[
            dict(text="我从会计跨专业考研，想学天文学。"),
            dict(text="我养了一只橘猫叫栗子。"),
        ],
    )
    msg = str(c.directives("x", "你还记得我想考什么专业吗？"))
    assert "天文学" in msg and "栗子" not in msg
    assert "栗子" in str(c.directives("x", "你还记得我的猫叫什么吗？"))
    general = str(c.directives("x", "你觉得天文学的意义是什么？"))
    for followup in ("为什么？", "你为什么这么说？", "那你觉得呢？"):
        assert "独立问题" not in str(c.directives("x", followup))
    assert "独立问题" in general and "考研" not in general
    assert "考研" in str(c.directives("x", "你觉得我适合考研吗？"))
    assert "不记得" in str(c.directives("y", "你还记得我的猫叫什么吗？"))


def test_rapport(book):
    from datetime import datetime
    from philoagents.domain.rapport import STAGES, TONE

    def score(text):
        return c.after_turn("a", text, "嗯。", datetime(2026, 10, 20, tzinfo=c.TZ))[
            "gained"
        ]

    for spam in ["好", "哈哈哈" * 15, "下次聊聊" * 4, "这是一段长文" * 100]:
        assert score(spam) == 0
    assert not c.after_turn("a", "好长的一个故事", " ")
    assert not book
    assert score("今天很开心") == 1
    assert score("今天很开心！！ 123") == 0
    assert score("我认为自由就是能选择自己的道路") == 2
    assert score("我不同意，因为受人胁迫时作出的选择并不自由") == 3
    assert c.view(book["a"])["rapport"]["points"] == 6
    assert "recent" not in c.view(book["a"])
    assert c.view(c.read("b"))["rapport"]["points"] == 0
    for i, (points, title) in enumerate(STAGES):
        book["a"].update(points=points)
        assert c.view(book["a"])["rapport"]["title"] == title
        assert c.directives("a", "我觉得人得活得清醒。")[0].content == TONE[i]
        for msg in ("你好", "你还记得我叫什么吗？", "你认为勇敢是什么？"):
            assert TONE[i] not in str(c.directives("a", msg))
    book["a"].update(day_points=23)
    assert score("我觉得诚实也有它的代价") == 1
    assert score("在朋友面前也如此吗") == 0
    assert (
        c.after_turn(
            "a", "在朋友面前也如此吗", "嗯。", datetime(2026, 10, 21, tzinfo=c.TZ)
        )["gained"]
        == 1
    )


@pytest.mark.parametrize("mode", ["answer", "dismiss", "clear"])
def test_next_day_question(book, mode):
    from datetime import datetime, timedelta, timezone

    night = datetime(2026, 10, 18, 15, 59, tzinfo=timezone.utc)
    tomorrow = night + timedelta(minutes=1)
    key = uuid4()

    def command(action, now=night, **kw):
        return c.command(
            "a",
            c.Command(
                companion_key=key, revision=book["a"]["revision"], action=action, **kw
            ),
            now,
        )

    q = "谁来衡量你的快乐？"

    def turn(msg, now=night):
        return c.after_turn("a", msg, "别急。" + q, now)

    from philoagents.domain.dialogue_style import question_from

    assert not question_from("没有问号。")
    assert not question_from("问题太长" * 40 + "？")
    assert not turn("明天我想休息")["question_offer"]
    assert not turn("获得自由也有代价")["question_offer"]
    assert not turn("获得自由也有代价")["question_offer"]
    assert turn("孤独也许很珍贵")["question_offer"] == q
    assert not command("read")["pending"]
    with pytest.raises(c.Conflict):
        command("pin", text="假的问题？")
    pending = command("pin", text=q)["pending"]
    assert not pending["returning"]
    assert command("read", tomorrow)["pending"]["returning"]
    assert not c.directives("a", "如何读书")
    assert not c.after_turn("a", pending["prefix"] + "快乐", "", tomorrow)
    assert turn("换个话题吧", tomorrow)["companion"]["pending"]
    if mode == "answer":
        result = turn(pending["prefix"] + "我", tomorrow)
        assert result["gained"] == 0
        assert not result["companion"]["pending"]
    else:
        assert not command(mode, tomorrow)["pending"]
    assert not turn("我还想进一步了解", night)["question_offer"]


@pytest.mark.parametrize(
    "text",
    [
        "什么是勇敢？",
        "你觉得勇敢是什么？",
        "换个话题，我想聊诗。",
        "读书有什么意义？",
        "What is courage?",
    ],
)
def test_fresh_topic(text):
    from philoagents.domain.dialogue_style import independent

    assert independent(text)


@pytest.mark.parametrize(
    "text",
    [
        "你觉得我该怎么办？",
        "你怎么看刚才的例子？",
        "为什么？",
        "这和勇敢有什么关系？",
        "你还记得我叫什么吗？",
        "关于「什么是自由？」，我想好了。",
    ],
)
def test_follow_up(text):
    from philoagents.domain.dialogue_style import independent

    assert not independent(text)


def test_topic_reset_is_prompt_only(book, monkeypatch):
    from langchain_core.messages import HumanMessage, ToolMessage
    from philoagents.application.conversation_service.workflow import nodes

    captured = []

    def reply(data):
        captured.append(data)
        return AIMessage(content="我也怕过。<calm>")

    monkeypatch.setattr(
        nodes, "get_philosopher_response_chain", lambda **kwargs: RunnableLambda(reply)
    )
    old = HumanMessage(content="给我的书摊取名半页。")
    current = HumanMessage(content="你觉得勇敢是什么？")
    call = AIMessage(content="", tool_calls=[dict(name="look", args={}, id="id")])
    tool = ToolMessage(content="courage", tool_call_id="id")
    state = dict(
        messages=[old, current, call, tool],
        summary="半页",
        philosopher_id="socrates",
        philosopher_name="Socrates",
        philosopher_style="",
        philosopher_perspective="",
        philosopher_context="",
    )
    config = {"configurable": {"companion_id": "scope"}}
    asyncio.run(nodes.conversation_node(state, config))
    assert captured[-1]["messages"] == [current, call, tool]
    assert captured[-1]["summary"] == ""
    assert "60字" in str(captured[-1]["turn_directive"])
    assert state["messages"][0] is old and state["summary"] == "半页"
    state["messages"][1] = HumanMessage(content="详细说说你刚才的看法")
    asyncio.run(nodes.conversation_node(state, config))
    assert captured[-1]["summary"] == "半页" and captured[-1]["messages"][0] is old
    assert "120字" in str(captured[-1]["turn_directive"])


def test_stage_boundaries_change_the_move():
    from philoagents.domain.rapport import STAGES, TONE, tone_for

    text = "我认为只要讨人喜欢就值得。"
    assert len(set(TONE)) == len(STAGES)
    assert tone_for({}, "I think otherwise.") == TONE[0]
    for level, (points, _) in enumerate(STAGES[1:], 1):
        assert tone_for({"points": points - 1}, text) == TONE[level - 1]
        assert tone_for({"points": points}, text) == TONE[level]
    assert tone_for({"points": 100}, "我认为这样做对吗？") is None


def test_question_sources():
    from philoagents.domain.dialogue_style import question_offer

    assert question_offer(2, "我想去摆摊", "你愿意先试几天？") == (None, None)
    assert question_offer(3, "我想去摆摊", "你愿意先试几天？不急着回答。") == (
        "你愿意先试几天？",
        "dialogue",
    )
    assert question_offer(3, "我也想开店", "这值得一试。") == (None, None)
    assert question_offer(4, "你还记得我吗？", "不记得。") == (None, None)
    assert question_offer(4, "我想开店", "你觉得呢？")[1] == "reflection"
    assert question_offer(5, "我喜欢烤面包", "好主意。")[1] == "reflection"


@pytest.mark.parametrize("action", ["skip", "pin"])
def test_optional_reflection_on_statement_only_turns(book, action):
    from datetime import datetime, timedelta

    now = datetime(2026, 10, 18, 23, 59, tzinfo=c.TZ)

    def turn(msg, when=now):
        return c.after_turn("id", msg, "先试一天也好。", when)

    for text in ("我想换个工作", "一直拿不定主意", "我怕会后悔"):
        assert not turn(text)["question_offer"]
    result = turn("我想开家名叫半页的书店")
    offer = result["question_offer"]
    assert result["question_source"] == "reflection" and "小尝试" in offer
    assert "半页" not in offer and offer not in str(book["id"])

    def do(act):
        return c.command(
            "id",
            c.Command(
                companion_key=uuid4(),
                action=act,
                revision=book["id"]["revision"],
                text=offer,
            ),
            now,
        )

    pending = do(action)["pending"]
    if action == "pin":
        assert pending["source"] == "reflection" and pending["text"] == offer
        assert not turn("换个话题聊历史")["question_offer"]
        do("dismiss")
    else:
        assert not pending
    assert not turn("下次尝试读书")["question_offer"]
    assert turn("我想去学画画", now + timedelta(minutes=1))["question_offer"]
