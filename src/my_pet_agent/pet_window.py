"""The pet on the desktop and its speech bubble."""

import ctypes
import math
import random
import re
import time
import winreg
from ctypes import wintypes

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAccessible,
    QAccessibleAnnouncementEvent,
    QColor,
    QFont,
    QGuiApplication,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from my_pet_agent.call import is_japanese
from my_pet_agent.motion import NOD_SECONDS, Motion, Pose, nod, still

ON_TOP = (
    Qt.WindowType.FramelessWindowHint
    | Qt.WindowType.WindowStaysOnTopHint
    | Qt.WindowType.Tool
    | Qt.WindowType.WindowDoesNotAcceptFocus
)
INK = QColor("#4a3b47")
FUR = QColor("#fff6ea")
FUR_SHADE = QColor("#f2d9c9")
BLUSH = QColor(255, 150, 150, 120)
EAR = QColor("#ffc9c2")

SPI_GETSCREENREADER = 0x0046
SW_SHOWNOACTIVATE = 4

CALM_MS = 100  # Breathing and blinking only: the pet is on screen all day.
LIVELY_MS = 33


def breakable(text: str) -> str:
    """A long link or Korean without spaces has no place to break, so it gets some that nobody sees."""
    return re.sub("[!-~]{20}|[가-힣]{12}", "\\g<0>\u200b", text)


def announce(widget: QWidget, text: str) -> None:
    """Have a screen reader say text that appears without getting the focus."""
    QAccessible.updateAccessibility(QAccessibleAnnouncementEvent(widget, text))


