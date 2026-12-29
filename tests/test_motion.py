"""The poses, and the pet drawn in them."""

import itertools
import math

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QFont, QGuiApplication, QImage
from PySide6.QtWidgets import QApplication

from my_pet_agent import pet_window
from my_pet_agent.motion import Motion, goal, still
from my_pet_agent.pet_window import MOOD_NAMES, Bubble, PetWindow

FRAME = 0.033


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(pet_window.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(pet_window, "wants_less_motion", lambda: False)
    return now


@pytest.fixture
def pet(clock):
    QApplication.instance() or QApplication([])
    pet = PetWindow("모모")
    pet._clock.stop()
    pet._blink_at = math.inf
    return pet


def draw(pet):
    image = QImage(pet.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    pet.render(image, QPoint())
    return image


def poses(motion, mood, start, seconds, level=0.0):
    return [motion.step(mood, start + frame * FRAME, level, 2) for frame in range(round(seconds / FRAME))]


def test_a_hop_goes_up_and_comes_down_again():
    motion = Motion()
    poses(motion, "resting", 0, 1)
    motion.hop(1)
    heights = [pose.lift for pose in poses(motion, "resting", 1, 1)]
    assert max(heights) > 12
    assert heights[0] == pytest.approx(0, abs=0.01) and heights[-1] == pytest.approx(0, abs=0.01)


@pytest.mark.parametrize(("before", "after"), list(itertools.permutations(MOOD_NAMES, 2)))
def test_one_pose_flows_into_the_next(before, after):
    motion = Motion()
    # A calm pet is drawn only every 0.1 seconds until its mood changes.
    path = [motion.step(before, step / 10, 0, 2) for step in range(31)] + poses(motion, after, 3.1, 3)
    for one, other in itertools.pairwise(path[30:]):
        assert abs(one.tilt - other.tilt) < 5
        assert abs(one.left_ear - other.left_ear) < 14
        assert abs(one.stretch - other.stretch) < 0.02


def test_the_first_picture_already_shows_the_mood():
    assert Motion().step("sleeping", 1000, 0, 2).lids == 1  # The tray icon is made from it.


def test_letters_over_the_head_tell_that_the_pet_only_dozes(pet):
    def ink_over_the_head(mood):
        pet.set_mood(mood)
        image = draw(pet)
        return sum(image.pixelColor(x, y).alpha() > 200 for x in range(97, 118) for y in range(24, 50))

    assert ink_over_the_head("resting") == 0
    assert ink_over_the_head("dozing") > 20


def test_a_small_monitor_over_the_head_tells_that_the_pet_looks_at_the_screen(pet):
    def screen_blue():
        image = draw(pet)
        return sum(image.pixelColor(x, y).name() == "#cfe8ff" for x in range(80, 111) for y in range(28, 52))

    pet.set_mood("listening")
    assert screen_blue() == 0
    pet.set_watching(True)
    assert screen_blue() > 50
    pet.set_watching(False)
    assert screen_blue() == 0


def test_a_notebook_beside_the_pet_tells_that_it_records(pet):
    def yellow():
        image = draw(pet)
        colors = [image.pixelColor(x, y).name() for x in range(150, 175) for y in range(160, 190)]
        return colors.count("#ffe08a")

    assert yellow() == 0
    pet.set_recording(True)
    assert yellow() > 50
    pet.set_recording(False)
    assert yellow() == 0


def test_a_magnifying_glass_tells_that_the_pet_searches_the_web(pet, clock):
    def handle():
        image = draw(pet)
        found = [
            x
            for x in range(pet.width())
            for y in range(pet.height())
            if image.pixelColor(x, y).name() == "#f2b04c"
        ]
        return sum(found) / len(found) if found else 0

    pet.set_mood("thinking")
    assert handle() == 0
    pet.set_mood("searching")
    places = []
    for _ in range(60):
        clock[0] += FRAME
        places.append(handle())
    assert max(places) - min(places) > 25  # It goes from one eye to the other.


def test_the_bubble_stays_clear_of_the_pet(pet):
    image = draw(pet)
    top = next(
        y for y in range(pet.height()) if any(image.pixelColor(x, y).alpha() for x in range(pet.width()))
    )
    pet.move(300, 400)
    bubble = Bubble(pet)
    bubble.say("안녕")
    assert bubble.geometry().bottom() <= pet.geometry().top() + top


@pytest.mark.parametrize("scale", [1, 1.5, 2.25])
@pytest.mark.parametrize("place", ["corner", "middle", "top"])
def test_a_long_bubble_stays_on_the_screen(pet, monkeypatch, scale, place):
    area = QGuiApplication.primaryScreen().availableGeometry()
    pet.move_to_corner()
    if place != "corner":
        pet.move(area.center() if place == "middle" else area.topLeft())
    monkeypatch.setattr(QApplication, "font", lambda: QFont("Malgun Gothic", round(9 * scale)))
    bubble = Bubble(pet)
    bubble.say("응!\n\n메모: " + "\n".join(["가나다라 마바사 아자차카 타파하 가나다라"] * 8))
    assert area.contains(bubble.geometry())
    if place == "corner":  # There it has room to get wider instead of covering the pet.
        assert bubble.geometry().bottom() <= pet.geometry().top() + 28


@pytest.mark.parametrize("word", ["https://example.com/" + "Wide" * 50, "가나다라" * 40])
def test_a_long_word_stays_on_the_screen(pet, word):
    pet.move_to_corner()
    bubble = Bubble(pet)
    bubble.say(f"메모: {word}")
    assert QGuiApplication.primaryScreen().availableGeometry().contains(bubble.geometry())
    assert bubble.text == bubble.accessibleName() == f"메모: {word}"


def test_the_pet_bounces_to_its_voice():
    motion = Motion()
    assert max(pose.lift for pose in poses(motion, "talking", 0, 1, level=0)) == 0
    assert max(pose.lift for pose in poses(motion, "talking", 1, 1, level=1)) > 6
    poses(motion, "translating", 2, 1, level=0)
    assert max(abs(pose.tilt) for pose in poses(motion, "translating", 3, 2, level=0)) < 0.1
    assert max(abs(pose.tilt) for pose in poses(motion, "translating", 5, 2, level=0.5)) > 1


def test_less_motion_keeps_the_body_still(pet, clock, monkeypatch):
    assert all((still(mood).tilt, still(mood).lift, still(mood).stretch) == (0, 0, 0) for mood in MOOD_NAMES)
    monkeypatch.setattr(pet_window, "wants_less_motion", lambda: True)
    pet.hop()
    seen = []
    for mood in ("dozing", "resting", "listening", "thinking", "looking", "searching"):
        pet.set_mood(mood)
        first = draw(pet)
        clock[0] += 0.7
        assert draw(pet) == first
        assert first not in seen
        seen.append(first)


def test_the_pet_stays_inside_its_window(pet, clock):
    right, bottom = pet.width() - 1, pet.height() - 1
    pet.set_watching(True)
    pet.set_recording(True)
    for mood in MOOD_NAMES:
        pet.set_mood(mood)
        pet.hop()
        for _ in range(12):
            pet.set_mouth(1)
            clock[0] += 0.12
            image = draw(pet)
            edge = [(x, y) for x in range(right + 1) for y in (0, bottom)]
            edge += [(x, y) for y in range(bottom + 1) for x in (0, right)]
            assert not any(image.pixelColor(x, y).alpha() for x, y in edge), mood


def test_the_eyes_are_open_only_while_the_pet_is_awake():
    asleep = {"sleeping", "resting", "dozing"}
    for mood in MOOD_NAMES:
        lids = {goal(mood, tenth / 10, 0.5).lids for tenth in range(400)}
        assert lids == {1 if mood in asleep else 0}, mood


def test_the_pet_is_redrawn_often_only_while_it_moves(pet, clock):
    pet.set_mood("resting")
    pet._tick()
    assert pet._clock.interval() == pet_window.LIVELY_MS
    clock[0] += 1.1
    pet._tick()
    assert pet._clock.interval() == pet_window.CALM_MS
    pet.hop()
    pet._tick()
    assert pet._clock.interval() == pet_window.LIVELY_MS


def test_a_dozing_pet_soon_nods_only_now_and_then():
    motion = Motion()
    tilts = [pose.tilt for pose in poses(motion, "dozing", 0, 90)]
    second = round(1 / FRAME)
    assert max(tilts[: 15 * second]) > 7
    assert max(tilts[17 * second : 29 * second]) < 1
    assert max(tilts[30 * second : 35 * second]) > 7
    assert max(tilts[37 * second : 59 * second]) < 1
