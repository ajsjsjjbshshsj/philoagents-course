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
