"""Reviewed reading notes for concepts whose conditions can span several chunks.

These are editorial summaries, independent of the vector store. Use the player's
own topic, never a model-generated tool query, to select a note. No dialogue or
sample answers belong here.
"""

import re
from dataclasses import dataclass

from philoagents.domain.dialogue_style import asks_for_source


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
        "据柏拉图记述，神谕只说无人比苏格拉底更有智慧。苏格拉底走访自认明智的人后，自己推断他的长处在于不把不知道的事当成知道。这是他的解释。",
    ),
    "plato": Reading(
        r"洞穴寓言|洞喻|(?=.*洞穴)(?=.*[影囚锁光])|allegory of the cave",
        "柏拉图《理想国》第七卷，洞穴寓言",
        "https://classics.mit.edu/Plato/republic.8.vii.html",
        "柏拉图写下苏格拉底与格劳孔的对话，苏格拉底在其中讲述洞喻。囚徒从幼年起便被锁住，不能回头看身后的火和器物。在他们的经验里，墙上投影就是他们给事物命名的对象。",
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
        r"色散|单色光|(?=.*棱镜)(?=.*白光)|(?=.*(?:棱镜|白光|光谱))(?=.*(?:色|折射|分光|光谱|太阳光))|dispersion of light|monochromatic",
        "牛顿《光学》第一卷，第一、二部分",
        "https://www.gutenberg.org/files/33504/33504-h/33504-h.htm",
        "太阳白光含有不同波长的光，玻璃对它们的折射率不同。同一入射条件下紫光比红光偏折更多。检验颜色不变须先分离出近似单色光，再折射仍保留原色。另一个显色实验用两平行棱镜同向折射，在倾斜的纸上颜色更明显。",
    ),
    "hegel": Reading(
        r"主奴|(?=.*主人)(?=.*(?:奴|承认))|相互承认|lordship|master.slave",
        "黑格尔《精神现象学》主奴关系，§§191–193",
        "https://www.marxists.org/reference/archive/hegel/works/ph/phba.htm",
        "真正的承认需要相互性。主人依赖从属者的承认，却没有反过来承认对方是同样独立的自我意识，因而承认是片面而不平等的，仍然是一种承认。",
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
        "原模仿游戏中，一男一女用文字回答，询问者判断谁是男方、谁是女方。让机器替代男方，再比较询问者误判身份的频率是否和原游戏一样高。用这个可比较的问题替代对思考一词的定义之争，不证明意识的本质。",
    ),
    "von-neumann": Reading(
        r"零和(?:游戏|博弈)|混合策略|纯策略|鞍点|极小极大|极大极小|混合战略|猜硬币|mixed strateg|zero.sum|saddle point|minimax",
        "Y. Narahari《博弈论》讲义第10章，两人零和博弈",
        "https://gtl.csa.iisc.ac.in/gametheory/ln/ncp10-zerosum.pdf",
        "有限双人零和博弈中，鞍点对应纯策略均衡。没有鞍点时，任何一对纯策略中至少有一方可以单独改进；某一方仍可能有最优纯策略。最优混合策略按收益矩阵选概率，保证预期收益不低于博弈值。等概率只是特例。",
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
        "企业根据预期收益决定雇用量。消费和投资形成的需求不足时，企业可能在达到充分就业前便停止扩大雇用，仍有人愿意按现行实际工资工作。劳动带来的额外负担称为劳动的边际负效用。",
    ),
}


def reading_for(speaker, question):
    note = READINGS.get(speaker)
    if note and re.search(note.topic, question[:512], re.I | re.S):
        return note
    return None


class UnsupportedAnswer(ValueError):
    """Use an explicitly labelled reading notice instead of committing this draft."""


def source_guidance(speaker, question):
    """Require the relevant comparison, not a catalogue of every related fact."""
    if not reading_for(speaker, question):
        return ""
    if speaker == "von-neumann":
        return ("区分一对策略与单独一方。无鞍点只说明双方不能同时以纯策略达到均衡。"
                "点明一方仍可有最优纯策略。说到保底时，限定为按收益选出的最优策略。")
    if speaker == "turing" and re.search(r"模仿游戏|图灵测试", question):
        return "说清原来一男一女、机器替换男方、前后两组误判率的比较。"
    if speaker == "newton":
        return ("先解释色散。若要补实验，优先讲分离近似单色光后再折射仍保留原色。"
                "不要混同双棱镜显色实验和检验单色光的实验。")
    if speaker == "kant":
        return "普遍化须说明行动者能同时意愿该准则成为普遍法则。"
    if speaker == "keynes":
        return "如需讲工人愿意接受的工资，明确为现行实际工资。"
    return ""


