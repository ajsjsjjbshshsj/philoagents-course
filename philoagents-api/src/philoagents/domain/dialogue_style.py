"""Per-turn prompting for 3D conversations. Never remove persisted chat history."""

import re

RECALL_CUE = re.compile(r"还记得|上次|记不记得|之前说|我是谁|\bremember\b", re.I)
_GENERAL = re.compile(
    r"你觉得|你认为|在你看来|什么是|是什么|为什么|有何意义|有什么意义|怎么看|what (?:do you think|is)",
    re.I,
)
_DEPENDENT = re.compile(
    r"我|咱|刚才|刚刚|之前|刚说|刚提|前面|上面|接着|继续|关于「|这|那|它|他|她|"
    r"\b(?:me|my|I|that|this|it|they|he|she|earlier)\b",
    re.I,
)
_SWITCH = re.compile(
    r"^(?:换个话题|聊点别的|先不说这个|说点别的|换个问题|new topic\b)", re.I
)
_DETAIL = re.compile(
    r"详细|展开讲|展开说|细说|讲个故事|举几个|一步步|in detail|step by step", re.I
)

# Match a whole value question, not a substring of a request about an author,
# a chapter or a technical term. "What is" by itself says nothing about whether
# a player expects a citation.
_VALUE = (
    r"(?:真正的?|好的?|有意义的|值得过的|美好的|理想的)?(?:勇气|勇敢|爱|爱情|友谊|友情|亲情|幸福|快乐|痛苦|孤独|"
    r"自由|正义|公平|善|善良|恶|美|美德|道德|真理|智慧|尊严|责任|诚实|信任|成功|失败|"
    r"生命|人生|生活|一生|死亡|梦想|选择|善恶|对错|意义|成长|孤独感|耐心|自律|幸福感|善意|"
    r"坚持|放弃|执着|执念|固执|逞强|懦弱|逃避|冲动|理性|自私|宽容|"
    r"(?:人活着|活着|读书|工作|生命|人生|生活)的(?:意义|价值))"
)
_VALUE_QUESTION = re.compile(
    r"(?:(?:换个话题|换个问题|聊点别的)[，,。]?)?(?:请问|你觉得|你认为|在你看来|对你来说|在?你眼中|在?你心中)?[，,]?"
    rf"(?:(?:到底|究竟)?什么(?:才是|算是|是|算|叫做?){_VALUE}|{_VALUE}(?:到底|究竟)?是什么|"
    rf"你(?:怎么|如何)(?:看待?|理解){_VALUE})(?:呢|啊|呀)?"
    r"(?:[，,。？?](?:能不能|可以|能|请)?举个(?:例子|例)吗?)?[。？?!！]*"
)
_VALUE_EXAMPLE = re.compile(
    rf"(?:那|可是|可)?(?:如果|假如|要是|比如)[^《》“”「」？?。！!\n]{{1,50}}[，,]?"
    rf"(?:这|那|这样|这又)?(?:到底|究竟)?(?:算是?|是){_VALUE}[，,]?还是{_VALUE}(?:呢|啊)?[？?。]*"
)
_ENGLISH_VALUE_QUESTION = re.compile(
    r"what (?:is|does) (?:courage|bravery|love|friendship|happiness|freedom|justice|fairness|"
    r"wisdom|truth|virtue|beauty|the meaning of life)(?: mean)?(?: to you)?[?.!]*", re.I,
)


def open_value_question(text: str) -> bool:
    return bool(
        _VALUE_QUESTION.fullmatch(re.sub(r"\s+", "", text))
        or _ENGLISH_VALUE_QUESTION.fullmatch(text.strip())
    )


def value_example(text: str, previous: str) -> bool:
    """A hypothetical contrast can continue a reflection without resetting history."""
    return bool(
        open_value_question(previous) and _VALUE_EXAMPLE.fullmatch(text.strip())
        and not RECALL_CUE.search(text) and not asks_for_source(text)
        and not re.search(r"什么是|是什么|作者|理论|学说|说过|记载|史实|典故|章节|[第卷篇章]\d", text)
    )


def independent(text):
    text = text.strip()
    if RECALL_CUE.search(text) or text.startswith("关于「"):
        return False
    if _SWITCH.search(text) or open_value_question(text):
        return True
    # Keep short and referential follow-ups such as "那你为什么这么说？".
    return bool(
        _GENERAL.search(text)
        and (
            len(re.sub(r"[\W_]", "", text)) >= 6
            or re.search(r"^什么是[一-龥]{2,}", text)
        )
        and not _DEPENDENT.search(text)
    )


def asks_for_source(text):
    return bool(re.search(
        r"依据的作品|出处|根据哪|出自哪|哪本书|哪部作品|请.{0,6}引用|文献|原文|"
        r"(?:给出|提供|注明|列出|标明|标注|附上)(?:一下|具体|相关|可靠|你的|的){0,3}(?:来源|依据|引文|引用)|"
        r"(?:cite|give|name|provide) (?:your |the |a )?sources?|which (?:book|work)",
        text, re.I,
    ))


