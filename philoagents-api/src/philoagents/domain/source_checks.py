"""Lightweight checks on research answers before their buffered release."""

import re

from philoagents.domain.temporary_reply import InsufficientEvidence

_SUBSECTION = re.compile(r"(?<![\d.])(\d{1,3})\.(\d{1,3})(?!\d)")
_RANGE = re.compile(r"(\d+)\.(\d+)\s*[–—~至到-]\s*(\d+)\.(\d+)")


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
