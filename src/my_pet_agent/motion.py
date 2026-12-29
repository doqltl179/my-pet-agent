"""How the pet holds itself in every mood, and how it gets from one pose to the next."""

import math
from dataclasses import dataclass, fields, replace

HOP_SECONDS = 0.3
HOPS = 2
LANDING_SECONDS = 0.16
NOD_SECONDS = 5
FIRST_NODS = 3
NOD_EVERY = 30  # Seconds. The pet may doze for hours, so it must not keep drawing the eye.
SETTLE_SECONDS = 0.1  # Two thirds of the way to a new pose take this long.
FIRST_STEP_SECONDS = 1 / 30  # A calm pet is drawn rarely, and a new pose must not begin with a jump.


@dataclass(frozen=True)
class Pose:
    lift: float = 0  # Pixels above the ground.
    tilt: float = 0  # Degrees, to the right.
    stretch: float = 0  # Taller and thinner above 0, flatter and wider below.
    left_ear: float = 30  # Degrees each ear hangs to its side.
    right_ear: float = 30
    lids: float = 0  # 0: open eyes, 1: shut.
    look_x: float = 0
    look_y: float = 0


def nod(seconds: float) -> float:
    """How far a dozing pet is into a nod, in seconds, or 0 between two nods."""
    nodding = seconds < FIRST_NODS * NOD_SECONDS or seconds % NOD_EVERY < NOD_SECONDS
    return seconds % NOD_SECONDS if nodding else 0


def goal(mood: str, seconds: float, level: float) -> Pose:
    """The pose to take `seconds` after the mood began. `level` (0 to 1) is how loud the pet speaks."""
    if mood in ("sleeping", "resting"):
        return Pose(left_ear=48, right_ear=48, lids=1)
    if mood == "dozing":  # The head sinks slowly and comes up with a start, but the eyes stay shut.
        part = nod(seconds) / 4.4
        sunk = math.sin(part * math.pi / 2) ** 2 if part < 1 else 0
        return Pose(tilt=9 * sunk, stretch=-0.03 * sunk, left_ear=40, right_ear=40, lids=1)
    if mood == "listening":  # It leans over and turns one ear to the voice.
        twitch = 2 * math.sin(9 * seconds)
        return Pose(tilt=7 + math.sin(1.5 * seconds), left_ear=16 + twitch, right_ear=4 - twitch)
    if mood == "thinking":  # The head goes from side to side, and the eyes follow.
        side = math.cos(2 * seconds)
        return Pose(
            tilt=8 * side, left_ear=26 - 9 * side, right_ear=26 + 9 * side, look_x=2.5 * side, look_y=-4
        )
    if mood == "looking":  # It stretches to see better, and the eyes go over the screen.
        return Pose(
            tilt=2 * math.sin(1.2 * seconds),
            stretch=0.03,
            left_ear=14,
            right_ear=14,
            look_x=5 * math.sin(2.4 * seconds),
            look_y=-2,
        )
    if mood == "searching":  # It moves a magnifying glass from one eye to the other.
        side = math.cos(1.8 * seconds)
        return Pose(tilt=5 * side, left_ear=22, right_ear=22, look_x=4 * side, look_y=1)
    # It is talking, or translating. That can take hours, so it only moves along with its voice.
    sway = 2.5 * math.sin(3 * seconds) if mood == "talking" or level else 0
    ears = 16 + 12 * level
    return Pose(lift=9 * level, tilt=sway, stretch=0.05 * level, left_ear=ears, right_ear=ears)


def still(mood: str) -> Pose:
    """The pose for people who want less motion: ears and eyes tell the mood, the body stays put."""
    return replace(goal(mood, 0, 0), tilt=0, stretch=0)


class Motion:
    def __init__(self) -> None:
        self._mood = ""
        self._began = self._now = self._hopped = -math.inf
        self._breath = 0.0
        self._pose = Pose()

    def hop(self, now: float) -> None:
        self._hopped = now

    def hopping(self, now: float) -> bool:
        return now - self._hopped < HOPS * HOP_SECONDS + LANDING_SECONDS

    def step(self, mood: str, now: float, level: float, breaths: float) -> Pose:
        """Move on to `now`. `breaths` is how fast the pet breathes."""
        first, changed = not self._mood, mood != self._mood
        if changed:
            self._mood, self._began = mood, now
        after = min(FIRST_STEP_SECONDS if changed else 0.2, now - self._now)
        self._now = now
        there = goal(mood, now - self._began, level)
        share = 1 if first else 1 - math.exp(-after / SETTLE_SECONDS)
        self._pose = Pose(
            *(
                getattr(self._pose, field.name)
                + share * (getattr(there, field.name) - getattr(self._pose, field.name))
                for field in fields(Pose)
            )
        )
        self._breath += after * breaths
        lift, stretch = _hop(now - self._hopped)
        return replace(
            self._pose,
            lift=max(self._pose.lift, lift),
            stretch=self._pose.stretch + stretch + 0.015 * math.sin(self._breath),
        )


def _hop(seconds: float) -> tuple[float, float]:
    """How high the pet is and how much it stretches, `seconds` after it began to hop."""
    count, part = divmod(seconds / HOP_SECONDS, 1) if seconds >= 0 else (0, 0)
    if count < HOPS:
        height = math.sin(part * math.pi) * (1 - 0.4 * count)
        return 17 * height, 0.05 * height
    landed = (seconds - HOPS * HOP_SECONDS) / LANDING_SECONDS
    return 0, -0.08 * math.sin(landed * math.pi) if landed < 1 else 0
