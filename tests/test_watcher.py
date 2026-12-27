"""What the watcher makes of a day at the PC. Windows is replaced, and time passes without waiting."""

from collections import Counter
from datetime import datetime, timedelta

import pytest

from my_pet_agent import activity, senses, settings, watcher
from my_pet_agent.senses import Seen
from my_pet_agent.watcher import EVERY, FREE, Moment, Watcher

GAME = Seen("Game", "Level 1", "game")
VIDEO = Seen("chrome", "고양이 - YouTube - Chrome", "youtube")
WORK = Seen("Code", "보고서", "other")
NOON = datetime(2030, 5, 20, 12, 0)


class Day:
    """The user's side: `do` something for some time, or be away with `do(None, ...)`."""

    def __init__(self, monkeypatch):
        self.now, self.still, self.screen_on, self.call = NOON, 0.0, False, False
        self.state = senses.NOT_FULL_SCREEN
        self.front = WORK
        monkeypatch.setattr(senses, "in_front", lambda: self.front)
        monkeypatch.setattr(senses, "seconds_without_input", lambda: self.still)
        monkeypatch.setattr(senses, "screen_kept_on", lambda: self.screen_on)
        monkeypatch.setattr(senses, "notification_state", lambda: self.state)
        monkeypatch.setattr(senses, "in_a_call", lambda: self.call)
        self.moments = []
        self.takes = True

    def begin(self, now=NOON):
        self.now = now
        self.watcher = Watcher()
        self.watcher.moment.connect(self._on_moment)
        self.watcher.start(now)

    def _on_moment(self, moment):
        self.moments.append(moment)
        if self.takes:
            self.watcher.take(moment, self.now)
            self.watcher.spoke(moment, self.now)

    def do(self, what, hands=True, **time):
        """Without `hands`, there is no key or mouse movement."""
        end = self.now + timedelta(**time)
        self.front = what or self.front
        while self.now < end:
            self.now += EVERY
            self.still = 0.0 if hands and what else self.still + EVERY.total_seconds()
            self.watcher.look(self.now)

    @property
    def kinds(self):
        return [moment.kind for moment in self.moments]


@pytest.fixture
def day(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "HOME", tmp_path)
    settings.turn("record", True)
    day = Day(monkeypatch)
    day.begin()
    yield day
    day.watcher.stop()


def recorded(day):
    """Seconds for each program and title, today."""
    day.watcher.save()
    seconds = Counter()
    for record in activity._uses(day.now.date()):
        seconds[record["app"], record["title"]] += record["seconds"]
    return seconds


def test_nothing_is_watched_until_the_user_turns_it_on(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "HOME", tmp_path)
    monkeypatch.setattr(senses, "in_front", lambda: pytest.fail("It looked."))
    quiet = Watcher()
    quiet.start(NOON)
    assert not quiet._clock.isActive()
    quiet.stop()
    assert list(tmp_path.iterdir()) == []


def test_time_is_written_down_for_each_window(day):
    day.do(WORK, minutes=10)
    day.do(VIDEO, minutes=3)
    assert recorded(day) == {("Code", "보고서"): 600, ("chrome", VIDEO.title): 180}


def test_titles_can_be_left_out(day):
    settings.turn("record_titles", False)
    day.watcher.start(day.now)
    day.do(WORK, minutes=10)
    assert recorded(day) == {("Code", ""): 600}


def test_time_away_does_not_count(day):
    day.do(WORK, minutes=10)
    day.do(None, hours=2)
    assert 895 <= recorded(day)["Code", "보고서"] <= 900  # Five minutes later nobody is there.


def test_a_video_needs_no_hands(day):
    day.screen_on = True
    day.do(VIDEO, hands=False, minutes=90)
    day.do(WORK, hands=False, minutes=60)  # Any player, or a talk to listen to.
    day.do(WORK, minutes=10)
    assert recorded(day) == {("chrome", VIDEO.title): 5400, ("Code", "보고서"): 4200}
    assert day.moments == []  # The user was there all the time.
    day.do(VIDEO, hands=False, hours=5)  # Fell asleep.
    assert recorded(day)["chrome", VIDEO.title] in range(5400 + 3 * 3600 - 10, 5400 + 3 * 3600 + 1)


def test_sleep_of_the_pc_does_not_count(day):
    day.do(WORK, minutes=1)
    day.now += timedelta(hours=3)
    day.do(WORK, minutes=1)
    assert recorded(day)["Code", "보고서"] <= 130


