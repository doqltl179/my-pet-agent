"""The pet's eyes: a picture of the screen, taken only for a question the user wants it to look for.

The picture goes to Claude with that question and is never written to a file.
"""

import base64
import ctypes
import re
from ctypes import wintypes

from PySide6.QtCore import QBuffer, Qt
from PySide6.QtGui import QGuiApplication, QPixmap, QScreen

from my_pet_agent import memos
from my_pet_agent.call import KUDASAI, PLEASE, plain_letters

LONGEST_SIDE = 1568  # Pixels. Claude reads normal text at this size, and a larger picture makes it slower.
NEAREST_MONITOR = 2

SCREEN = "(?:화면|스크린|画面|すくりーん)"

# Only words that ask for it open the eyes. Remarks ("화면 봐서 눈 아파", "画面を見て疲れた"), refusals and
# questions ("화면 보여?") do not: the pet then says how to ask. Missing a request costs less than a wrong
# picture.
# "화면에 메모해 줘" means a note on the screen, and "화면의 밝기 낮추기" or "疲れたって" is the memo itself.
_NOT_ITSELF = "(?!밝기|크기|수리|청소|교체|설정|해상도|明るさ|大きさ|修理|掃除|交換|設定)"
_MEMO = "(?:[메매][모무]|적어|기록|めも|書|記録)"
_TELL = (
    f"(?:알려|말해|설명해|번역해|해석해|요약해|정리해|확인해|골라|찾아|읽어|답해|도와|가르쳐|추천해){PLEASE}"
)
_KOREAN = (
    f"{SCREEN}(?:을|도|좀|한번만?|다시|또|잠깐만?|지금|같이|얼른|빨리|여기|이거|이것)*"
    f"(?:봐(?:{PLEASE}|봐(?!도|서|야)|이거|이게)|(?:읽어|확인해)(?:{PLEASE}|봐$|$)"
    f"|보(?:고|면서)(?!있).{{0,15}}{_TELL})"
    f"|{SCREEN}에?(?:지금)?뭐가?보(?:여(?:요?$|.{{0,6}}{_TELL})|이니|(?:이는|인)지.{{0,6}}{_TELL})"
    f"|{SCREEN}(?:을|도|좀|내용)*{memos.KOREAN}"
    f"|{SCREEN}(?:(?:속|위|안)?에(?:지금)?(?:있는|보이는|나온|나오는|나와있는|뜬|떠있는|적힌|적혀있는|써있는|쓰인)"
    f"|(?:의|에서|속){_NOT_ITSELF}|보(?:고|면서)(?!있))(?:(?!말고|빼고|(?:[다라]고|기){_MEMO}).){{0,25}}{memos.KOREAN}"
    f"|^(?:.{{0,2}}모모야?)?(?:내|이|지금|이제|그럼|자)*{SCREEN}(?:을|좀|한번)*봐$"
)
_OSHIETE = (
    f"(?:教えて|言って|説明して|翻訳して|訳して|答えて|読んで|選んで|探して|手伝って|確認して){KUDASAI}"
)
_JAPANESE = (
    f"{SCREEN}(?:を|も|ちょっと|一度|一回|もう一度|もう一回|また|今|これ|ここ)*"
    f"(?:[見み]て(?:{KUDASAI}|(?:こ[れのこ].{{0,10}})?(?:何|なに|なん|どれ|どう|どこ)(?!も))|[見み](?:て|ながら).{{0,12}}{_OSHIETE}"
    f"|(?:の.{{1,6}}を)?(?:読んで|確認して){KUDASAI}"
    f"|(?:を|も)?{memos.JAPANESE}"
    "|(?:に(?:今)?(?:ある|出て(?:る|いる)|出た|[見み]え(?:て|てい)?る|映って(?:る|いる)|書いてある|書かれ|表示され)"
    f"|の{_NOT_ITSELF}|を[見み](?:て|ながら))(?:(?!じゃなく|(?:って|と){_MEMO}).){{0,25}}{memos.JAPANESE})"
    f"|{SCREEN}に(?:今)?(?:何|なに)が[見み]える(?:の?$|か.{{0,4}}{_OSHIETE})"
)
LOOK = re.compile(f"{_KOREAN}|{_JAPANESE}")
# Generous, and mostly without the word for the screen: closing the eyes by mistake does no harm.
STOP = re.compile(
    "그만(?!큼|두|둔|둘|뒀)|(?:보|봐주|읽)지(?:좀|는|도)*[마말않못]|안봐(?:$|도|줘도)|보면안|(?:볼|봐줄)필요"
    f"|보는거.{{0,2}}(?:싫|하지)|{SCREEN}.{{0,6}}(?:됐어|싫|꺼(?:$|줘|도|버)|끄자|끄기|끝$|끝내|닫아|중지|종료|멈춰)"
    "|(?:[見み]|読ま)(?:ないで(?!しょ|す)|なくて)|[見み](?:ちゃ|ては)(?:だめ|駄目|いけ)|[見み]るな(?![らんの])"
    "|[見み]るの.{0,4}(?:やめ|止め|終わ|おしま|いや|嫌|いい)|[見み]て(?:ほしく|欲しく)な"
    f"|{SCREEN}[はをも]?(?:もう)?(?:いい(?:$|よ|です)|やめ|止め|終わり|おしまい|おふ|消して(?:$|くれ$|ください))"
)


def about_the_screen(text: str) -> bool:
    return re.search(SCREEN, plain_letters(text)) is not None


def asks_to_stop(text: str) -> bool:
    return STOP.search(plain_letters(text)) is not None


def asks_to_look(text: str) -> bool:
    sentences = map(plain_letters, re.split("[.!?。！？]", text))
    return any(map(LOOK.search, sentences)) and not asks_to_stop(text)


def picture() -> str | None:
    """The screen the user works on right now, as a base64 JPEG, or None when Windows gives no picture."""
    seen = _active_screen().grabWindow(0)
    return None if seen.isNull() else _packed(seen)


def _packed(seen: QPixmap) -> str:
    if max(seen.width(), seen.height()) > LONGEST_SIDE:
        fit, smooth = Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        seen = seen.scaled(LONGEST_SIDE, LONGEST_SIDE, fit, smooth)
    buffer = QBuffer()
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    seen.save(buffer, "JPG", 85)
    return base64.b64encode(buffer.data().data()).decode("ascii")


class _MonitorInfo(ctypes.Structure):
    _fields_ = (
        ("size", wintypes.DWORD),
        ("monitor", wintypes.RECT),
        ("work", wintypes.RECT),
        ("flags", wintypes.DWORD),
    )


def _active_screen() -> QScreen:
    """The screen with the window in use. The pet never takes the focus, so it is not the pet's own."""
    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.MonitorFromWindow.argtypes = wintypes.HWND, wintypes.DWORD
    user32.MonitorFromWindow.restype = wintypes.HMONITOR
    user32.GetMonitorInfoW.argtypes = wintypes.HMONITOR, ctypes.POINTER(_MonitorInfo)
    about = _MonitorInfo(size=ctypes.sizeof(_MonitorInfo))
    monitor = user32.MonitorFromWindow(user32.GetForegroundWindow(), NEAREST_MONITOR)
    if user32.GetMonitorInfoW(monitor, ctypes.byref(about)):
        corner = about.monitor.left, about.monitor.top
        for screen in QGuiApplication.screens():
            if screen.geometry().topLeft().toTuple() == corner:  # Qt scales sizes, but not this corner.
                return screen
    return QGuiApplication.primaryScreen()
