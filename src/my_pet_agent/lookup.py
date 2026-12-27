"""Which words let Claude search the web. It may ask to search at any time, but only these allow it."""

import re

from my_pet_agent.call import CALL, KUDASAI, PLEASE, plain_letters

_END = f"(?:{PLEASE}|줬으면(?:해|좋겠)|$)"
_KOREAN = (
    f"(?:조사|검색)(?:을|를|좀|도|한번|다시|더)*(?:해(?:봐(?!서|도|야))?{_END}|부탁|할래)"
    f"|(?:찾아|알아)봐{_END}|찾아{PLEASE}"
    # "찾아서 알려 줘" and "찾아보고 알려 줘", but not "알아서 해 줘".
    f"|(?:(?:(?:조사|검색)해(?:봐)?|찾아봐?|알아봐)서|(?:(?:조사|검색)해|찾아|알아)보고).{{0,15}}{PLEASE}"
)
_JAPANESE = (
    f"(?:調べ|しらべ|検索し|探し|さがし|ぐぐっ)(?:て(?:おいて|みて)?|といて)(?:{KUDASAI}|.{{0,12}}[てで]{KUDASAI})"
    "|(?:検索|調査)を?(?:お願い|頼む|よろしく)"
)
ASKED = re.compile(f"{_KOREAN}|{_JAPANESE}")
# The pet asks "찾아볼까?" when it does not know something. Then a plain yes is enough.
OFFERED = re.compile("(?:찾아|조사해|검색해)(?:볼까|봐줄까|줄까)|調べ(?:てみ)?(?:ようか|る$)")
YES = re.compile(
    f"(?:{CALL})?(?:응|어|그래(?:줘)?|그렇게|좋아|네|예|그럼|부탁해|해(?:줘|봐)|うん|はい|ええ|いいよ|お願い(?:します)?|おねがい|(?:そう)?して|やって|頼む|ね)+"
    f"(?:{CALL})?"
)


def asked_for(text: str) -> bool:
    return any(map(ASKED.search, _sentences(text)))


def offered(answer: str) -> bool:
    return any(map(OFFERED.search, _sentences(answer)))


def agrees(text: str) -> bool:
    return YES.fullmatch(plain_letters(text)) is not None


def _sentences(text: str) -> list[str]:
    return [plain_letters(sentence) for sentence in re.split("[.!?。！？、,]", text)]
