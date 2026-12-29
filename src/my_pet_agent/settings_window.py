"""Choose the language and the voice of the pet, or make a new voice from a description."""

import tempfile
from pathlib import Path

import sounddevice
import soundfile
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from my_pet_agent import activity, models, settings
from my_pet_agent.pet_window import announce, sure
from my_pet_agent.voice import design
from my_pet_agent.worker import Worker

ABOUT_MAKING = (
    "30초쯤 걸립니다. 처음에는 약 4.5GB 모델도 내려받습니다. 적은 설명은 Claude가 영어로 다듬습니다."
)
ABOUT_NAMES = (
    f"{', '.join(settings.NAME_RULES.values())}로 적습니다. "
    "창을 닫으면 바뀝니다. 흔한 낱말은 피하세요. 부르지 않았을 때 대답하거나, "
    "일본어에서는 한자로 받아 적혀 불러도 알아듣지 못할 수 있습니다."
)
ACCOUNT = "대답에 쓰는 계정"
ABOUT_ACCOUNT = (
    "API 키는 환경 변수 ANTHROPIC_API_KEY에서 읽고, 펫에는 저장하지 않습니다. "
    "넣는 방법은 README의 '내 API 키로 쓰기'에 있습니다. 창을 닫으면 바뀝니다."
)
MAY_BILL = "내 API 키로 대답하게 할까요?"
ABOUT_BILLING = (
    "구독과 따로, 쓴 만큼 API 요금이 청구됩니다. 화면을 보거나 조사하면 보통 대답보다 훨씬 많이 듭니다. "
    "쓴 금액은 Claude Console에서 볼 수 있고, 여기서 언제든 구독으로 되돌릴 수 있습니다."
)
ABOUT_RECORDS = "펫을 오른쪽 클릭해 '활동 기록'에서 켜고 끕니다. 창을 닫으면 바뀝니다."
ABOUT_TITLES = (
    "이 PC에만 저장합니다. 브라우저는 엣지의 제목만 저장합니다. "
    "크롬 같은 다른 브라우저는 시크릿 창인지 알 수 없어서 저장하지 않습니다."
)
ABOUT_FIRST_WORDS = "이때만 앱별 시간 요약을 Claude로 보냅니다. '듣기'가 꺼져 있으면 말을 걸지 않습니다."


class Hours(QSpinBox):
    """The wheel scrolls the window instead of changing a number nobody looked at."""

    def __init__(self) -> None:
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setRange(1, settings.MOST_HOURS)
        self.setSuffix("시간")
        self.setAccessibleDescription(ABOUT_RECORDS)

    def wheelEvent(self, event) -> None:
        event.ignore()


