"""Server-owned Socrates pacing. Keep directives out of message history."""
import re

from langchain_core.messages import HumanMessage, SystemMessage


# Without punctuation, match requests at a clause boundary, not fragments
# embedded in a statement such as “我在想你觉得我很奇怪”.
_DIRECT_QUESTION = re.compile(
    r"""
    [？?]$ |
    (?:^|[，,。！!？?：:；;\n])\s*
    (?:那么?|所以|请问|我想知道)?\s*
    (?:
        你(?:自己)?(?:觉得|认为|怎么看|如何看|还记得|记不记得) | 在你看来 |
        (?:请?说说|我想听听)?你的(?:看法|观点)(?:呢|是什么|如何)?$ |
        (?:[我你](?:刚才|之前|刚刚)|(?:刚才|之前|刚刚)[我你])
            (?:说|问|提)[^，。！？]*什么(?:来着|呢|呀|啊)?$ |
        (?:what\s+do\s+you\s+think|in\s+your\s+opinion|do\s+you\s+remember)\b
    )
    """,
    re.IGNORECASE | re.VERBOSE,
)
_RHETORICAL = re.compile(r"我还能说什么(?:呢|啊)?[?？]*")


def turn_directive(state: dict) -> list[SystemMessage]:
    if state["philosopher_name"] != "Socrates":
        return []
    # Retrieval may have appended tool messages after the player's question.
    latest = next(
        (m.content for m in reversed(state.get("messages", [])) if isinstance(m, HumanMessage)),
        "",
    )
    text = latest.strip() if isinstance(latest, str) else ""
    if _DIRECT_QUESTION.search(text) and not _RHETORICAL.fullmatch(text):
        return [SystemMessage(content=(
            "只用陈述句直接回答。问你记不记得时只说记得的事实。答完就停，不要提问，也别用问句打趣。"
        ))]
    # Pace questions without prescribing a subject or callback on any turn.
    if state.get("question_streak", 0) >= 2:
        return [SystemMessage(content="本轮不要提问。用一句观察、感想或玩笑回应，说完就停。")]
    return []


def completed_turn(state: dict, response) -> dict:
    if state["philosopher_name"] != "Socrates" or response.tool_calls:
        return {}
    asks = any(mark in response.content for mark in ("?", "？"))
    return {
        "turn_index": state.get("turn_index", 0) + 1,
        "question_streak": state.get("question_streak", 0) + 1 if asks else 0,
    }
