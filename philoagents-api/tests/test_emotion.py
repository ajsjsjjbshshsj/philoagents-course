import pytest

from philoagents.domain.emotion import (
    EMOTIONS, DialogueStream, EmotionStream, split_emotion, visible_reply,
)


def test_dialogue_frame_and_unframed_fallback():
    raw = "【对白】早。\n<laughing>"
    stream = DialogueStream()
    assert "".join(stream.feed(c) for c in raw) == "早。\n<laughing>"
    assert visible_reply(raw) == ("早。", "laughing")
    assert visible_reply("平常的短句。") == ("平常的短句。", "calm")
    draft = "未完成的草稿" * 60
    assert DialogueStream().feed(draft) == ""
    with pytest.raises(ValueError):
        visible_reply(draft)
    assert visible_reply(draft + raw) == ("早。", "laughing")


@pytest.mark.parametrize("raw,expected", [
    ("对白：你说得有道理。", "你说得有道理。"),
    ("对白:  我不同意。", "我不同意。"),
    ("对话：先让我想想。", "先让我想想。"),
    ("对白也能成为证据。", "对白也能成为证据。"),
    ("我说的是这句对白：你好。", "我说的是这句对白：你好。"),
    ("对。", "对。"),
])
def test_leading_label_only_and_split_frames(raw, expected):
    # An unsupported frame still waits for final validation before display.
    assert DialogueStream().feed(raw) == ""
    assert visible_reply(raw) == (expected, "calm")
    framed = "【对白】" + raw + "\n<thinking>"
    assert visible_reply(framed) == (expected, "thinking")
    stream = DialogueStream()
    assert "".join(stream.feed(c) for c in framed) == expected + "\n<thinking>"
    for cut in range(len(framed) + 1):
        stream = DialogueStream()
        assert stream.feed(framed[:cut]) + stream.feed(framed[cut:]) == expected + "\n<thinking>"


@pytest.mark.parametrize("prefix", ["【对活】", "【对对】", "【对面】", "【对对白】", "【对白白】"])
def test_invalid_labels_wait_for_reply_validation(prefix):
    raw = prefix + "你怎么知道？<thinking>"
    assert DialogueStream().feed(raw) == ""
    assert visible_reply(raw) == ("你怎么知道？", "thinking")
    with pytest.raises(ValueError):
        visible_reply(raw + "草稿" * 90)


def test_duplicate_label_after_valid_frame_at_every_split():
    raw = "【对白】【对对白】好，接住了。"
    for cut in range(len(raw) + 1):
        stream = DialogueStream()
        assert stream.feed(raw[:cut]) + stream.feed(raw[cut:]) == "好，接住了。"
    assert visible_reply("【对手】怎样定义对手？")[0] == "【对手】怎样定义对手？"


@pytest.mark.parametrize("prefix", ["【对话】", "【对话】：", "【对白】：", "【对白】对白："])
def test_alternate_frame_is_hidden_on_wire_and_in_history(prefix):
    raw = prefix + "对，先听你说。<serious>"
    stream = DialogueStream()
    assert "".join(stream.feed(c) for c in raw) == "对，先听你说。<serious>"
    assert visible_reply(raw) == ("对，先听你说。", "serious")


@pytest.mark.parametrize("emotion", sorted(EMOTIONS))
def test_stream_every_boundary(emotion):
    text = f"好。\n\n1 < 2 也对。\r\n<{emotion}>  \n"
    for cut in range(len(text)):
        parser = EmotionStream()
        visible = parser.feed(text[:cut]) + parser.feed(text[cut:])
        assert visible == "好。\n\n1 < 2 也对。"
        assert parser.finish() == ("", emotion)
    parser = EmotionStream()
    assert "".join(parser.feed(c) for c in text) == "好。\n\n1 < 2 也对。"
    assert parser.finish() == ("", emotion)


@pytest.mark.parametrize("suffix", ["", "\n<angry>", "<thi", "\n<THINKING>", " \n"])
def test_fallback(suffix):
    assert split_emotion("你好" + suffix) == ("你好", "calm")


@pytest.mark.parametrize("suffix", ["<坏标签>", "<123>", "< angry >", "</angry>", "<>", "<"])
def test_malformed_label_line_does_not_leak(suffix):
    parser = EmotionStream()
    assert "".join(parser.feed(c) for c in "早。\n" + suffix) == "早。"
    assert parser.finish() == ("", "calm")


def test_keeps_regular_text_and_streams_immediately():
    parser = EmotionStream()
    assert parser.feed("好。") == "好。"
    assert parser.feed("1 <") == "1"
    assert parser.feed(" 2") == " < 2"
    assert split_emotion("1<2") == ("1<2", "calm")
    assert split_emotion("甲<calm>乙\n<serious>") == ("甲乙", "serious")
