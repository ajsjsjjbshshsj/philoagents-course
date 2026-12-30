"""Scripted responses for the offline loopback server only."""
import asyncio

from philoagents.application.roundtable import Line
from philoagents.domain.cast import GUESTS


async def simulated(speaker, topic, lines, command):
    """Scripted interaction for UI checks, not an evaluation of model quality."""
    await asyncio.sleep(.35)
    if "加班" in topic or "躺平" in topic:
        examples = {
            "socrates": ("你说想躺平，是想把生活放下，还是想把别人的尺子放下？", "先分清放弃的是什么"),
            "marx": ("尺子可以放下，可明天的房租还在。能不能停，先得看谁有权定工时。", "退出的代价由谁承担"),
            "nietzsche": ("若你只为了让人看见你敢走，老板的眼光倒还是你的主人。", "不必表演自己的自由"),
        }
    else:
        examples = {
            "socrates": ("先让我问个小问题。假如旁人永远不知道你的选择，你还会这样选吗？", "分清判断与赞许"),
            "marx": ("光问旁人知不知道还不够。一个人若要替另一个人的选择买单，他有发言权吗？", "把决定权还给承担代价的人"),
            "nietzsche": ("你把代价算得很清楚，可最贵的代价，也许是把判断交给了旁人。", "为自己选择的价值负责"),
        }
    if speaker in examples:
        line, point = examples[speaker]
    else:
        line, point = GUESTS[speaker].opening, GUESTS[speaker].perspective[:32]
    if command.action == "speak":
        response = {"socrates": "这里哪个字最需要澄清？", "marx": "谁有条件照这话做，又是谁在付账？",
                    "nietzsche": "这句话里有几分是你自己想要的？"}.get(speaker, "如果大家都这样做，谁会先改变主意？")
        lead = "把条件反过来试试。" if command.challenge else "我听见了。"
        line = lead + "你说「" + command.text[:24] + "」，" + response
    elif lines:
        from philoagents.application.roundtable import NAMES
        last = lines[-1]
        if any(row["speaker"] == speaker for row in lines):
            line = "你说「" + last["point"] + "」，可这两件事若只能选一件，你肯先放下哪一件？"
        line = NAMES[last["speaker"]] + "，" + line
    return Line(line=line, point=point, emotion="serious" if speaker == "marx" else "questioning")
