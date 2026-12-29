"""Resolve explicit bibliographic constraints independently of the answer model."""

import re
import unicodedata

# Chinese catalogue titles, not subject glosses. Unrecognised works still use the planner.
WORKS = {
    "申辩篇": "Apology", "申辩": "Apology", "克里托篇": "Crito", "克力同": "Crito",
    "美诺篇": "Meno", "会饮篇": "Symposium", "理想国": "Republic", "斐多篇": "Phaedo",
    "尼各马可伦理学": "Nicomachean Ethics", "政治学": "Politics", "诗学": "Poetics",
    "修辞学": "Rhetoric", "论语": "Analects", "光学": "Opticks",
    "自然哲学的数学原理": "Principia", "自然哲学之数学原理": "Principia", "原理": "Principia",
    "法哲学原理": "Philosophy of Right", "精神现象学": "Phenomenology of Spirit",
    "资本论": "Capital", "共产党宣言": "Manifesto of the Communist Party",
    "查拉图斯特拉如是说": "Thus Spake Zarathustra", "善恶的彼岸": "Beyond Good and Evil",
    "道德谱系学": "Genealogy of Morals", "论道德的谱系": "Genealogy of Morals",
    "计算机器与智能": "Computing Machinery and Intelligence", "论可计算数": "On Computable Numbers",
    "纯粹理性批判": "Critique of Pure Reason", "永久和平论": "Perpetual Peace",
    "道德形而上学奠基": "Fundamental Principles of the Metaphysic of Morals",
    "通论": "General Theory of Employment", "就业、利息和货币通论": "General Theory of Employment",
    "就业、利息与货币通论": "General Theory of Employment",
}
BOOKS = "学而 为政 八佾 里仁 公冶长 雍也 述而 泰伯 子罕 乡党 先进 颜渊 子路 宪问 卫灵公 季氏 阳货 微子 子张 尧曰".split()
_ROMAN = "I II III IV V VI VII VIII IX X XI XII XIII XIV XV XVI XVII XVIII XIX XX".split()


def work_name(text):
    titles = re.findall("《([^》]+)》", text)
    if len(titles) != 1:
        return ""
    title = titles[0].replace("論語", "论语").split("·")[0]
    if "EDVAC" in title.upper():
        return "First Draft of a Report on the EDVAC"
    return WORKS.get(title, "")


def number(s):
    if s.isdecimal():
        return int(s)
    if s.upper() in _ROMAN:
        return _ROMAN.index(s.upper()) + 1
    if "十" in s:
        a, b = s.split("十", 1)
        if len(a) <= 1 and len(b) <= 1 and "十" not in b:
            return 10 * (number(a) if a else 1) + (number(b) if b else 0)
    return "零一二三四五六七八九".find(s) if len(s) == 1 else -1


def locator(text, classical=False):
    text = unicodedata.normalize("NFKC", text).translate(str.maketrans("論語顏淵為學", "论语颜渊为学"))
    result = {}
    if classical:
        match = re.search(r"(?:论语|Analects|[》篇])?\s*(?<![\d.])(\d{1,2})[:.·](\d{1,3})(?!\d)", text, re.I)
        if match:
            result.update(book=int(match[1]), chapter=int(match[2]))
        for i, name in enumerate(BOOKS, 1):
            if re.search(rf"(?:[《·]|论语){name}(?=[篇》\s第\d]|$)|{name}篇", text):
                result["book"] = i
    for unit, value in re.findall(r"\b(Book|Chapter|Section)\s+([IVXL]+|\d+)\b", text, re.I):
        result[unit.lower()] = number(value)
    for value, unit in re.findall(r"第([一二三四五六七八九十零\d]{1,4})(卷|章|节)", text):
        result[{"卷": "book", "章": "chapter", "节": "section"}[unit]] = number(value)
    return result


def conflicts(requested, actual):
    return any(actual.get(k, v) != v for k, v in requested.items())


def ambiguous_excerpt(text):
    """A translation spanning several sayings is not a single citable chapter."""
    return len(re.findall(r"\b(?:CHAP\.|CHAPTER)\s+(?:[IVXL]+|\d+)\b", text)) > 1


def quotation_matches(question, body):
    """A literal quotation carries more information than a thematic similarity."""
    def clean(value):
        return re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", value).casefold())
    phrases = re.findall(r"[“「『‘\"]([^”」』’\"]{4,120})[”」』’\"]", question)
    return {clean(p) for p in phrases if len(clean(p)) >= 4 and clean(p) in clean(body)}
