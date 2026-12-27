"""Watches what the user does on this PC, while the user lets it, and finds good moments to speak first."""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta

from PySide6.QtCore import QObject, QTimer, Signal

from my_pet_agent import activity, senses, settings

EVERY = timedelta(seconds=5)
SAVE_EVERY = timedelta(minutes=5)
AWAY = timedelta(minutes=5)  # Without a key or mouse movement for this long, nobody is there.
HANDS_OFF = timedelta(hours=3)  # Unless a program keeps the screen on, but not even then after this long.
BREAK = timedelta(minutes=10)  # After a pause this long, a game counts from the beginning again.
SETTLED = timedelta(minutes=1)  # Right after coming back, the user is still looking around.
WELCOME = timedelta(minutes=5)  # Later than this, the user has found something to do.
PER_DAY = 4
GAP = timedelta(hours=1)
NIGHT_BEGINS, NIGHT_ENDS = 23, 8  # Hours without suggestions.
FOR_CHOOSING = "아래 사용 시간 요약은 권할 것을 고를 때만 보고, 무엇을 얼마나 했는지는 말하지 마."
FREE = "free"  # The user came back and may not know yet what to do.


@dataclass(frozen=True)
class Moment:
    kind: str  # FREE, or what went on for too long: "game" or "youtube".
    facts: str  # What Claude is told. No window titles.


@dataclass
class Streak:
    """Time with games, or with YouTube, without a real break."""

    last: datetime
    seconds: float = 0
    told: bool = False


class Watcher(QObject):
    moment = Signal(Moment)  # Comes again every few seconds until the pet can `take` it, or it is over.
    failed = Signal(str)  # The records cannot be written.

    def __init__(self) -> None:
        super().__init__()
        self._clock = QTimer(self, interval=EVERY // timedelta(milliseconds=1))
        self._clock.timeout.connect(lambda: self.look(datetime.now()))
        self._cleaning = QTimer(self, interval=60 * 60 * 1000)
        self._cleaning.timeout.connect(self._forget_old)
        self._pending: Counter = Counter()
        self._streaks: dict[str, Streak] = {}
        self._back: datetime | None = None  # When the user came back, until a moment comes of it.
        self._facts: str | None = None  # What to tell Claude about that, once it is known.
        self._spoken: list[datetime] = []
        self._suggested = datetime.min
        self._told_problem = False

    def start(self, now: datetime | None = None) -> None:
        """Watch if the user turned it on. Call it again after a change of the settings."""
        self.stop()
        self._forget_old()  # Old records go even while nothing new is written.
        self._cleaning.start()
        if not settings.is_on("record"):
            return
        now = now or datetime.now()
        self._keeps_titles, self._speaks = settings.is_on("record_titles"), settings.is_on("speak_first")
        self._limits = {kind: settings.hours(kind) * 3600 for kind in settings.HOURS}
        if not self._spoken:  # The pet may have spoken before it was started again.
            try:
                self._spoken = activity.spoken(now.date())
            except OSError:  # Open in another program.
                pass
        self._looked = self._begun = self._here = now
        self._back = None
        self._told_problem = False
        self._clock.start()

    def stop(self) -> None:
        self.save()
        self._clock.stop()

    @property
    def recording(self) -> bool:
        return self._clock.isActive()

    def look(self, now: datetime) -> None:
        passed, self._looked = now - self._looked, now
        # The clock of the PC may also be set back.
        if not timedelta(0) <= now - self._begun < SAVE_EVERY or now.date() != self._begun.date():
            self.save()
        if not self._pending:
            self._begun = now
        seen, still = senses.in_front(), timedelta(seconds=senses.seconds_without_input())
        if seen is None:
            return
        if AWAY <= still < HANDS_OFF and senses.screen_kept_on():
            still = timedelta(0)
        if still >= AWAY:
            return
        # After sleep or a hanging PC, the time that passed was not spent with this program.
        used = min(max(passed, timedelta(0)), 2 * EVERY).total_seconds()
        self._pending[seen.app, seen.kind, seen.title if self._keeps_titles else ""] += used
        if now - still - self._here > BREAK:
            self._back, self._facts = now, None
        self._here = now - still
        if seen.kind in self._limits:
            self._back = None
            streak = self._streaks.setdefault(seen.kind, Streak(self._here))
            if self._here - streak.last > BREAK:
                streak = self._streaks[seen.kind] = Streak(self._here)
            streak.last = self._here
            streak.seconds += used
            if streak.seconds >= self._limits[seen.kind] and not streak.told and self._may_speak(now):
                time = activity.about(streak.seconds)
                name = f"{activity.KINDS[seen.kind]}({seen.app[: activity.APP_LETTERS]})"
                self.moment.emit(Moment(seen.kind, f"사용자가 {time} 동안 쉬지 않고 하는 중인 것: {name}"))
        elif self._back and now - self._back > WELCOME:
            self._back = None
        elif self._back and now - self._back >= SETTLED > still and self._may_suggest(now):
            if self._facts is None:  # Reading a month takes a moment, and the pet may be busy for minutes.
                self._facts = self._summary(now)
            if self._facts:
                self.moment.emit(Moment(FREE, self._facts))
            else:
                self._back = None

    def _summary(self, now: datetime) -> str:
        self.save()
        try:
            times = activity.for_claude(now.date())
        except OSError:  # Open in another program.
            return ""
        return times and f"사용자가 자리를 비웠다가 방금 돌아옴. {FOR_CHOOSING}\n{times}"

    def take(self, moment: Moment, now: datetime | None = None) -> None:
        """The pet has thought about this moment, so it does not come again."""
        if moment.kind == FREE:
            self._back = None
            self._suggested = now or datetime.now()
        elif moment.kind in self._streaks:
            self._streaks[moment.kind].told = True

    def spoke(self, moment: Moment, now: datetime | None = None) -> None:
        now = now or datetime.now()
        self._spoken.append(now)
        if self.recording:  # The user may have turned the records off in the meantime.
            self._write(now, [{"said": moment.kind}])

    def save(self) -> None:
        records = [
            {"app": app, "kind": kind, "title": title, "seconds": round(seconds)}
            for (app, kind, title), seconds in self._pending.items()
        ]
        if records and self._write(self._begun, records):
            self._pending.clear()

    def forget(self) -> None:
        """Delete everything that was recorded. Raises OSError when a file cannot be deleted."""
        self._pending.clear()
        self._back = self._facts = None  # The facts come from what is deleted now.
        activity.delete_all()

    def _write(self, begun: datetime, records: list[dict]) -> bool:
        try:
            activity.add(begun, records)
        except OSError as problem:
            if not self._told_problem:
                self._told_problem = True
                self.failed.emit(problem.strerror or str(problem))
            return False
        return True

    def _forget_old(self) -> None:
        try:
            activity.forget_old(datetime.now().date())
        except OSError:  # Open in another program. The next hour is soon enough.
            pass

    def _may_speak(self, now: datetime) -> bool:
        if not self._speaks or sum(at.date() == now.date() for at in self._spoken) >= PER_DAY:
            return False
        if self._spoken and now - self._spoken[-1] < GAP:
            return False
        return (
            senses.notification_state() not in (senses.NOBODY_THERE, senses.PRESENTING)
            and not senses.in_a_call()
        )

    def _may_suggest(self, now: datetime) -> bool:
        return (
            NIGHT_ENDS <= now.hour < NIGHT_BEGINS
            and now - self._suggested >= GAP
            and senses.notification_state() == senses.NOT_FULL_SCREEN
            and self._may_speak(now)
        )
