"""Which words let Claude search the web. It may ask to search at any time, but only these allow it."""

import re

from my_pet_agent.call import CALL, KUDASAI, PLEASE, plain_letters

_END = f"(?:{PLEASE}|줬으면(?:해|좋겠)|$)"
_KOREAN = (
    f"(?:조사|검색)(?:을|를|좀|도|한번|다시|더)*"
    f"(?:해(?:봐봐?(?!서|도|야))?{_END}|부탁(?:$|해(?!서|도|야|봤|줘서)|할게|합니다|드려|드립|드릴게)|할래)"
    f"|(?:찾아|알아)봐봐?{_END}|(?<!내가)찾아볼래|찾아{PLEASE}"
    # "찾아서 알려 줘" and "찾아보고 알려 줘", but not "알아서 해 줘".
    f"|(?:(?:(?:조사|검색)해(?:봐)?|찾아봐?|알아봐)서|(?:(?:조사|검색)해|찾아|알아)보고).{{0,15}}(?:{PLEASE}|(?:말|얘기|대답)해$)"
)
_JAPANESE = (
    f"(?:調べ|しらべ|検索し|探し|さがし|ぐぐっ)(?:て(?:おいて|みて)?|といて)(?:{KUDASAI}|.{{0,12}}[てで]{KUDASAI})"
    "|(?:検索|調査)を?(?:お願い(?!し(?:な|てい?な|た|まし|ませ))|頼む|よろしく)"
)
ASKED = re.compile(f"{_KOREAN}|{_JAPANESE}")
# The pet asks "찾아볼까?" when it does not know something. Then a plain yes is enough.
OFFERED = re.compile(
    "(?:찾아|알아|조사해|검색해)(?:볼까|봐줄까|줄까)|(?:調べ|検索し)(?:て(?:み|あげ))?(?:ようか|る$)|検索する$"
)
YES = re.compile(
    f"(?:{CALL})?(?:"
    "(?:응|어|네|예|넵|그래|좋아|좋지|그럼|그렇게|당연하지|당연히|물론(?:이지)?|오케이|ok)요?"
    "|좀?(?:부탁(?:해|할게|드려|드릴게)요?|부탁(?:합|드립)니다|(?:그래|해)(?:줘|봐|주세)요?)"
    "|うん|はい|ええ|いい[よね]|もちろん|ぜひ|おっけー|ね|頼む|よろしく|お願い(?:します)?|おねがい(?:します)?"
    "|(?:そう)?して(?:ください|くれる)?|やって"
    f")+(?:{CALL})?"
)


def asked_for(text: str) -> bool:
    return any(map(ASKED.search, _sentences(text)))


def offered(answer: str) -> bool:
    return any(map(OFFERED.search, _sentences(answer)))


def agrees(text: str) -> bool:
    letters = plain_letters(text)
    # "네?" means "what did you say?", but the recognizer may write "해 줘" as "해줘?".
    if text.rstrip().endswith(("?", "？")) and not re.search("해줘|부탁|お願い|おねがい|して|頼む", letters):
        return False
    return YES.fullmatch(letters) is not None


def _sentences(text: str) -> list[str]:
    """The letters of each sentence, without the name when it is called at the end."""
    return [re.sub(f"{CALL}$", "", plain_letters(part)) for part in re.split("[.!?。！？、,]", text)]
