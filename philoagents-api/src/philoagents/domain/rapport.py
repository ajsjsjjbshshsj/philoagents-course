"""Auditable, conservative scoring of completed player turns. No model calls."""

import hashlib
import re
import unicodedata

STAGES = ((0, "陌生人"), (20, "相识"), (50, "熟人"), (100, "知己"), (200, "思想同伴"))
DAILY_LIMIT = 24
# One conversational move per stage. Facts and explicit recall take priority.
TONE = (
    "彼此还生疏。先弄清他话里最关键的一个词，别急着下判断或猜他的心思。",
    "像街头又碰见的朋友。用第一人称说你自己会怎么选，给一个朴素的理由。",
    "熟人之间直说。用一个假设的小反例试试他的观点，别绕弯，也别编亲历。",
    "亲近到可以承认自己的矛盾。说出你也会为难的两头，不替对方分析心理。",
    "一起推敲。保留他话里站得住的部分，用「我们」把原先的主张改成一句更准确的话。",
)
_STANCE = re.compile(
    r"我认为|我觉得|我选择|我宁愿|我更愿意|我在想|我不同意|不认同|在我看来|"
    r"只要|一定要|就应该|\bi (?:think|believe|prefer|disagree)\b",
    re.I,
)


def tone_for(profile, text):
    """Avoid turning a factual answer or acknowledgement into a staged debate."""
    if not _STANCE.search(text) or text.rstrip().endswith(("?", "？")):
        return None
    return TONE[relationship(profile)["level"]]


def relationship(profile):
    points = profile.get("points", 0)
    level = max(i for i, (limit, _) in enumerate(STAGES) if points >= limit)
    return {
        "points": points,
        "level": level,
        "title": STAGES[level][1],
        "next": STAGES[level + 1][1] if level + 1 < len(STAGES) else None,
    }


def award(profile, text, day):
    """Use distinct tiers, not stacked bonuses. Never store player text for scoring."""
    clean = re.sub(r"[^a-z一-龥]", "", unicodedata.normalize("NFKC", text).lower())
    if (
        len(clean) < 4
        or len(text) > 360
        or len(set(clean)) < 4
        or re.fullmatch(r"(.{1,60})\1+", clean)
        or len(set(zip(clean, clean[1:]))) < len(clean) * 0.45
    ):
        return 0
    fingerprint = hashlib.sha256(clean.encode()).hexdigest()
    recent = profile.get("recent", [])
    if fingerprint in recent:
        return 0
    daily = profile.get("day_points", 0) if profile.get("score_day") == day else 0
    points = 1
    if len(clean) >= 9 and re.search(
        r"我认为|我觉得|我更愿意|我选择|我宁愿|在我看来|我的看法|i(think|believe|prefer)",
        clean,
    ):
        points = 2
    if (
        len(clean) >= 14
        and re.search(r"不同意|不认同|反对|未必|不一定|可是|但是|反例|disagree", clean)
        and re.search(
            r"(因为|比如|例如|假如|如果|理由是|试想|because|forexample).{4,}", clean
        )
    ):
        points = 3
    gain = min(points, DAILY_LIMIT - daily)
    if gain <= 0:
        return 0
    profile.update(
        points=profile.get("points", 0) + gain,
        score_day=day,
        day_points=daily + gain,
        recent=[*recent[-31:], fingerprint],
    )
    return gain