class SettingsWindow(QWidget):
    opened = Signal()
    closed = Signal(dict)  # With what is wrong with names that were not kept, for each language.
    graphics_needed = Signal()  # The pet's voice must stop first: two models may not fit in graphics memory.

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("펫 설정")
        self._draft = Path(tempfile.gettempdir()) / "my-pet-agent-draft.wav"
        self._described = ""
        self._designer = Worker()
        self._designer.event.connect(self._on_designed)

        self._language = QComboBox()
        for key, name in settings.LANGUAGES.items():
            self._language.addItem(name, key)
        talk = QGroupBox("대화 언어")
        form = QFormLayout(talk)
        form.addRow("듣고 말하는 언어", self._language)
        when = "창을 닫으면 바뀝니다."
        self._language.setAccessibleDescription(when)
        form.addRow(QLabel(when))

        self._names = {"ko": QLineEdit(), "ja": QLineEdit()}
        self._about_names = QLabel()
        self._about_names.setWordWrap(True)
        call = QGroupBox("부르는 이름")
        form = QFormLayout(call)
        form.addRow("한국어로 부를 때", self._names["ko"])
        form.addRow("일본어로 부를 때", self._names["ja"])
        form.addRow(self._about_names)
        self._show_names()

        self._accounts = {False: QRadioButton("Claude 구독"), True: QRadioButton("내 API 키 (요금 별도)")}
        self._about_account = _wrapped(ABOUT_ACCOUNT)
        account = QGroupBox(ACCOUNT)
        column = QVBoxLayout(account)
        for choice in self._accounts.values():
            choice.setAccessibleDescription(ABOUT_ACCOUNT)
            column.addWidget(choice)
        column.addWidget(self._about_account)

        self._switches = {
            "record_titles": QCheckBox("창 제목도 저장하기"),
            "speak_first": QCheckBox("펫이 먼저 말 걸기"),
        }
        self._hours = {"game": Hours(), "youtube": Hours()}
        records = QGroupBox("활동 기록")
        form = QFormLayout(records)
        for switch, about in zip(self._switches.values(), (ABOUT_TITLES, ABOUT_FIRST_WORDS), strict=True):
            switch.setAccessibleDescription(about)
            form.addRow(switch)
            form.addRow(_wrapped(about))
        for kind, field in self._hours.items():
            form.addRow(f"쉬지 않고 한 {activity.KINDS[kind]} 알리기", field)
        form.addRow(_wrapped(ABOUT_RECORDS))
        self._show_records()

        self._voices = QComboBox()
        self._listen = QPushButton("들어보기")
        self._apply = QPushButton("이 목소리로 바꾸기")
        choose = QGroupBox("목소리 고르기")
        row = QHBoxLayout(choose)
        row.addWidget(self._voices, 1)
        row.addWidget(self._listen)
        row.addWidget(self._apply)

        self._description = QPlainTextEdit()
        self._description.setPlaceholderText(
            "예: 작고 장난기 많은 요정. 높고 맑은 목소리로 빠르고 또박또박 말한다."
        )
        self._description.setTabChangesFocus(True)
        self._description.setFixedHeight(84)
        self._make = QPushButton("만들기")
        self._listen_draft = QPushButton("다시 듣기")
        self._name = QLineEdit()
        self._save = QPushButton("저장하고 적용")
        self._status = QLabel(ABOUT_MAKING)
        self._status.setWordWrap(True)
        self._loading = QProgressBar()
        self._loading.setAccessibleName("모델 내려받기")
        create = QGroupBox("새 목소리 만들기")
        form = QFormLayout(create)
        form.addRow("어떤 목소리인가요?", self._description)
        making = QHBoxLayout()
        making.addWidget(self._make)
        making.addWidget(self._listen_draft)
        making.addStretch()
        form.addRow(making)
        form.addRow("목소리 이름", self._name)
        form.addRow(self._save)
        form.addRow(self._status)
        form.addRow(self._loading)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.addWidget(QLabel("이 창이 열려 있는 동안 펫은 듣지 않습니다."))
        layout.addWidget(talk)
        layout.addWidget(call)
        layout.addWidget(account)
        layout.addWidget(records)
        layout.addWidget(choose)
        layout.addWidget(create)
        # With large text the window can be taller than the screen.
        self._scroll = QScrollArea()
        self._scroll.setWidget(content)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self._scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        whole = QVBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.addWidget(self._scroll)
        bar = self._scroll.verticalScrollBar().sizeHint().width()
        self.setMinimumWidth(max(460, content.minimumSizeHint().width() + bar))
        # The download bar is not hidden yet, so there will be room for it.
        room = self.screen().availableGeometry().height() - 60  # The title bar needs some, too.
        self.resize(self.minimumWidth(), min(room, layout.totalHeightForWidth(self.minimumWidth())))

        self._language.activated.connect(lambda: settings.choose_language(self._language.currentData()))
        for field in self._names.values():
            # The letter in the making is not in the text yet, so a name is judged only when it is entered.
            field.textEdited.connect(lambda: self._explain_names({}))
            field.editingFinished.connect(self._on_name_entered)
        for own_key, choice in self._accounts.items():
            choice.clicked.connect(lambda _, own_key=own_key: self._choose_account(own_key))
        self._listen.clicked.connect(lambda: self._play(settings.voices()[self._voices.currentText()].wav))
        self._apply.clicked.connect(self._apply_choice)
        self._make.clicked.connect(self._start_making)
        self._listen_draft.clicked.connect(lambda: self._play(self._draft))
        self._save.clicked.connect(self._save_draft)
        self._description.textChanged.connect(self._refresh)
        self._name.textChanged.connect(self._refresh)
        self._refresh()

    def showEvent(self, event) -> None:
        self._language.setCurrentIndex(self._language.findData(settings.language()))
        self._show_names()
        self._accounts[settings.is_on("api_key")].setChecked(True)
        self._about_account.setText(ABOUT_ACCOUNT)
        self._show_records()
        self._voices.clear()
        self._voices.addItems(list(settings.voices()))
        self._voices.setCurrentText(settings.chosen_voice().name)
        self.opened.emit()
        super().showEvent(event)

    def closeEvent(self, event) -> None:
        QGuiApplication.inputMethod().commit()  # The last letter may still be in the making.
        problems = self._save_names()
        self._save_records()
        sounddevice.stop()
        if self._designer.running:
            self._designer.stop()
            self._tell("만들기를 그만두었습니다.")
        self._refresh()
        self.closed.emit(problems)
        super().closeEvent(event)

    def _refresh(self) -> None:
        busy = self._designer.running
        if not busy:
            self._loading.hide()
        drafted = bool(self._described) and not busy
        self._make.setEnabled(not busy and bool(self._description.toPlainText().strip()))
        self._listen_draft.setEnabled(drafted)
        self._save.setEnabled(drafted and bool(self._name.text().strip()))

    def _show_records(self) -> None:
        for name, switch in self._switches.items():
            switch.setChecked(settings.is_on(name))
        for kind, field in self._hours.items():
            field.setValue(settings.hours(kind))

    def _save_records(self) -> None:
        for name, switch in self._switches.items():
            if switch.isChecked() != settings.is_on(name):
                settings.turn(name, switch.isChecked())
        for kind, field in self._hours.items():
            field.interpretText()  # A number may be typed but not entered yet.
            if field.value() != settings.hours(kind):
                settings.choose_hours(kind, field.value())

    def _show_names(self) -> None:
        for key, name in settings.names().items():
            self._names[key].setText(name)
        self._explain_names({})

    def _save_names(self) -> dict[str, str]:
        """Keep the names that can be used, and say for each language what is wrong with the others."""
        problems = {}
        for key, field in self._names.items():
            name = field.text().strip()
            try:
                if name != settings.names()[key]:
                    settings.choose_name(key, name)
            except ValueError as problem:
                problems[key] = str(problem)
        return problems

    def _explain_names(self, problems: dict[str, str]) -> None:
        for key, field in self._names.items():
            field.setAccessibleDescription(problems.get(key, ABOUT_NAMES))
        text = " ".join(["이름을 바꾸지 못했습니다.", *problems.values()]) if problems else ABOUT_NAMES
        self._about_names.setText(text)

    def _on_name_entered(self) -> None:
        problems = self._save_names()
        self._explain_names(problems)
        if problems:
            self._scroll.ensureWidgetVisible(self._about_names)
            announce(self, self._about_names.text())

    def _choose_account(self, own_key: bool) -> None:
        about = ABOUT_ACCOUNT
        if own_key != settings.is_on("api_key") and (
            not own_key or sure(ACCOUNT, MAY_BILL, ABOUT_BILLING, "API 키 쓰기")
        ):
            try:
                settings.turn("api_key", own_key)
            except OSError as problem:
                about = f"계정을 바꾸지 못했습니다. {problem.strerror or problem}"
                announce(self, about)
        self._about_account.setText(about)
        self._accounts[settings.is_on("api_key")].setChecked(True)

    def _tell(self, text: str) -> None:
        self._status.setText(text)
        self._scroll.ensureWidgetVisible(self._status)
        announce(self, text)

    def _play(self, wav: Path) -> None:
        try:
            sounddevice.play(*soundfile.read(wav, dtype="float32"))
        except Exception as error:
            self._tell(f"소리를 낼 수 없습니다. {error}")

    def _apply_choice(self) -> None:
        settings.choose_voice(self._voices.currentText())
        self._tell(f"'{self._voices.currentText()}' 목소리로 바꿨습니다. 창을 닫으면 새 목소리로 말합니다.")

    def _start_making(self) -> None:
        self._described = ""
        self._making = self._description.toPlainText().strip()
        self.graphics_needed.emit()
        self._designer.start(design, self._making, settings.SAMPLE_LINE, str(self._draft))
        self._refresh()
        self._tell(f"목소리를 만드는 중입니다. {ABOUT_MAKING}")

    def _on_loading(self, done: float, total: float) -> None:
        if done >= total:
            self._loading.hide()
            self._tell("모델을 다 받았습니다. 목소리를 만드는 중입니다.")
            return
        text = f"모델을 내려받는 중입니다. {models.amount(done, total)}"
        if self._loading.isHidden():
            self._loading.show()
            self._tell(text)
        self._status.setText(text)
        self._loading.setValue(int(100 * done / total))

    def _on_designed(self, name: str, value: object) -> None:
        if name == "loading":
            self._on_loading(*value)
            return
        if name == "done":
            self._described = self._making
            self._tell(
                "다 만들었습니다. 마음에 들면 이름을 적고 저장하세요. 다시 만들면 매번 조금씩 달라집니다."
            )
            self._play(self._draft)
        else:
            self._tell(f"목소리를 만들지 못했습니다. {value}")
        self._refresh()

    def _save_draft(self) -> None:
        name = self._name.text().strip()
        try:
            settings.save_voice(name, self._draft, self._described)
        except (ValueError, OSError) as error:
            self._tell(str(error))
            return
        self._voices.addItem(name)
        self._voices.setCurrentText(name)
        self._name.clear()
        self._described = ""
        self._refresh()
        self._apply_choice()


def _wrapped(text: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    return label