def sure(title: str, question: str, about: str, yes: str) -> bool:
    box = QMessageBox(QMessageBox.Icon.Question, title, question)
    box.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)  # Asked for by voice, it would open behind.
    box.setInformativeText(about)
    go = box.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
    no = box.addButton("취소", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(no)  # Enter alone changes nothing.
    box.setEscapeButton(no)
    box.exec()
    return box.clickedButton() == go


def screen_reader_running() -> bool:
    """Ask Windows, because Qt's own flag also turns on for programs that are not screen readers."""
    flag = ctypes.c_int(0)
    ctypes.windll.user32.SystemParametersInfoW(SPI_GETSCREENREADER, 0, ctypes.byref(flag), 0)
    if flag.value:
        return True
    try:  # Narrator does not set the flag above.
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Narrator\NoRoam") as narrator:
            return winreg.QueryValueEx(narrator, "RunningState")[0] == 1
    except OSError:
        return False


def wants_less_motion() -> bool:
    hints = QGuiApplication.styleHints()
    accessibility = hints.accessibility()  # Deleted together with `hints`, so both need a name.
    return accessibility.motionPreference() == Qt.MotionPreference.ReducedMotion


class DesktopWindow(QWidget):
    """A see-through window that stays on the desktop.

    "Show desktop" (Win+D) minimizes it too, and without a taskbar button nobody could bring it back.
    """

    def __init__(self, flags: Qt.WindowType) -> None:
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and self.isMinimized():
            QTimer.singleShot(0, self._come_back)

    def _come_back(self) -> None:
        # Unlike showNormal(), this never asks for the focus of the program in use.
        if self.isVisible():  # A bubble may have been hidden in the meantime.
            ctypes.windll.user32.ShowWindow(wintypes.HWND(int(self.winId())), SW_SHOWNOACTIVATE)


class PetWindow(DesktopWindow):
    moved = Signal()
    clicked = Signal()  # Not when it was dragged somewhere else.
    menu_wanted = Signal(QPoint)

    def __init__(self, name: str) -> None:
        super().__init__(ON_TOP)
        self.rename(name)
        self.setFixedSize(190, 194)
        self._mood = "sleeping"
        self._mood_began = time.monotonic()
        self._mouth = 0.0
        self._watching = self._recording = self._translating = False
        self._motion = Motion()
        self._grabbed_at = self._pressed_at = None
        self._blink_at = time.monotonic() + 3
        self._clock = QTimer(self, interval=CALM_MS)
        self._clock.timeout.connect(self._tick)
        self._clock.start()

    def rename(self, name: str) -> None:
        self.setWindowTitle(name)
        self.setAccessibleName(name)

    def set_mood(self, mood: str) -> None:
        """One of MOOD_NAMES."""
        if mood != self._mood:
            self._mood_began = time.monotonic()
        self._mood = mood
        self._mouth = 0.0
        self._clock.setInterval(LIVELY_MS)  # A later tick slows it down when nothing moves much.
        self._describe()
        self.update()

    def set_watching(self, on: bool) -> None:
        """Show the sign that tells the user that the pet may look at the screen."""
        if self._watching and not on:  # The bubble tells when it looks, but nothing else tells the end.
            announce(self, "화면 보기 꺼짐")
        self._watching = on
        self._describe()
        self.update()

    def set_recording(self, on: bool) -> None:
        """Show the sign that tells the user that the pet records what is done on this PC."""
        self._recording = on
        self._describe()
        self.update()

    def set_translating(self, on: bool) -> None:
        """Show the sign that tells the user that the pet hears and translates what this PC plays."""
        if self._translating and not on:
            announce(self, "실시간 번역 꺼짐")
        self._translating = on
        self._describe()
        self.update()

    def _describe(self) -> None:
        signs = [", 화면 보기 켜짐"] * self._watching + [", 활동 기록 중"] * self._recording
        signs += [", PC 소리 듣는 중"] * self._translating
        self.setAccessibleDescription(MOOD_NAMES[self._mood] + "".join(signs))

    def hop(self) -> None:
        self._motion.hop(time.monotonic())
        self._clock.setInterval(LIVELY_MS)

    def set_mouth(self, level: float) -> None:
        self._mouth = level

    def move_to_corner(self) -> None:
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.right() - self.width() - 40, area.bottom() - self.height() + 6)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed_at = event.globalPosition().toPoint()
            self._grabbed_at = self._pressed_at - self.pos()

    def mouseMoveEvent(self, event) -> None:
        if self._grabbed_at is not None:
            at = event.globalPosition().toPoint()
            if (
                self._pressed_at
                and (at - self._pressed_at).manhattanLength() >= QApplication.startDragDistance()
            ):
                self._pressed_at = None
            self.move(at - self._grabbed_at)
            self.moved.emit()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self._pressed_at:
            self.clicked.emit()
        self._grabbed_at = self._pressed_at = None

    def contextMenuEvent(self, event) -> None:
        self.menu_wanted.emit(event.globalPos())

    def _tick(self) -> None:
        now = time.monotonic()
        if now > self._blink_at + 0.15:
            self._blink_at = now + random.uniform(2.5, 6)
        changing = self._motion.hopping(now) or now - self._mood_began < 1
        lively = changing or self._mood in LIVELY
        self._clock.setInterval(LIVELY_MS if lively and not wants_less_motion() else CALM_MS)
        self.update()

    def paintEvent(self, _event) -> None:
        now = time.monotonic()
        if wants_less_motion():
            now, pose = 0, still(self._mood)
        else:
            pose = self._motion.step(self._mood, now, self._mouth, 3.2 if self._mood in LIVELY else 1.6)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(95, 118)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(60, 40, 50, 40))
        painter.drawEllipse(QPointF(0, 62), 48 - pose.lift, 7 - pose.lift / 6)
        if self._mood == "dozing":
            self._paint_snore(painter, nod(now - self._mood_began) if now else 0)
        if self._watching:
            self._paint_screen_sign(painter, pose)
        painter.save()
        painter.translate(0, 62 - pose.lift)
        painter.rotate(pose.tilt)
        painter.scale(1 - pose.stretch * 0.7, 1 + pose.stretch)
        painter.translate(0, -62)
        self._paint_ears(painter, pose)
        self._paint_body(painter)
        self._paint_face(painter, pose, now)
        if self._translating:
            self._paint_headphones(painter)
        painter.restore()
        if self._recording:
            self._paint_notebook(painter)

    def _paint_notebook(self, painter: QPainter) -> None:
        """It lies in front of the pet and does not move, so it is easy to overlook but always there."""
        painter.save()
        painter.translate(66, 56)
        painter.rotate(8)
        for color, width in ((QColor("white"), 6), (INK, 2.4)):  # Readable on dark and light desktops.
            painter.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.setBrush(QColor("#ffe08a"))
            painter.drawRoundedRect(QRectF(-9, -11, 18, 22), 2.5, 2.5)
        painter.setPen(QPen(INK, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for line, end in ((-5, 5), (0, 5), (5, 1)):
            painter.drawLine(QPointF(-4.5, line), QPointF(end, line))
        painter.restore()

    def _paint_snore(self, painter: QPainter, nodded: float) -> None:
        for index in range(2):
            risen = (2 * nodded / NOD_SECONDS + index / 2) % 1  # It ends a nod where it began.
            size = 6 + 5 * risen
            left, top = 2 + 12 * risen, -66 - 26 * risen
            letter = QPolygonF(
                [
                    QPointF(left, top),
                    QPointF(left + size, top),
                    QPointF(left, top + size),
                    QPointF(left + size, top + size),
                ]
            )
            painter.setOpacity(min(1, 4 * (1 - risen)))
            for color, width in ((QColor("white"), 6), (INK, 2.4)):  # Readable on dark and light desktops.
                painter.setPen(
                    QPen(
                        color,
                        width,
                        Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin,
                    )
                )
                painter.drawPolyline(letter)
        painter.setOpacity(1)

    def _paint_screen_sign(self, painter: QPainter, pose: Pose) -> None:
        """A small monitor with an eye in it, between the ears."""
        painter.save()
        painter.translate(0, 62)
        painter.rotate(pose.tilt)
        painter.translate(0, -140)  # It does not hop along, because the bubble is right above.
        frame, foot = QRectF(-15, -10, 30, 18), (QPointF(-6, 11), QPointF(6, 11))
        for color, width in ((QColor("white"), 6), (INK, 2.4)):  # Readable on dark and light desktops.
            painter.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.setBrush(QColor("#cfe8ff"))
            painter.drawLine(*foot)
            painter.drawRoundedRect(frame, 3, 3)
        painter.setPen(QPen(INK, 1.6))
        painter.setBrush(QColor("white"))
        painter.drawEllipse(QPointF(0, -1), 9, 5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(INK)
        painter.drawEllipse(QPointF(pose.look_x, -1), 3.4, 3.4)
        painter.restore()

    def _paint_headphones(self, painter: QPainter) -> None:
        """They sit on the head, so they move along with it."""
        for color, width in ((QColor("white"), 11), (INK, 7), (QColor("#7fb8e6"), 3)):
            painter.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawArc(QRectF(-61, -49, 122, 116), 12 * 16, 156 * 16)
        for color, width in ((QColor("white"), 6), (INK, 2.6)):  # Readable on dark and light desktops.
            painter.setPen(QPen(color, width))
            painter.setBrush(QColor("#7fb8e6"))
            for side in (-1, 1):
                painter.drawRoundedRect(QRectF(side * 59 - 8, -14, 16, 32), 7, 7)

    def _paint_ears(self, painter: QPainter, pose: Pose) -> None:
        for side, angle in ((-1, pose.left_ear), (1, pose.right_ear)):
            painter.save()
            painter.translate(side * 36, -36)
            painter.rotate(side * angle)
            painter.setPen(QPen(INK, 2.6))
            painter.setBrush(FUR)
            painter.drawEllipse(QPointF(0, -17), 14, 25)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(EAR)
            painter.drawEllipse(QPointF(0, -17), 7, 16)
            painter.restore()

    def _paint_body(self, painter: QPainter) -> None:
        fluff = QPainterPath()
        tufts = 15
        points = []
        for index in range(tufts):
            angle = 2 * math.pi * index / tufts - math.pi / 2
            points.append(QPointF(math.cos(angle) * 60, math.sin(angle) * 53 + 8))
        fluff.moveTo(points[0])
        for index in range(tufts):
            after = points[(index + 1) % tufts]
            middle = (points[index] + after) / 2
            center = QPointF(0, 8)
            fluff.quadTo(center + (middle - center) * 1.24, after)
        light = QRadialGradient(QPointF(-14, -18), 92)
        light.setColorAt(0, QColor("#ffffff"))
        light.setColorAt(0.55, FUR)
        light.setColorAt(1, FUR_SHADE)
        painter.setPen(
            QPen(INK, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        )
        painter.setBrush(light)
        painter.drawPath(fluff)
        painter.setBrush(FUR)
        for side in (-1, 1):
            painter.drawEllipse(QPointF(side * 22, 60), 13, 7)

    def _paint_face(self, painter: QPainter, pose: Pose, now: float) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(BLUSH)
        for side in (-1, 1):
            painter.drawEllipse(QPointF(side * 37, 17), 9, 5.5)
        line = QPen(INK, 2.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        shut = pose.lids > 0.9 or now > self._blink_at
        look = QPointF(pose.look_x, pose.look_y)
        for side in (-1, 1):
            eye = QPointF(side * 22, 2)
            if shut:
                painter.setPen(line)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawArc(QRectF(eye.x() - 7, eye.y() - 5, 14, 10), 200 * 16, 140 * 16)
                continue
            tall = 10.5 if self._mood in ("listening", "looking", "searching") else 9
            painter.save()
            if pose.lids > 0.05:
                lid = eye.y() - tall + 2 * tall * pose.lids
                inner, outer = QPointF(eye.x() - side * 8, lid - 2.5), QPointF(eye.x() + side * 8, lid + 2.5)
                painter.setPen(line)
                painter.drawLine(inner, outer)
                below = QPointF(0, 3 * tall)
                uncovered = QPainterPath()
                uncovered.addPolygon(QPolygonF([inner, outer, outer + below, inner + below]))
                painter.setClipPath(uncovered, Qt.ClipOperation.IntersectClip)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(INK)
            painter.drawEllipse(eye + look, 7.5, tall)
            painter.setBrush(QColor("white"))
            painter.drawEllipse(eye + look + QPointF(-2.4, -3.4), 2.8, 3.2)
            painter.drawEllipse(eye + look + QPointF(2.4, 3.2), 1.4, 1.5)
            painter.restore()
        painter.setPen(line)
        if self._mood in ("talking", "translating") and self._mouth > 0.08:
            painter.setBrush(QColor("#e8757b"))
            painter.drawEllipse(QPointF(0, 21), 5 + self._mouth * 2, 2 + self._mouth * 7)
        elif self._mood in ("thinking", "searching"):
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawLine(QPointF(-3, 19), QPointF(4, 18))
        else:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawArc(QRectF(-9, 12, 9, 8), 190 * 16, 170 * 16)
            painter.drawArc(QRectF(0, 12, 9, 8), 180 * 16, 170 * 16)
        if self._mood == "searching":
            self._paint_glass(painter, 5.5 * pose.look_x)

    def _paint_glass(self, painter: QPainter, x: float) -> None:
        """A magnifying glass in front of the eyes."""
        rim, grip = QPointF(x + 12, 14), QPointF(x + 25, 29)
        for color, width in ((INK, 8), (QColor("#f2b04c"), 4.5)):
            painter.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(rim, grip)
        painter.setPen(QPen(INK, 3))
        painter.setBrush(QColor(207, 232, 255, 110))
        painter.drawEllipse(QPointF(x, 2), 17, 17)
        painter.setPen(QPen(QColor("white"), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(QRectF(x - 12, -10, 24, 24), 110 * 16, 50 * 16)


LIVELY = ("listening", "thinking", "looking", "searching", "talking", "translating")
MOOD_NAMES = {
    "sleeping": "준비 중",
    "resting": "듣지 않는 중",
    "dozing": "졸면서 부르기를 기다리는 중",
    "listening": "듣는 중",
    "thinking": "생각하는 중",
    "looking": "화면을 보고 생각하는 중",
    "searching": "웹에서 찾아보는 중",
    "talking": "말하는 중",
    "translating": "실시간으로 번역하는 중",
}


class Bubble(DesktopWindow):
    """Text above the pet. It stays on the screen: without room above it moves below or gets wider."""

    MARGIN = 18
    TAIL = 12
    BAR = 10
    BAR_SECONDS = 1.6  # From one end to the other while nobody knows how long it takes.

    def __init__(self, pet: PetWindow) -> None:
        super().__init__(ON_TOP | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._pet = pet
        self._text = self._words = ""
        self._done = None
        self._busy = False
        self._clock = QTimer(self, interval=LIVELY_MS)
        self._clock.timeout.connect(self.update)
        self._below = False
        scale = QApplication.font().pointSizeF() / 9  # 9 points is the usual size of Windows text.
        self._font = QFont()
        self._font.setPointSizeF(11 * scale)
        self._room = int(264 * scale)
        self._hide = QTimer(self, singleShot=True)
        self._hide.timeout.connect(self.hide)
        pet.moved.connect(self._place)

    @property
    def text(self) -> str:
        return self._text

    def say(
        self,
        text: str,
        seconds: float | None = None,
        aloud: bool = False,
        done: float | None = None,
        busy: bool = False,
    ) -> None:
        """Show text until the next one, or for some seconds. No text hides the bubble.

        `done` (0 to 1) adds a progress bar, and `busy` one that only tells that something goes on.
        `aloud` means a screen reader need not say it, for example because the pet does.
        """
        if not text:
            self.hide()
            return
        self._text = text
        self._words = breakable(text)
        # Each of these fonts lacks letters of the other language.
        fonts = ["Malgun Gothic", "Yu Gothic UI"]
        self._font.setFamilies(fonts[::-1] if is_japanese(text) else fonts)
        self._done, self._busy = done, busy
        self.setAccessibleName(text)
        self._hide.stop()
        if seconds is not None:
            self._hide.start(int(seconds * 1000))
        self._place()
        self.show()
        if busy:
            self._clock.start()
        else:
            self._clock.stop()
        self.update()
        if not aloud:
            announce(self, text)

    def showEvent(self, event) -> None:  # Also when it comes back after "Show desktop".
        super().showEvent(event)
        if self._busy:
            self._clock.start()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._clock.stop()

    def _bar_room(self) -> int:
        return self.BAR + 6 if self._busy or self._done is not None else 0

    def _place(self) -> None:
        self.setFont(self._font)
        pet = self._pet.geometry()
        area = (QGuiApplication.screenAt(pet.center()) or QGuiApplication.primaryScreen()).availableGeometry()
        for wider in (1, 1.5, 2, 3):
            room = min(int(self._room * wider), area.width() - 2 * self.MARGIN - 12)
            box = self.fontMetrics().boundingRect(0, 0, room, 2000, int(WRAPPED), self._words)
            width = max(90, box.width() + 2 * self.MARGIN + 4)
            height = box.height() + 2 * (self.MARGIN - 6) + self.TAIL + self._bar_room()
            above, below = pet.top() - height + 28, pet.bottom() + 2  # The room above the ears is for hops.
            if above >= area.top() or below + height <= area.bottom():
                break
        left = pet.center().x() - width // 2
        left = max(area.left() + 4, min(left, area.right() - width - 4))
        self._below = above < area.top()
        # Covering the pet is better than words outside the screen.
        top = max(area.top(), min(below, area.bottom() - height)) if self._below else above
        self.setGeometry(left, top, width, height)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        top = self.TAIL if self._below else 2
        body = QRectF(2, top, self.width() - 4, self.height() - self.TAIL - 2)
        shape = QPainterPath()
        shape.addRoundedRect(body, 16, 16)
        middle = max(26, min(self._pet.geometry().center().x() - self.x(), self.width() - 26))
        edge, tip = (body.top() + 1, 1) if self._below else (body.bottom() - 1, self.height() - 1)
        tail = QPainterPath(QPointF(middle - 9, edge))
        tail.lineTo(middle, tip)
        tail.lineTo(middle + 9, edge)
        tail.closeSubpath()
        painter.setPen(
            QPen(INK, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        )
        painter.setBrush(QColor("white"))
        painter.drawPath(shape.united(tail))
        painter.setFont(self._font)
        words = body.adjusted(self.MARGIN - 4, 2, 4 - self.MARGIN, -2 - self._bar_room())
        painter.drawText(words, int(WRAPPED), self._words)
        if self._bar_room():
            bar = QRectF(
                body.left() + self.MARGIN, words.bottom() - 4, body.width() - 2 * self.MARGIN, self.BAR
            )
            painter.setPen(QPen(INK, 1.5))
            painter.drawRoundedRect(bar, self.BAR / 2, self.BAR / 2)
            painter.setBrush(INK)
            start, end = self._busy_part() if self._busy else (0, self._done)
            full = bar.width()
            painter.setClipRect(QRectF(bar.left() + start * full, bar.top(), (end - start) * full, self.BAR))
            painter.drawRoundedRect(bar, self.BAR / 2, self.BAR / 2)

    def _busy_part(self) -> tuple[float, float]:
        """Where the filled part of the bar begins and ends. It runs through the bar again and again."""
        moved = 0.5 if wants_less_motion() else time.monotonic() / self.BAR_SECONDS % 1
        return 1.3 * moved - 0.3, 1.3 * moved


WRAPPED = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
