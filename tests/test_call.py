import pytest

from my_pet_agent.call import is_call, is_japanese, is_only_name, spoken_language


@pytest.mark.parametrize(
    "text",
    [
        "모모야",
        "모모야, 오늘 며칠이야?",
        "야 모모야 뭐 해",
        "모모 안녕.",
        "오늘 뭐 할까 모모야?",
        "잘 자 모모",
        "モモ、今日は何曜日？",
        "ももちゃん、おはよう。",
        "ねえ、もも今ちょっと暇なんだ。",
        "桃も今日は何曜日。",
        "おやすみ、モモちゃん。",
        "あの、モモちゃん、今日は何曜日？",
    ],
)
def test_calls(text):
    assert is_call(text)


@pytest.mark.parametrize(
    "text",
    [
        "뭐 뭐야 그게?",
        "어제 산 모모 인형 어디 뒀지?",
        "오늘 뭐 먹을까?",
        "",
        "桃が食べたい。",
        "昨日買った桃どこ？",
        "でももう遅いよ。",
        "私ももう寝るね。",
        "これももらっていい？",
        "今日ももう終わりだね。",
        "それももっと早く言ってよ。",
        "でももし雨だったらどうする？",
        "犬ももふもふだね。",
        "桃太郎の話知ってる？",
    ],
)
def test_not_calls(text):
    assert not is_call(text)


def test_only_name():
    assert is_only_name("모모야!")
    assert is_only_name("모모야, 모모야.")
    assert not is_only_name("모모야 안녕")


@pytest.mark.parametrize("text", ["もも。", "桃も。", "ねえ桃も。", "モモちゃん！", "ねえ、もも。", "Momo."])
def test_only_name_in_japanese(text):
    assert is_only_name(text)


@pytest.mark.parametrize("text", ["ねえ", "ももちゃん、おはよう。"])
def test_more_or_less_than_the_name_in_japanese(text):
    assert not is_only_name(text)


@pytest.mark.parametrize(
    ("guess", "text", "language"),
    [
        ("ko", "아니.", "ko"),
        ("ja", "ももちゃん、おはよう。", "ja"),
        ("ja", "ねえもも。", "ja"),
        ("ja", "ももや。", "ko"),  # "모모야!" as the recognizer may write it.
        ("ja", "고마워。", "ko"),
        ("ja", "こ마わ。", "ko"),
    ],
)
def test_clear_sentences_decide_the_language(guess, text, language):
    assert {spoken_language(guess, text, so_far) for so_far in ("ko", "ja")} == {language}


@pytest.mark.parametrize(
    ("guess", "text"), [("ja", "もも。"), ("ja", "うん。"), ("zh", "うん。"), ("en", "Momo.")]
)
def test_short_sentences_keep_the_language(guess, text):
    assert [spoken_language(guess, text, so_far) for so_far in ("ko", "ja")] == ["ko", "ja"]


def test_the_language_of_an_answer():
    assert is_japanese("今日は日曜日だよ。")
    assert not is_japanese("오늘은 일요일이야.")
    assert not is_japanese("일본어로 안녕은 こんにちは라고 해.")