def test_midnight_begins_a_new_day(day):
    day.watcher.stop()
    day.begin(datetime(2030, 5, 20, 23, 58))
    day.do(WORK, minutes=4)
    day.watcher.save()
    before, after = (activity._times([datetime(2030, 5, date).date()]).total() for date in (20, 21))
    assert (before, after) == (115, 125)


def test_a_game_that_goes_on_too_long(day):
    day.do(GAME, hours=2, minutes=59)
    assert day.moments == []
    day.do(GAME, hours=4)
    (moment,) = day.moments  # Once, not every few seconds.
    assert moment == Moment("game", "사용자가 3시간 동안 쉬지 않고 하는 중인 것: 게임(Game)")


def test_a_short_pause_does_not_make_a_game_shorter(day):
    day.do(GAME, hours=2)
    day.do(WORK, minutes=9)
    day.do(GAME, minutes=59)
    assert day.moments == []
    day.do(GAME, minutes=2)
    assert day.kinds == ["game"]


@pytest.mark.parametrize("pause", [WORK, None])
def test_after_a_break_a_game_counts_from_the_beginning(day, pause):
    day.do(GAME, hours=2, minutes=50)
    day.do(pause, minutes=11)
    day.do(GAME, hours=2, minutes=50)
    assert day.moments == []
    day.do(GAME, minutes=11)
    assert day.kinds == ["game"]


def test_a_video_has_its_own_limit(day):
    settings.choose_hours("youtube", 1)
    day.watcher.start(day.now)
    day.do(GAME, minutes=50)
    day.do(VIDEO, minutes=59)
    assert day.moments == []
    day.do(VIDEO, minutes=2)
    assert day.kinds == ["youtube"]


def test_new_settings_do_not_make_a_game_shorter(day):
    day.do(GAME, hours=2)
    day.watcher.start(day.now)
    day.do(GAME, hours=1, minutes=1)
    assert day.kinds == ["game"]


@pytest.mark.parametrize("change", [{"call": True}, {"state": senses.PRESENTING}])
def test_the_pet_waits_for_the_end_of_a_call_or_talk(day, change):
    vars(day).update(change)
    day.do(GAME, hours=4)
    assert day.moments == []
    day.call, day.state = False, 3  # The game fills the screen.
    day.do(GAME, minutes=1)
    assert day.kinds == ["game"]


def test_a_moment_the_pet_cannot_use_comes_again(day):
    day.takes = False
    day.do(GAME, hours=3, minutes=1)
    assert len(day.moments) > 5
    day.takes = True
    count = len(day.moments)
    day.do(GAME, minutes=1)
    assert len(day.moments) == count + 1


def come_back(day, **away):
    day.do(None, **(away or {"minutes": 40}))
    day.do(WORK, minutes=7)


def test_coming_back_is_a_moment_for_a_suggestion(day):
    day.do(WORK, hours=1, minutes=30)
    come_back(day, minutes=9)
    assert day.moments == []
    come_back(day)
    (moment,) = day.moments
    assert moment.kind == FREE
    assert "오늘: Code 1시간" in moment.facts
    assert WORK.title not in moment.facts


def test_the_month_is_read_once_for_each_return(day, monkeypatch):
    read, summary = [], activity.for_claude
    monkeypatch.setattr(activity, "for_claude", lambda today: read.append(today) or summary(today))
    day.takes = False
    day.do(WORK, hours=2)
    come_back(day)
    assert len(day.moments) > 5
    assert len(read) == 1
    come_back(day)
    assert len(read) == 2


def test_records_that_cannot_be_read_do_not_stop_the_pet(day, monkeypatch):
    def fail(*_):
        raise PermissionError(13, "열려 있음")

    day.do(WORK, hours=2)
    monkeypatch.setattr(activity, "_read", fail)
    day.watcher.start(day.now)
    come_back(day)
    assert day.watcher.recording
    assert day.moments == []


def test_records_are_written_even_when_the_clock_is_set_back(day):
    day.do(WORK, minutes=2)
    day.now -= timedelta(hours=1)
    day.do(WORK, minutes=1)
    assert activity._times([NOON.date()]).total() >= 120


def test_nothing_is_suggested_without_records(day):
    day.do(WORK, minutes=10)
    come_back(day)
    assert day.moments == []


