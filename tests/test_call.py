import time

import pytest

from my_pet_agent.call import (
    after_the_call,
    answer_to,
    asks_to_stop,
    is_call,
    is_echo,
    is_japanese,
    is_only_name,
    says_name,
    spoken_language,
)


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


def test_another_name():
    answer_to({"ko": "초코", "ja": "チョコ"})
    for text in (
        "초코",
        "초코 뭐 해?",
        "초코야, 뭐 해?",
        "잘 자 초코",
        "チョコ、今日は何曜日？",
        "ねえちょこちゃん。",
    ):
        assert is_call(text), text
    for text in ("모모야, 뭐 해?", "モモ、今日は何曜日？", "momo", "어제 산 초코 우유 어디 뒀지?"):
        assert not is_call(text), text
    assert is_only_name("초코야!") and is_only_name("チョコちゃん")
    assert spoken_language("ja", "ちょこや。", "ja") == "ko"


def test_a_name_that_ends_in_a_consonant():
    answer_to({"ko": "달콩", "ja": "さくら"})
    assert is_only_name("달콩아!")
    assert is_call("サクラ、おはよう。")


def test_peach_is_only_a_call_when_the_name_sounds_like_it():
    assert is_call("桃、おはよう。")
    answer_to({"ko": "모모", "ja": "さくら"})
    assert not is_call("桃、おはよう。")
    answer_to({"ko": "모모", "ja": "桃子"})
    for text in ("桃子、おはよう。", "おはよう、桃子。", "あの桃子ちゃん、見て。"):
        assert is_call(text), text


@pytest.mark.parametrize(
    ("text", "rest"),
    [
        ("모모 화면 봐", "화면봐"),
        ("야 모모야, 화면 봐", "화면봐"),
        ("モモちゃん、見て", "見て"),
        ("화면 봐", "화면봐"),
    ],
)
def test_the_rest_of_a_sentence_after_the_call(text, rest):
    assert after_the_call(text) == rest


@pytest.mark.parametrize(
    "text",
    [
        "멈춰!",
        "멈추어.",
        "멈춰 주세요",
        "모모 멈춰?",
        "멈춰, 모모야",
        "번역 멈춰 줘",
        "통역 좀 멈춰 줄래?",
        "번역 그만해.",
        "그만 그만",
        "이제 그만해 줘",
        "번역 꺼 줘",
        "번역 끝",
        "번역을 멈춰 줘",
        "번역은 이제 그만",
        "통역을 꺼 줘",
        "번역하는 거 멈춰 줘",
        "멈춰 봐",
        "잠깐만 멈춰 봐",
        "그만 번역해",
        "그만 좀 해",
        "그만 말해 줘",
        "이제 그만해도 돼",
        "번역 좀 꺼 줘",
        "번역 이제 꺼 줘",
        "번역은 이제 됐어",
        "번역 이제 안 해도 돼",
        "스톱",
        "止めて",
        "とめてよ",
        "やめて",
        "もうやめて",
        "モモ、やめて",
        "ストップ",
        "翻訳を止めて",
        "翻訳やめてください",
        "翻訳終わり",
    ],
)
def test_somebody_asks_to_stop(text):
    assert asks_to_stop(text)


@pytest.mark.parametrize(
    "text",
    [
        "모모야",
        "이제",
        "번역",
        "끝",
        "꺼 줘",
        "번역을",
        "번역해 봐",
        "번역하는 거 좋아",
        "번역 좀 해 줘",
        "이제 됐어",
        "잠깐만",
        "이제 그만 봐",
        "그만 좀 봐",
        "그만큼",
        "안 멈춰",
        "멈추지 마",
        "차가 멈췄어",
        "그만두고 싶어서 회사에 말했어",
        "め",
        "だめ",
        "めて",
        "止めた",
        "止めないで",
        "やめてほしくない",
    ],
)
def test_somebody_does_not_ask_to_stop(text):
    """The microphone hears more than orders, and live translation has to go on."""
    assert not asks_to_stop(text)


@pytest.mark.parametrize(
    "words", ["그만 좀 ", "그만 번역 ", "번역 좀 멈춰 봐 ", "もう翻訳を止めて", "止めていいよね"]
)
def test_a_long_sentence_does_not_hold_the_pet_up(words):
    began = time.perf_counter()
    assert not asks_to_stop(words * 24 + "왜 이래")
    assert time.perf_counter() - began < 0.5


SAID = "옛날 옛적 깊은 산속에 작은 토끼가 살았어. 토끼는 매일 아침 숲을 한 바퀴 돌았대."


@pytest.mark.parametrize(
    "text",
    [
        "깊은 산속에 작은 토끼가 살았어",
        "토끼는 매일 아침 수풀 한 바퀴 돌았대",
        "깁은 산속에 작은 토끼가 살았어",
    ],
)
def test_the_pet_knows_its_own_voice(text):
    """The last two are written down wrongly, as it happens with the sound of speakers."""
    assert is_echo(text, SAID)
    assert not is_echo(text, "")


def test_the_pet_knows_its_own_voice_in_japanese():
    assert is_echo("うさぎは毎朝森を一周していた", "うさぎは毎朝、森を一周していたんだって。")


@pytest.mark.parametrize(
    "text",
    [
        "작은 토끼가",  # A user can ask that, too.
        "토끼는 매일 아침 숲을 한 바퀴 그만해",
        "토끼는 매일 아침 숲을 한 바퀴 돌았대 응",
        "그 토끼 이름이 뭐야",
        "엄마 나 밥 이따 먹을게",
        "멈춰",
        "",
    ],
)
def test_what_may_be_from_the_user_is_not_taken_for_the_pets_voice(text):
    assert not is_echo(text, SAID)


def test_the_name_is_found_anywhere():
    assert says_name("나는 모모라고 해!") and says_name("私はモモだよ")
    assert not says_name("옛날 옛적에") and not says_name("")


def test_the_pet_is_told_to_stop_by_its_own_name():
    answer_to({"ko": "초코", "ja": "チョコ"})
    assert asks_to_stop("초코야, 멈춰") and asks_to_stop("チョコちゃん、止めて")
    assert not asks_to_stop("모모야, 멈춰")