def research_question(text):
    """Use a bounded search step for independent factual turns, including named works."""
    return asks_for_source(text) or "《" in text or (
        not open_value_question(text) and independent(text)
        and bool(re.search(r"什么是|是什么|what is", text, re.I))
    )


_LENSES = {
    "socrates": "挑出他用的一个词，换个情境试试它还算不算数。",
    "plato": "用一个看得见的小比喻，试出他珍惜的是事物本身还是它在人前的样子。",
    "aristotle": "看他反复过怎样的一天，久了会养成怎样的习惯。",
    "confucius": "想想两人当面说这句话时，哪份好意最容易被听错。",
    "newton": "把看见的事和猜测分开，找一个能区分两种解释的小变化。",
    "hegel": "看他要从谁那里得到承认，这份承认又怎样束缚他。",
    "marx": "看看谁安排他的时间、谁得到好处、代价落在谁身上。",
    "nietzsche": "把旁人的掌声和嘲笑都拿掉，试试他还愿意为哪件事冒险。",
    "turing": "设计一个只改一条线索的小测试，看能不能分辨两种解释。",
    "von-neumann": "让双方换一下出手顺序，看第二个人会怎样回应。",
    "kant": "把他想给自己的例外也许给对方，看看还能不能接受。",
    "keynes": "分清眼前的余地和对明天的预期，试试哪种变化能让人改主意。",
}


def reflection_angle(speaker):
    return _LENSES.get(speaker, "")


def standalone_source_question(text):
    """An explicit request for sources can still refer to a previous argument."""
    if not asks_for_source(text) or RECALL_CUE.search(text):
        return False
    if re.search(r"刚才|刚刚|上文|前面|刚说|提到|上面|继续|接着|你说的|上回|札记|给我|我想起|"
                 r"这(?:个|句|段|一|种|里|本|些|点|话)|那(?:个|句|段|一|种|本)|"
                 r"上述|此前|关于「|它|我的|我说|\b(this|that|those|it|earlier|my)\b", text, re.I):
        return False
    subject = re.split(r"[?？。!！]|给出|注明|说明依据|出处|cite |sources?", text, maxsplit=1, flags=re.I)[0]
    return len(re.sub(r"[\W_]", "", subject)) >= 6


def brevity(text):
    if asks_for_source(text):
        return "直接回答知识问题，不追问玩家个人情况。用第一人称说清关键条件和出处，两三句，最多120字。例子的条件不能省略。"
    if _DETAIL.search(text):
        return "对方想听细节。只展开一个要点，最多四句，不超过120字。"
    return "只回应最重要的一点。一两句，通常20到45字，最多60字。说完就停，不另加总结。"


# These are prompts from the notebook, never attributed to a philosopher.
_REFLECTIONS = (
    (
        r"别人的看法|大家|别人觉得|讨好|评价|面子",
        "假如没人知道我的选择，我还会这样选吗？",
    ),
    (r"开店|书店|摆摊|书摊|创业", "正式开始之前，我能用哪一次小尝试验证自己的想法？"),
    (r"读书|学习|考研|考试|专业", "抛开成绩和证书，我还想弄懂什么？"),
    (r"工作|上班|辞职|跳槽", "换一份工作时，我最希望日子里的哪一刻有所不同？"),
    (r"自由|选择|决定", "为了自己做决定，我愿意承担哪一种代价？"),
    (r"害怕|担心|犹豫|勇敢|失败", "即使还会怕，我也愿意迈出的第一步是什么？"),
    (r"休息|躺平|疲惫|太累", "我怎么知道自己真的歇够了？"),
)


def question_from(reply):
    # Accept a complete question followed by commentary, but never a truncated tail.
    sentences = re.split(r"(?<=[。！？!?])|\n+|(?<=\.)\s+", reply.strip())
    for sentence in reversed(sentences):
        candidate = sentence.strip()
        if (
            6 <= len(candidate) <= 90
            and candidate.endswith(("？", "?"))
            and not re.search(r"[「『“”」』<>]|你觉得呢|你怎么看呢|你说呢", candidate)
        ):
            return candidate
    return None


def question_offer(turns, text, reply):
    if turns < 3 or RECALL_CUE.search(text):
        return None, None
    direct = question_from(reply)
    if direct:
        return direct, "dialogue"
    if turns < 4:
        return None, None
    # No extra model calls or copied private content in a suggested reflection.
    for pattern, question in _REFLECTIONS:
        if re.search(pattern, text):
            return question, "reflection"
    if re.search(r"[一-龥]", text):
        return "今天聊到的哪一点，我明天还想再想一遍？", "reflection"
    return "Which idea from today would I like to revisit tomorrow?", "reflection"
