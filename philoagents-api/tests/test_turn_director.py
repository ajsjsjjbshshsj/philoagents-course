import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from philoagents.application.conversation_service.turn_director import completed_turn, turn_directive


def test_pacing_and_tool_loop():
    state = {"philosopher_name": "Socrates"}
    tool = AIMessage(content="", tool_calls=[{"name": "lookup", "args": {}, "id": "a"}])
    state.update(completed_turn(state, AIMessage(content="是吗？")))
    assert state["question_streak"] == 1
    assert turn_directive(state) == []
    assert completed_turn(state, tool) == {}
    state.update(completed_turn(state, AIMessage(content="Why?")))
    assert state["question_streak"] == 2
    assert "不要提问" in turn_directive(state)[0].content
    assert state["turn_index"] == 2
    state.update(completed_turn(state, AIMessage(content="有意思。")))
    assert state["question_streak"] == 0
    assert turn_directive(state) == []


@pytest.mark.parametrize("text", [
    "没什么", "我也不知道自己想要什么", "我还能说什么呢", "我还能说什么呢？",
    "我在想你觉得我很奇怪", "我尊重你的观点", "我忘了刚才说了什么",
])
def test_statements_do_not_force_direct_answers(text):
    state = {"philosopher_name": "Socrates", "messages": [HumanMessage(content=text)]}
    assert turn_directive(state) == []


@pytest.mark.parametrize("text", [
    "你觉得读书的意义是什么", "读书这件事，你怎么看", "那你认为呢",
    "你刚才说什么", "刚才我说了什么来着", "我刚才说周末想学什么来着",
    "你还记得我说过的话吗", "你喜欢雅典吗？", "我想听听你的看法", "What do you think",
])
def test_direct_question_takes_priority_over_pacing(text):
    state = {
        "philosopher_name": "Socrates",
        "messages": [HumanMessage(content=text)],
        "question_streak": 2,
    }
    assert "直接回答" in turn_directive(state)[0].content


def test_no_scripted_topic_or_callback_after_a_statement():
    for turn in (1, 2, 3, 8, 10):
        state = {"philosopher_name": "Socrates", "turn_index": turn - 1, "question_streak": 0}
        assert turn_directive(state) == []


def test_answer_current_question_without_reviving_prior_topics():
    messages = [HumanMessage(content="我会劝他歇一歇。"), AIMessage(content="好。")]
    state = {"philosopher_name": "Socrates", "turn_index": 2, "messages": messages}
    for question in ("你觉得读书的意义是什么", "你怎么看待勇气", "刚才我说了什么来着？"):
        messages.append(HumanMessage(content=question))
        messages.append(ToolMessage(content="检索结果", tool_call_id="t"))
        hint = turn_directive(state)[0].content
        assert "直接回答" in hint and "不要提问" in hint
        assert "朋友" not in hint and "歇" not in hint
    messages.append(HumanMessage(content="今天夕阳很漂亮。"))
    assert turn_directive(state) == []


def test_no_pacing_for_plato():
    state = {"philosopher_name": "Plato"}
    assert turn_directive(state) == []
    assert completed_turn(state, AIMessage(content="why?")) == {}
