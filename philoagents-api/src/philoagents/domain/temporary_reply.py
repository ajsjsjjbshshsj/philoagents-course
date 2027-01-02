"""These local notices are never model messages or turns."""

from philoagents.domain.readings import READINGS, UnsupportedAnswer

# Per-character pause and closing lines. The UI adds a separate status label.
LINES = {
    "socrates": ("朋友，容我再想一想。稍后我们接着问。", "朋友，今天就问到这里。"),
    "plato": ("这个念头还不够清楚。让我们稍后再谈。", "今天的对话先停在这里。"),
    "aristotle": ("容我先理一理头绪，稍后再与你细说。", "今天先把讨论收在这里。"),
    "confucius": ("且容我再思，稍后与你细谈。", "今日言止于此，明日再叙。"),
    "newton": ("容我再推敲片刻，稍后接着谈。", "今天就算到这里，明日再续。"),
    "hegel": ("这个思路暂且停一停。稍后再继续。", "今天的讨论先告一段落。"),
    "marx": ("我得再想一想，稍后咱们接着谈。", "今天咱们就讨论到这里。"),
    "nietzsche": ("给我片刻安静，稍后再来交锋。", "今天到此为止，明天再来交锋。"),
    "turing": ("我的思路卡住了。稍后再试一次吧。", "今天的推演就到这里。"),
    "von-neumann": ("让我理清这一步，稍后咱们再推演。", "今天的推演先停在这一步。"),
    "kant": ("容我再斟酌片刻，稍后再答复你。", "今日的讨论就到这里。"),
    "keynes": ("容我稍作思量，过一会儿再谈。", "今天就谈到这里，明日再会。"),
}


class InsufficientEvidence(ValueError):
    """The current source request has no sufficiently supported answer."""


def temporary_reply(speaker, reason):
    pause, closing = LINES.get(speaker, ("容我想一想，稍后再谈。", "今天就谈到这里。"))
    notice = closing + "请在北京时间零点后再来。" if reason == "trial_budget" else pause
    if reason == "timeout":
        notice += "（本轮等待超时，未保存。）"
    if reason == "insufficient_evidence":
        notice = "这点我还找不到可靠的依据。可以补充书名或章节，也可以直接问「你怎么看……」继续聊。（本轮未保存。）"
    if reason == "unconfirmed_source" and speaker in READINGS:
        note = READINGS[speaker]
        notice = f"本轮回答未能核实，未保存。编者导读（{note.reference}）\n{note.summary}"
    return {"kind": "fallback", "reason": reason, "notice": notice, "response": ""}


def failure_reason(error):
    """LangGraph and the OpenAI client may wrap the metered transport error."""
    while error is not None:
        if isinstance(error, TimeoutError):
            return "timeout"
        if isinstance(error, InsufficientEvidence):
            return "insufficient_evidence"
        if isinstance(error, UnsupportedAnswer):
            return "unconfirmed_source"
        body = getattr(error, "body", None)
        if isinstance(body, dict):
            detail = body.get("error", body)
            if isinstance(detail, dict) and detail.get("code") == "trial_budget":
                return "trial_budget"
        if getattr(error, "code", None) == "trial_budget":
            return "trial_budget"
        error = error.__cause__
    return "model_unavailable"
