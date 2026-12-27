"""The pet's eyes: a picture of the screen, taken only for a question the user wants it to look for.

The picture goes to Claude with that question and is never written to a file.
"""

import base64
import ctypes
import re
from ctypes import wintypes

from PySide6.QtCore import QBuffer, Qt
from PySide6.QtGui import QGuiApplication, QPixmap, QScreen

from my_pet_agent.call import KUDASAI, PLEASE, after_the_call, plain_letters

LONGEST_SIDE = 1568  # Pixels. Claude reads normal text at this size, and a larger picture makes it slower.
NEAREST_MONITOR = 2

SCREEN = "(?:화면|스크린|画面|すくりーん)"

# These words open the eyes at once. For all others Claude says whether it needs to see the screen, which
# takes longer. So remarks ("화면 봐서 눈 아파", "画面を見て疲れた") and refusals must not count as a request.
_TELL = (
    f"(?:알려|말해|설명해|번역해|해석해|요약해|정리해|확인해|골라|찾아|읽어|답해|도와|가르쳐|추천해){PLEASE}"
)
_KOREAN = (
    f"{SCREEN}(?:을|도|좀|한번만?|다시|또|잠깐만?|지금|같이|얼른|빨리|여기|이거|이것)*"
    f"(?:봐(?:{PLEASE}|봐(?!도|서|야)|이거|이게)|(?:읽어|확인해)(?:{PLEASE}|봐$|$)"
    f"|보(?:고|면서)(?!있).{{0,15}}{_TELL})"
    f"|{SCREEN}에?(?:지금)?뭐가?보(?:여(?:요?$|.{{0,6}}{_TELL})|이니|(?:이는|인)지.{{0,6}}{_TELL})"
    f"|^(?:내|이|지금|이제|그럼|자)*{SCREEN}(?:을|좀|한번)*봐$"
)
_OSHIETE = (
    f"(?:教えて|言って|説明して|翻訳して|訳して|答えて|読んで|選んで|探して|手伝って|確認して){KUDASAI}"
)
_JAPANESE = (
    f"{SCREEN}(?:を|も|ちょっと|一度|一回|もう一度|もう一回|また|今|これ|ここ)*"
    f"(?:[見み]て(?:{KUDASAI}|(?:こ[れのこ].{{0,10}})?(?:何|なに|なん|どれ|どう|どこ)(?!も))|[見み](?:て|ながら).{{0,12}}{_OSHIETE}"
    f"|(?:の.{{1,6}}を)?(?:読んで|確認して){KUDASAI})"
    f"|{SCREEN}に(?:今)?(?:何|なに)が[見み]える(?:の?$|か.{{0,4}}{_OSHIETE})"
)
LOOK = re.compile(f"{_KOREAN}|{_JAPANESE}")
# The user clearly does not want the pet to look, so Claude may not ask for the screen either.
_REFUSE = (
    "(?:보|봐주)지(?:좀|는|도)*[마말]|그만(?:좀)?(?:봐(?!도)|보[자라]|쳐다)|보기그만|안봐(?:$|도|줘도)|안보고(?:말|답|대답|알려)"
    f"|{SCREEN}(?:을|은|는|도|좀|이제|그만)*(?:그만|보면안|[보읽]지(?:좀|는|도)*[마말않]|볼필요|보는거.{{0,2}}(?:싫|하지)|됐어|싫"
    "|꺼(?:$|줘|도|버)|끄자|끄기|끝$|끝내|닫아|중지|종료|멈춰)"
    "|(?:[見み]|読ま)(?:ないで(?!しょ|す)|なくて)|[見み](?:ちゃ|ては)(?:(?:だめ|駄目)(?!な)|いけ)"
    "|[見み]るな(?![らんの])|[見み]るの.{0,4}(?:やめ|止め|終わ|おしま|いや|嫌|いい)|[見み]て(?:ほしく|欲しく)な"
    f"|{SCREEN}[はをも]?(?:もう)?(?:いい(?:$|よ|です)|やめ|止め|終わり|おしまい|おふ|消して(?:$|くれ$|ください))"
)
REFUSE = re.compile(_REFUSE)
# These may mean it, or something else ("이 팝업 그만 뜨게 해 줘"). They close the eyes, which does no harm:
# Claude can still ask for the screen.
STOP = re.compile(
    f"{_REFUSE}|그만(?!큼|두|둔|둘|뒀)|(?:보|봐주|읽)지(?:좀|는|도)*[마말않못]|보면안|(?:볼|봐줄)필요"
    f"|보는거.{{0,2}}(?:싫|하지)|{SCREEN}.{{0,6}}(?:됐어|싫|꺼(?:$|줘|도|버)|끄자|끄기|끝$|끝내|닫아|중지|종료|멈춰)"
)


def refuses_to_show(text: str) -> bool:
    return REFUSE.search(plain_letters(text)) is not None


def asks_to_stop(text: str) -> bool:
    return STOP.search(plain_letters(text)) is not None


def asks_to_look(text: str) -> bool:
    sentences = map(after_the_call, re.split("[.!?。！？]", text))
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
