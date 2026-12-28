"""Reviewed reading notes for concepts whose conditions can span several chunks.

These are editorial summaries, independent of the vector store. Use the player's
own topic, never a model-generated tool query, to select a note. No dialogue or
sample answers belong here.
"""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Reading:
    topic: str
    reference: str
    url: str
    summary: str


READINGS = {
    "socrates": Reading(
        r"神谕|德尔斐|自知无知|自知其无知|(?=.*无知)(?=.*智慧)|\bdelphi\b",
        "柏拉图《申辩篇》20e–23b",
        "https://classics.mit.edu/Plato/apology.html",
        "柏拉图记述凯勒丰请问神谕。苏格拉底走访自认明智的人，发现自己略胜之处在于不把不知道的事当成知道。",
    ),
    "plato": Reading(
        r"洞穴寓言|洞喻|(?=.*洞穴)(?=.*[影囚锁光])|allegory of the cave",
        "柏拉图《理想国》第七卷，洞穴寓言",
        "https://classics.mit.edu/Plato/republic.8.vii.html",
        "囚徒从幼年起便被锁住，不能回头看身后的火和器物。在他们的经验里，墙上投影就是他们给事物命名的对象。",
    ),
    "aristotle": Reading(
        r"(?=.*(?:勇敢|勇气))(?=.*(?:中道|鲁莽|怯懦|恐惧))|rashness|cowardice",
        "亚里士多德《尼各马可伦理学》第二卷第六至八章",
        "https://classics.mit.edu/Aristotle/nicomachaen.2.ii.html",
        "勇气关乎恐惧和信心的适度。鲁莽者信心过度，怯懦者恐惧过度而信心不足。中道随具体的人和处境而定，不能取算术平均。",
    ),
    "confucius": Reading(
        r"道之以|齐之以|有耻且格|为政.{0,3}(?:2[.·]3|第三章)|(?=.*(?:德|礼|政令))(?=.*(?:知耻|羞耻|廉耻|刑罚|免罪|礼治|以礼))|analects 2[.:]3",
        "《论语·为政》第二篇第三章",
        "https://zh.wikisource.org/zh-hans/論語/為政第二",
        "原文节选“道之以德，齐之以礼，有耻且格”。本章将政令刑罚下的避罚同德行示范、礼的规范下自觉知耻并改正相对照。",
    ),
    "newton": Reading(
        r"色散|单色光|(?=.*(?:棱镜|白光|光谱))(?=.*(?:色|折射|分光|光谱|太阳光))|dispersion of light|monochromatic",
        "牛顿《光学》第一卷，第一、二部分",
        "https://www.gutenberg.org/files/33504/33504-h/33504-h.htm",
        "太阳白光含有折射程度不同的光。入射条件相同时，紫光比红光偏折更多，棱镜将各色分开。再折射实验须先从光谱分离出近似单色光，才观察到它仍保留原色。",
    ),
    "hegel": Reading(
        r"主奴|(?=.*主人)(?=.*(?:奴|承认))|相互承认|lordship|master.slave",
        "黑格尔《精神现象学》主奴关系，§§191–193",
        "https://www.marxists.org/reference/archive/hegel/works/ph/phba.htm",
        "真正的承认需要相互性。主人依赖从属者的承认，却没有反过来承认对方是同样独立的自我意识，因而承认是片面而不平等的。",
    ),
    "marx": Reading(
        r"剩余价值|必要劳动|剩余劳动|surplus[- ](?:labou?r|value)",
        "马克思《资本论》第一卷，剩余价值率第一节（英文版第九章）",
        "https://www.marxists.org/archive/marx/works/1867-c1/ch09.htm",
        "必要劳动时间里，工人创造相当于劳动力价值的新价值。超出的时间是剩余劳动时间，它创造的剩余价值由资本家占有。",
    ),
    "nietzsche": Reading(
        r"永恒(?:轮回|回归|复归)|最大[的]?重量|eternal (?:return|recurrence)",
        "斯坦福哲学百科《尼采》§6.3 对《快乐的科学》§341 的解读",
        "https://plato.stanford.edu/entries/nietzsche/",
        "《快乐的科学》第341节以假设提出生命的每个细节无限重复的情境。考察自己能否肯定这样的人生，是一种解读。学界对永恒轮回的含义有分歧。",
    ),
    "turing": Reading(
        r"模仿游戏|图灵测试|机器.{0,5}思考|imitation game|turing test",
        "图灵《计算机器与智能》第一节，模仿游戏",
        "https://courses.csail.mit.edu/6.803/pdf/turing.pdf",
        "为避开机器与思考两词的定义争论，图灵提出较明确的替代问题。让机器替代游戏一方，比较询问者根据文字问答作出误判的频率。这个操作没有证明意识或思考的本质。",
    ),
    "von-neumann": Reading(
        r"零和(?:游戏|博弈)|混合策略|纯策略|鞍点|极小极大|极大极小|混合战略|猜硬币|mixed strateg|zero.sum|saddle point|minimax",
        "Y. Narahari《博弈论》讲义第10章，两人零和博弈",
        "https://gtl.csa.iisc.ac.in/gametheory/ln/ncp10-zerosum.pdf",
        "在有限双人零和矩阵博弈中，有鞍点就有纯策略均衡。没有鞍点时，双方不能都固定出招而形成均衡。例如配硬币时，固定选择会被针对，等概率混合可保住博弈值。极小极大定理允许混合，未要求每局都随机。",
    ),
    "kant": Reading(
        r"绝对命令|定言命令|普遍法则|普遍立法|假承诺|虚假承诺|categorical imperative|universal law",
        "康德《道德形而上学奠基》第二章",
        "https://www.gutenberg.org/files/5682/5682-h/5682-h.htm",
        "无条件的道德命令不依赖个人特定目的，准则必须能被同时意愿为普遍法则。例如借钱时人人都可假意许诺还款，许诺便会失去可信性，手段本身将无法成立。",
    ),
    "keynes": Reading(
        r"有效需求|非自愿失业|充分就业|effective demand|involuntary unemployment",
        "凯恩斯《就业、利息和货币通论》第三章",
        "https://www.marxists.org/reference/subject/economics/keynes/general-theory/ch03.htm",
        "企业根据预期收益决定雇用量。消费和投资形成的需求不足时，企业可能在达到充分就业前便停止扩大雇用，仍有人愿意按现行实际工资工作。",
    ),
}


def reading_for(speaker, question):
    note = READINGS.get(speaker)
    if note and re.search(note.topic, question[:512], re.I | re.S):
        return note
    return None
