"""Lightweight checks on research answers before their buffered release."""

import hashlib
import json
import re
import unicodedata

from philoagents.domain.citation import ambiguous_excerpt, conflicts, locator, quotation_matches
from philoagents.domain.emotion import EMOTIONS
from philoagents.domain.temporary_reply import InsufficientEvidence

_SUBSECTION = re.compile(r"(?<![\d.])(\d{1,3})\.(\d{1,3})(?!\d)")
_RANGE = re.compile(r"(\d+)\.(\d+)\s*[–—~至到-]\s*(\d+)\.(\d+)")


def _plain(value):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", value).casefold())


def parse_decision(raw, passages, *, question="", proof=None, scorer=None):
    """A positive decision needs an actual span in the selected body, never just a title."""
    try:
        data = json.loads(raw)
    except (ValueError, TypeError) as exc:
        raise InsufficientEvidence() from exc
    if not isinstance(data, dict) or data.get("status") != "answered":
        raise InsufficientEvidence()
    number = data.get("source")
    if type(number) is not int or not 1 <= number <= len(passages):
        raise InsufficientEvidence()
    quote, body = data.get("quote"), data.get("reply")
    if not isinstance(quote, str) or not isinstance(body, str) or not body.strip():
        raise InsufficientEvidence()
    label, _, text = passages[number - 1].partition("\n")
    span = _plain(quote)
    if len(span) < (4 if re.search("[一-鿿]", span) else 12) or span not in _plain(text):
        raise InsufficientEvidence()
    classical = "论语" in label or "Analects" in label
    if re.search("[一-鿿]", question) and ambiguous_excerpt(text):
        raise InsufficientEvidence()
    # A literal quotation that is present in a different numbered saying
    # must not be silently attributed to another saying on the same topic.
    if classical:
        quoted = set().union(*(quotation_matches(question, p.partition("\n")[2]) for p in passages))
        if quoted and not quotation_matches(question, text):
            raise InsufficientEvidence()
    actual = locator(label, classical)
    requested = locator(question, classical)
    claimed = locator(body, classical)
    if conflicts(requested, actual) or conflicts(claimed, actual) or conflicts(requested, claimed):
        raise InsufficientEvidence()
    if classical and any(actual.get(key) != value for key, value in {**claimed, **requested}.items()):
        raise InsufficientEvidence()
    # Check the text *around the chosen quote*, not the title or the best unrelated
    # fragment in the pool. Use positions in canonical public text for offline audit.
    start = _plain(text).index(span)
    score = None
    if question and scorer:
        subject = re.sub("《[^》]+》", "", question).strip(" ，。？")
        if len(text) > 480:
            left, right = 0, len(text)
            while left < right:
                mid = (left + right) // 2
                if len(_plain(text[:mid])) < start:
                    left = mid + 1
                else:
                    right = mid
            offset = min(max(0, left - 195), len(text) - 480)
            text = text[offset:offset+480]
        scores = scorer(subject or question, [text])
        if scores is not None:
            score = round(scores[0], 3)
            if score < -5.2:
                raise InsufficientEvidence()
    if proof is not None:
        proof.update(offset=start, length=len(span), spanSHA256=hashlib.sha256(span.encode()).hexdigest(),
                     type="commentary" if "斯坦福哲学百科" in label else "text")
        if score is not None:
            proof["focus_logit"] = score
    body = body.strip()
    if (re.search(r"【对白】|<[^>]+>|(?:资料|证据|材料|文献|片段)(?:还|仍|暂时)?(?:不足|不够|无法核实)"
                  r"(?!时|的(?:情况|条件))|(?:不能|无法)(?:据此|直接)?(?:核实|查证)", body)
            or re.search(r"这(?:是|些是).{0,22}(?:原话|原文)[。！]?$", body)):
        raise InsufficientEvidence()
    if "斯坦福哲学百科" in label:
        if re.search(r"(?:我在《|原文(?:是|说|写道|如下)|原话(?:是|如下)|直接引自)", body):
            raise InsufficientEvidence()
        if "斯坦福哲学百科" not in body:
            body = "据斯坦福哲学百科的解读，" + body
    # Never attach a different volume to an explicitly numbered source.
    book = re.search(r"\bBook (VIII|VII|VI|IV|IX|III|II|I|V|X)\b", label, re.I)
    if book:
        index = "I II III IV V VI VII VIII IX X".split().index(book[1].upper()) + 1
        if any(n not in {str(index), "一二三四五六七八九十"[index-1]}
               for n in re.findall(r"第([一二三四五六七八九十\d]+)卷", body)):
            raise InsufficientEvidence()
    emotion = data.get("emotion")
    return body, emotion if isinstance(emotion, str) and emotion in EMOTIONS else "calm", number


def check_source_reply(question, body, facts):
    if re.search("[一-鿿]", question) and not re.search("原文|英文|英语|外文|双语|术语", question):
        prose = re.sub(r"《[^》]+》|https?://\S+", "", body)
        # Allow initialisms, units, proper names and terms quoted by the player.
        for word in re.findall(r"(?<![A-Za-z])[a-z]{3,}(?![A-Za-z])", prose):
            if word not in question:
                raise InsufficientEvidence()
    if not re.search(r"节|章|§|第|[–—~至到-]\s*\d+\.\d+|section", body, re.I):
        return
    cited = set(_SUBSECTION.findall(body))
    if not cited:
        return
    # A closing marker without any following text is not evidence for that section.
    observed = set()
    for part in (facts or "").split("\n\n"):
        for match in _SUBSECTION.finditer(part):
            if len(part[match.end():].strip(" .。:：\n")) >= 12:
                observed.add(match.groups())
    for chapter, first, other, last in _RANGE.findall(body):
        if chapter != other or not 0 <= int(last) - int(first) <= 15:
            raise InsufficientEvidence()
        cited.update((chapter, str(n)) for n in range(int(first), int(last) + 1))
    if not cited <= observed:
        raise InsufficientEvidence()
