import asyncio
import json

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableLambda

from philoagents.domain.debate import Debate, current, using


def test_all_portraits_have_independent_arguments():
    from philoagents.domain.cast import PORTRAITS
    from philoagents.domain.debate import ANGLES

    assert set(ANGLES) == set(PORTRAITS)
    assert len(set(ANGLES.values())) == 12


def test_rebuttal_only_sees_the_actual_challenge_not_the_first_suggestion():
    game = Debate(None, [
        ("可以按时走", "举个不影响升职的例子"),
        ("工作都交接好了", "要是同事交接出了错，谁来负责？"),
    ], "我负责交接。")
    messages = game.messages(HumanMessage(content=game.message))
    assert len(messages) == 3 and "升职" not in str(messages)
    assert "交接出了错" in messages[1].content and "我负责交接" in messages[2].content
    text, _ = game.parse_counterexample('{"condition":"可他答应过要交付","question":"该由谁负责？"}')
    assert text == "要是他答应过要交付，该由谁负责？"


def test_counterexample_retries_once_before_publication(monkeypatch):
    from philoagents.application.conversation_service.workflow import nodes

    calls = []
    class Model:
        async def ainvoke(self, inputs, config):
            assert not config.get("metadata", {}).get("live_dialogue")
            calls.append(inputs["debate_task"])
            if len(calls) == 1:
                return AIMessage(content="【对白】好，这个例子我服气。<calm>")
            return AIMessage(content='{"condition":"要是同事得替你收尾，","question":"你还会这样做吗？"}')

    monkeypatch.setattr(nodes, "context", lambda *_: "")
    monkeypatch.setattr(nodes, "get_philosopher_response_chain", lambda **kw: Model())
    game = Debate(None, [("人可以退出竞争", "举个例子。")], "例如准时下班。")
    state = dict(philosopher_id="socrates", philosopher_name="Socrates", philosopher_perspective="",
                 philosopher_style="", philosopher_context="", messages=[HumanMessage(content=game.message)])
    with using(game):
        answer = asyncio.run(nodes.conversation_node(state, {}))
    assert len(calls) == 2 and "重写" in calls[1]
    assert answer["messages"].content == "要是同事得替你收尾，你还会这样做吗？"
    for bad in ("真好。", "你怎么看？", '{"condition":"同事替你做完了","question":"他怎么办？你怎么办？"}',
                '{"condition":"【对白】同事得替你做完","question":"你怎么办"}'):
        with pytest.raises(ValueError):
            Debate.parse_counterexample(bad)


def test_debate_only_credits_real_distinct_player_fragments():
    game = Debate(None, [("我主张可以休息", "这是我的例子"), ("睡眠能恢复体力", "再想想"),
                         ("睡眠能恢复体力！", "后来呢")], "不影响别人的时候才行")
    with using(game):
        assert current() is game
        assert [m.type for m in game.messages(HumanMessage(content=game.message))] == ["human"]
        assert game.receipt()["verdict"] == "unrated"
        with pytest.raises(ValueError):
            game.parse_final('{"reason":"这是我的例子","counter":"睡眠能恢复体力","scope":"伪造的论据","reply":"说来听听"}')
        assert game.evidence is None
        with pytest.raises(ValueError):
            game.parse_final('{"reason":4,"counter":3,"scope":4,"reply":"说来听听"}')
        assert game.evidence is None
        game.parse_final('{"reason":0,"counter":3,"scope":0,"reply":"说来听听"}')
        assert game.evidence == {}
        assert game.receipt()["verdict"] == "challenge"
        game.parse_final('{"reason":2,"counter":3,"scope":4,"reply":"说来听听"}')
        assert game.receipt()["verdict"] == "draw"
        assert set(game.evidence) == {"reason", "scope"}
    assert current() is None


def test_invalid_judgment_is_never_shown_as_dialogue():
    game = Debate(None, [("主张", "反驳")] * 3, "总结")
    for bad in ('not JSON', '[]', '{"reason":"缺少对白字段"}'):
        with pytest.raises(ValueError):
            game.parse_final(bad)
    assert game.evidence is None
    valid = dict(reason=0, counter=0, scope=4, reply="这点我服。", emotion="surprised")
    for invalid in (dict(scope=True), dict(verdict="persuaded"), dict(reply="【理由】1"),
                    dict(reply="<think>草稿</think>"), dict(reply=""), dict(counter=2)):
        with pytest.raises(ValueError):
            game.parse_final(json.dumps({**valid, **invalid}))
        assert game.evidence is None
    assert game.receipt()["verdict"] == "unrated"
    assert game.parse_final(json.dumps(valid)) == ("这点我服。", "surprised")
    assert game.parse_final(json.dumps({**valid, "emotion": "joy"})) == ("这点我服。", "calm")


def test_final_retry_is_bounded_and_uses_this_game_only(monkeypatch):
    from philoagents.application.conversation_service.workflow import nodes

    game = Debate(None, [("我主张休息", "为何"), ("休息能缓解疲惫", "反例"),
                         ("此人已经完成本分", "何时")], "不损害他人利益时")
    calls = []

    def model(data):
        calls.append(data)
        if len(calls) == 1:
            return AIMessage(content="【理由】不能作为对白直接显示")
        return AIMessage(content=json.dumps(dict(loss="反例", answer="完成本分", reason=2,
                                                 counter=3, scope=4, reply="我认。", emotion="surprised")))

    monkeypatch.setattr(nodes, "context", lambda *_: "")
    monkeypatch.setattr(nodes, "get_philosopher_response_chain", lambda **kw: RunnableLambda(model))
    state = dict(philosopher_id="socrates", philosopher_name="Socrates", philosopher_perspective="",
                 philosopher_style="", philosopher_context="", summary="昨天聊过读书",
                 messages=[AIMessage(content="昨天的开场"), HumanMessage(content=game.message)])
    with using(game):
        answer = asyncio.run(nodes.conversation_node(state, {}))
    assert len(calls) == 2
    assert calls[0]["summary"] == "" and "昨天" not in str(calls)
    assert len(calls[0]["messages"]) == 1
    assert answer["messages"].content == "我认。"
    assert answer["emotion"] == "surprised"
    assert game.receipt()["verdict"] == "persuaded"


def test_closing_does_not_mistake_a_concession_for_an_answer():
    game = Debate(None, [
        ("我有权退出竞争。", "举个例子？"),
        ("准时交活，早点回家。", "要是年底先裁按时下班的人，你还坚持吗？"),
        ("同事不用替我干活。", "你已经化解了这个反例。"),
    ], "只要没转嫁负担就可以。")
    [prompt] = game.messages(HumanMessage(content=game.message))
    evidence = json.loads(prompt.content)
    assert "裁" in evidence["第二轮反例"]
    game.parse_final('{"loss":"裁员","answer":"我有积蓄","reason":2,"counter":3,"scope":4,"reply":"好。"}')
    assert "counter" not in game.evidence
    assert evidence["第三轮回应"] == "同事不用替我干活。"
    assert "已经化解" not in prompt.content and prompt.type == "human"
    game.parse_final('{"reason":2,"counter":0,"scope":4,"reply":"你还没说裁员的风险怎么办。"}')
    assert game.receipt()["verdict"] == "draw"
