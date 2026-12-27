import pytest

from my_pet_agent import lookup


@pytest.mark.parametrize(
    "text",
    [
        "모모야, 이거 조사해 줘",
        "스팀 겨울 할인 언제 끝나는지 조사해 줘",
        "파이썬 최신 버전 좀 찾아봐 줘",
        "내일 날씨 찾아봐",
        "이 오류 검색해 줘",
        "인터넷에서 검색 좀 해 줄래?",
        "환율 알아봐 줘",
        "한번 찾아봐 줄 수 있어?",
        "그거 조사 좀 해 봐",
        "조사 부탁해",
        "검색해서 알려 줘",
        "찾아보고 알려 줘",
        "맛집 좀 찾아 줘",
        "웹에서 찾아 줄래?",
        "다시 찾아봐 줘",
        "환율 찾아보고 메모해 줘",
        "화면 봐 줘, 이 오류 찾아봐 줘",
        "노래 제목 뭔지 찾아봐 줬으면 좋겠어",
        "이거 검색해 보고 말해 줘",
        "モモちゃん、これ調べて",
        "マインクラフトの最新バージョンを調べて",
        "明日の天気調べてくれる？",
        "ネットで検索して",
        "検索してみて",
        "近くのラーメン屋さんを探して",
        "調べて教えて",
        "ちょっと調べといて",
        "検索お願い",
        "それ、ググって",
        "これについて調べてほしい",
    ],
)
def test_words_that_ask_for_a_lookup(text):
    assert lookup.asked_for(text)


@pytest.mark.parametrize(
    "text",
    [
        "심심해",
        "조사하지 마",
        "찾아보지 마",
        "검색 안 해 줘도 돼",
        "어제 검색해 봤는데 안 나와",
        "내가 조사해 봐서 알아",
        "조사 과제 하기 싫어",
        "검색 기록 지우는 법 알아?",
        "검색해 줘서 고마워",
        "찾아봐도 없어",
        "찾아봐서 고마워",
        "열쇠 찾았어",
        "경찰 조사가 시작됐대",
        "검색 엔진 뭐가 좋아?",
        "내가 찾아볼게",
        "친구가 찾아봐 준대",
        "한참 찾아봤어",
        "설문 조사 했어",
        "그거 알아?",
        "알아 봤자 소용없어",
        "알아서 해 줘",
        "네가 알아서 정리해 줘",
        "엄마가 나 찾아 줬어",
        "調べ物してる",
        "昨日調べた",
        "調べなくていいよ",
        "調べてくれてありがとう",
        "検索しても出てこない",
        "調べてるところ",
        "さがしものが見つからない",
        "自分で調べるね",
        "警察が調べてる",
        "調べてもらった",
    ],
)
def test_other_talk_asks_for_no_lookup(text):
    assert not lookup.asked_for(text)


@pytest.mark.parametrize(
    "answer",
    [
        "그건 잘 모르겠어. 찾아볼까?",
        "조사해 줄까?",
        "검색해 볼까?",
        "今はわからないんだ。調べてみようか？",
        "調べてみる？",
    ],
)
def test_the_pet_can_offer_a_lookup(answer):
    assert lookup.offered(answer)


@pytest.mark.parametrize("answer", ["같이 놀까?", "응, 찾아봤어.", "調べたよ。"])
def test_other_answers_offer_nothing(answer):
    assert not lookup.offered(answer)


@pytest.mark.parametrize(
    "text",
    [
        "응",
        "응응, 부탁해",
        "그래 줘",
        "모모야, 응",
        "해 줘",
        "그렇게 해 줘",
        "うん、お願い",
        "はい、お願いします",
        "いいよ",
    ],
)
def test_a_plain_yes(text):
    assert lookup.agrees(text)


@pytest.mark.parametrize(
    "text",
    [
        "아니, 됐어",
        "괜찮아",
        "응? 뭐라고?",
        "좋아하는 게 뭐야?",
        "어떻게?",
        "いいえ",
        "もういいよ",
        "大丈夫",
        "応援して",
        "",
    ],
)
def test_no_yes(text):
    assert not lookup.agrees(text)
