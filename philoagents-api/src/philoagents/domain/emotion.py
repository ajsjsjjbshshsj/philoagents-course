"""Socrates' wire protocol. Only an unfinished suffix needs buffering."""
import re

EMOTIONS = frozenset({"calm", "questioning", "laughing", "serious", "thinking", "surprised"})
_TAG = re.compile(r"<([^<>\n]*)>")
_PARTIAL = re.compile(r"<(?:[A-Za-z_][^<>\n]*)?$")


def split_emotion(text: str) -> tuple[str, str]:
    parser = EmotionStream()
    body = parser.feed(text)
    tail, emotion = parser.finish()
    return body + tail, emotion


DIALOGUE_START = "【对白】"


def public_text(content) -> str:
    """Read only OpenAI text deltas, never reasoning, tool, or metadata blocks."""
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "".join(
        part if isinstance(part, str) else part["text"]
        for part in content
        if isinstance(part, str) or (
            isinstance(part, dict)
            and part.get("type") in {"text", "output_text"}
            and isinstance(part.get("text"), str)
        )
    )


def visible_reply(raw: str) -> tuple[str, str]:
    """Keep the same public content in the graph and on the wire."""
    _, marker, text = raw.rpartition(DIALOGUE_START)
    # An unframed short line is still a valid fallback from a small model.
    # Reject unframed drafts rather than putting them in the next prompt.
    if not marker and (len(text) > 160 or text.count("\n") > 3 or "<think>" in text):
        raise ValueError("Expected a short Socrates reply")
    return split_emotion(text.lstrip())


class DialogueStream:
    """Emit only a framed dialogue. Unframed replies wait for node validation."""

    def __init__(self):
        self.started = False
        self.prefix = ""

    def feed(self, chunk: str) -> str:
        if self.started:
            return chunk
        self.prefix = (self.prefix + chunk).lstrip()
        if self.prefix.startswith(DIALOGUE_START) and self.prefix[len(DIALOGUE_START):].strip():
            self.started = True
            return self.prefix[len(DIALOGUE_START):].lstrip()
        # Stop accumulating once the first characters disqualify this frame.
        self.prefix = self.prefix[:len(DIALOGUE_START)]
        return ""


class EmotionStream:
    def __init__(self):
        self.pending = ""

    def feed(self, chunk: str) -> str:
        # A label may be split anywhere, even between the newline and '<'.
        text = self.pending + chunk
        last = text.rfind("<")
        end = len(text)
        if last >= 0:
            candidate = text[last:].rstrip()
            on_own_line = "\n" in text[:last] and not text[:last].rsplit("\n", 1)[-1].strip()
            unfinished = on_own_line and ">" not in candidate and "\n" not in candidate
            if unfinished or _PARTIAL.fullmatch(candidate) or _TAG.fullmatch(candidate):
                end = last
        body = text[:end].rstrip()
        self.pending = text[len(body):]
        # Never display a known label repeated by the model mid-reply.
        return _TAG.sub(lambda m: "" if m[1] in EMOTIONS else m[0], body)

    def finish(self) -> tuple[str, str]:
        bare_comparison = "\n" not in self.pending and self.pending.strip() == "<"
        candidate = self.pending.strip()
        tag = _TAG.fullmatch(candidate)
        self.pending = ""
        if tag and tag[1] in EMOTIONS:
            return "", tag[1]
        # A bare '<' can also be ordinary prose.
        return ("<" if bare_comparison else ""), "calm"
