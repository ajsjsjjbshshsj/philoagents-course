"""Server-owned Socrates pacing. Keep directives out of message history."""
import re

from langchain_core.messages import HumanMessage, SystemMessage


_DIRECT_QUESTION = re.compile(
    r"[?？]$|你(?:自己)?(?:觉得|认为|怎么看|如何看|还记得|记不记得)|在你看来|"
    r"你(?:的看法|的观点)|什么(?:来着|呢|呀|啊)?$|"
    r"\b(?:what do you think|in your opinion|do you remember)\b", re.I
)


def turn_directive(state: dict) -> list[SystemMessage]:
    if state["philosopher_name"] != "Socrates":
        return []
    # Retrieval may have appended tool messages after the player's question.
    latest = next(
        (m.content for m in reversed(state.get("messages", [])) if isinstance(m, HumanMessage)),
        "",
    )
    if isinstance(latest, str) and _DIRECT_QUESTION.search(latest.strip()):
        return [SystemMessage(content=(
            "只用陈述句直接回答。问你记不记得时只说记得的事实。答完就停，不要提问，也别用问句打趣。"
        ))]
    # Pace questions without prescribing a subject or callback on any turn.
    if state.get("question_streak", 0) > 0:
        return [SystemMessage(content="本轮不要提问。直接回应对方刚说的话，谈谈你的看法。")]
    return []


def completed_turn(state: dict, response) -> dict:
    if state["philosopher_name"] != "Socrates" or response.tool_calls:
        return {}
    asks = any(mark in response.content for mark in ("?", "？"))
    return {
        "turn_index": state.get("turn_index", 0) + 1,
        "question_streak": state.get("question_streak", 0) + 1 if asks else 0,
    }