@pytest.mark.parametrize("change", [{"call": True}, {"state": 2}, {"state": 3}])
def test_nothing_is_suggested_at_a_bad_time(day, change):
    day.do(WORK, hours=2)
    vars(day).update(change)
    come_back(day)
    assert day.moments == []
    day.call, day.state = False, senses.NOT_FULL_SCREEN
    day.do(WORK, minutes=5)  # By now the user has found something to do.
    assert day.moments == []


def test_nothing_is_suggested_once_a_game_has_begun(day):
    day.do(WORK, hours=2)
    day.do(None, minutes=40)
    day.do(GAME, minutes=2)
    day.do(WORK, minutes=7)
    assert day.moments == []


def test_at_night_only_long_games_are_told(day):
    day.watcher.stop()
    day.begin(datetime(2030, 5, 20, 20, 0))
    day.do(WORK, hours=3)
    come_back(day)
    assert day.moments == []
    day.do(GAME, hours=3, minutes=1)
    assert day.kinds == ["game"]


def test_the_pet_speaks_first_at_most_once_an_hour_and_four_times_a_day(day):
    settings.choose_hours("game", 1)
    day.watcher.stop()
    day.begin(datetime(2030, 5, 20, 8, 0))
    day.do(WORK, hours=1)
    come_back(day)
    assert day.kinds == [FREE]
    come_back(day, minutes=20)
    assert day.kinds == [FREE]  # Not even an hour later.
    for _ in range(5):
        day.do(GAME, hours=1, minutes=1)
        day.do(WORK, minutes=30)
    assert day.kinds == [FREE, "game", "game", "game"]
    day.watcher.stop()
    day.begin(day.now)  # Starting the pet again does not start the count again.
    day.do(GAME, hours=2)
    assert len(day.moments) == 4


def test_new_settings_do_not_count_the_same_words_twice(day):
    day.do(WORK, hours=1)
    come_back(day)
    day.watcher.start(day.now)
    assert len(day.watcher._spoken) == 1


def test_a_silent_thought_is_not_repeated_within_the_hour(day, monkeypatch):
    monkeypatch.setattr(day.watcher, "spoke", lambda *_: None)  # Claude had nothing to say.
    day.do(WORK, hours=1)
    come_back(day)
    come_back(day, minutes=20)
    assert day.kinds == [FREE]
    come_back(day, minutes=60)
    assert day.kinds == [FREE, FREE]


def test_the_pet_can_be_told_not_to_speak_first(day):
    settings.turn("speak_first", False)
    day.watcher.start(day.now)
    day.do(GAME, hours=5)
    come_back(day)
    assert day.moments == []
    assert recorded(day)["Game", "Level 1"] >= 5 * 3600


def test_deleting_also_drops_what_is_not_written_yet(day, tmp_path):
    day.do(WORK, minutes=7)
    day.watcher.forget()
    day.watcher.stop()
    assert list((tmp_path / "activity").iterdir()) == []


def test_nothing_is_suggested_from_deleted_records(day):
    day.takes = False
    day.do(WORK, hours=2)
    day.do(None, minutes=40)
    day.do(WORK, minutes=2)
    assert day.kinds[-1] == FREE
    count = len(day.moments)
    day.watcher.forget()
    day.do(WORK, minutes=3)
    assert len(day.moments) == count


def test_turning_it_off_keeps_what_was_seen_and_ends_it(day):
    day.do(WORK, minutes=2)
    settings.turn("record", False)
    day.watcher.start(day.now)
    assert not day.watcher._clock.isActive()
    assert recorded(day) == {("Code", "보고서"): 120}
    day.watcher.spoke(Moment("game", ""), day.now)  # Claude's answer was still on its way.
    assert activity.spoken(day.now.date()) == []


def test_old_records_go_even_when_nothing_is_recorded(day, monkeypatch):
    forgotten = []
    monkeypatch.setattr(activity, "forget_old", forgotten.append)
    settings.turn("record", False)
    day.watcher.start(day.now)
    assert len(forgotten) == 1
    assert day.watcher._cleaning.isActive()
    day.watcher._cleaning.timeout.emit()
    assert len(forgotten) == 2


def test_records_that_cannot_be_written_are_told_once_and_kept(day, monkeypatch):
    problems = []
    day.watcher.failed.connect(problems.append)
    write = activity.add

    def fail(*_):
        raise PermissionError(13, "열 수 없음")

    monkeypatch.setattr(watcher.activity, "add", fail)
    day.do(WORK, minutes=20)
    assert problems == ["열 수 없음"]
    monkeypatch.setattr(watcher.activity, "add", write)
    assert recorded(day) == {("Code", "보고서"): 1200}