def _check_comparison(speaker, question, body):
    if speaker == "turing" and re.search(r"模仿游戏|图灵测试", question) and re.search(
        r"思考|代替|替代|误判|比较|怎么玩|如何进行", question
    ):
        if not ("男" in body and "女" in body
                and re.search(r"机器|计算机|电脑", body)
                and re.search(r"代替|取代|替代|换|替身|顶替|替下|代男|代A|扮演", body)
                and re.search(r"误判|判断错误|判断错|认错|猜错|犯错|出错|分辨错|辨错", body)
                and re.search(r"次数|比例|几率|一样多|率|常常", body)):
            raise UnsupportedAnswer(source_guidance(speaker, question))
    if speaker == "newton" and re.search(r"再折射|二次折射|第二[块个枚只]?棱镜|双棱镜", body):
        if re.search(r"更明显|更显著|显色|更鲜明|更鲜艳", body):
            if not all(term in body for term in ("平行", "倾斜")) or not re.search(r"同向|同一方向|相同方向", body):
                raise UnsupportedAnswer("显色实验需平行棱镜同向折射及倾斜的纸面；也可只解释色散。")
        if re.search(r"颜色不变|原色|色彩不变|色不变|保持.{0,3}颜色|颜色保持", body) and not re.search(
            r"单色|单一颜色|单一色|同质光", body
        ):
            raise UnsupportedAnswer("要论证再折射后颜色不变，须说明先分离近似单色光。")


def _check_strategy(body):
    # No pure equilibrium is a statement about a pair. It does not exclude
    # a pure maximin strategy for one player in a rectangular matrix.
    for claim in re.split(r"[。！？；\n]", body):
        if re.search(r"并非|不意味着|不代表|未必|不能说|不一定|不保证|无法保证|不能保证", claim):
            continue
        if re.search(
            r"(?:任何|任一|每一|所有|任意).{0,5}(?:固定|纯策略).{0,10}(?:被|遭|可被|可供).{0,6}(?:利用|针对|击败|克制|破解)"
            r"|(?:双方|两方|两人).{0,3}(?:都|均)(?:必须|只能|得|需要)(?:采用|使用)?(?:混合|随机)", claim
        ) and not re.search(r"策略对|组合|至少一方|配硬币|猜硬币|猜拳|石头剪刀布", claim):
            raise UnsupportedAnswer("无鞍点不排除一方有最优纯策略。请只讲双方不能同时固定出招达到均衡。")
        if re.search(r"混合策略.{0,14}(?:保证|确保|锁定|保住|守住).{0,10}(?:下限|保底|博弈值|最低)", claim):
            if not re.search(r"最优|最佳|极大极小|极小极大|恰当|合适|适当|按收益|依收益", claim):
                raise UnsupportedAnswer("保证博弈值需要最优策略，不能泛指任意混合。")


def check_reading(speaker, question, body):
    """Narrow checks for known contradictions and broken drafts, not a truth scorer."""
    if not reading_for(speaker, question):
        return
    if asks_for_source(question) and re.search(r"[\u4e00-\u9fff]", body):
        _check_comparison(speaker, question, body)
    if re.search(r"[\u4e00-\u9fff]_[a-z]+[\u4e00-\u9fff]", body, re.I):
        raise UnsupportedAnswer("有残缺的中英文拼接，改用完整中文。")
    if asks_for_source(question) and re.search(r"^[^。！？?]*[？?]", body) and not re.search(
        r"《|第.{1,6}[篇章节]|讲义|百科|出处|无法确认|不能确定|chapter|section", body, re.I
    ):
        raise UnsupportedAnswer("草稿只作反问，直接解释问题并注明作品。")
    if speaker == "socrates" and re.search(r"神谕(?:直接|明确)?(?:命令|叫|要求|嘱咐)我.{0,12}(?:知|懂)", body):
        raise UnsupportedAnswer("区分神谕的陈述与自己的推论。")
    if re.search(r"编者(?:导读|指出|认为|说)|核对要点", body):
        raise UnsupportedAnswer("删去内部栏目和编辑说明，直接指出作品或研究者。")
    if speaker == "keynes" and re.search(r"劳动的?边际效用", body):
        raise UnsupportedAnswer("注意劳动的边际负效用，若无须引入此术语就省略。")
    if speaker == "plato" and re.search(r"记述者[是为]?苏格拉底", body):
        raise UnsupportedAnswer("苏格拉底是书中讲述洞喻的对话人物，柏拉图是作者。")
    if speaker != "von-neumann":
        return
    _check_strategy(body)
    # A distribution can be specified in a particular game. Reject generic
    # prescriptions, while allowing counterexamples and qualified claims.
    for claim in re.split(r"[。！？；\n]|但是|然而", body):
        if re.search(
            r"不一定|不必|未必|并非|不保证|不总是|未要求|不见得|不意味着|不能保证|并不|不等于|"
            r"不是等概率|不能说|并无保证|不总能|不可保证|不一定要|不能确保|不可能保证|不能一概",
            claim,
        ):
            continue
        if re.search(r"(?:唯有|只有|必须|只能)(?:采用)?(?:随机|混合)", claim) and not re.search(
            r"没有鞍点|无鞍点|不存在鞍点|硬币|猜拳|石头剪刀布", claim + question
        ):
            raise UnsupportedAnswer("只有缺少纯策略鞍点时才需讨论必须混合的理由。")
        if re.search(r"硬币|猜拳|石头剪刀布|特例|特定|对称收益", claim + question):
            continue
        if re.search(
            r"(?:等概率|均匀|各半|各一半|五五开).{0,18}(?:保住|保证|确保|最优|均衡)"
            r"|(?:最优|必须|应当|总要).{0,10}(?:等概率|均匀混合|各半|各一半|五五开)", claim
        ):
            raise UnsupportedAnswer("不能笼统保证等概率最优。请说明概率如何依赖收益。")
