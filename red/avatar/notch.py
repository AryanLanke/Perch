"""Perch's eyes at the notch: what they do, moment by moment (no Qt here; red/avatar/window.py draws them).

Perch sits upright at the top centre of the screen, its pocket's raised corners against the top edge. The
eyes stay sunk inside the pocket until they're needed (2026-12-11, the owner's choice):
- they pop up (a little spring) for "Hey Perch", while Perch listens, thinks or talks, and while the mouse
  is on it; afterwards they stay a moment (longer when the reply had a feeling) and sink back in;
- while up and idle they glide to look left, right or up now and then, and follow the mouse over Perch;
- they blink; while Perch talks they bob with the voice and show the reply's feeling.

Every number of the pose glides toward its target (`perch_draw.blend`); the height uses a spring, so the
eyes overshoot a little when they pop up. Nothing jumps but a blink and a closed eye (^ ^).
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import replace
from typing import Callable

from . import blinking, emotion_from_text
from .perch_draw import EYE_CENTRE, EYE_TOP, IDLE, POCKET_RIM, POSES, Pose, blend, settled

NOTCH_TOP = 280.0             # the top edge of the screen, in icon units (scripts/perch_render NOTCH_TOP)
SUNK = -(POCKET_RIM - EYE_TOP) - 16     # the eyes all the way inside the pocket
HEADROOM = 6.0                # the eyes stop this far under the screen's edge
RISE_SCALE = 0.6              # the poses' rises are made for the open edge: smaller under the screen's top
GAZE_DOWN = 10.0              # the pupils sit a little low, looking down at the user
TALK_BOB = 16.0               # how far the voice lifts the eyes at full loudness
LOOK_EVERY = (5.0, 11.0)      # seconds between glances while up and idle
LOOK_FOR = 1.6                # how long a glance lasts
GLANCES = ("look_left", "look_right", "look_up")
STAY_UP = 1.5                 # after listening or thinking, the eyes stay up this long
EMOTION_HOLD = 4.0            # a feeling from the reply stays this long after Perch stops talking
HOVER_STAY = 0.8              # after the mouse leaves
GLIDE = 0.14                  # seconds: the time constant of everything but the height
SPRING, DAMPING = 260.0, 18.0 # the height's spring (a little overshoot: the pop)
MAX_STEP = 0.05               # longer gaps (a busy PC, a test's clock) are taken as this

TALK_POSE = {None: "talk_1", "happy": "happy_talk_1", "laugh": "laugh", "sad": "sad_talk",
             "angry": "angry_talk", "surprised": "surprised", "shy": "shy"}
FEELING_POSE = {"happy": "happy", "laugh": "laugh_2", "sad": "sad", "angry": "angry",
                "surprised": "surprised", "shy": "shy"}
STATE_POSE = {"listening": "listen", "thinking": "think", "confirm": "think", "notice": "notice", "error": "shy"}


def _max_rise(scale: float) -> float:
    """The highest the eyes may go without the screen's top edge cutting them."""
    eye_top = EYE_CENTRE[False][1] - (EYE_CENTRE[False][1] - EYE_TOP) * scale
    return eye_top - (NOTCH_TOP + HEADROOM)


def at_notch(pose: Pose) -> Pose:
    """A pose from the table, fitted under the screen's top edge."""
    rise = min(pose.rise * RISE_SCALE, _max_rise(pose.scale))
    return replace(pose, rise=rise, look=(pose.look[0], pose.look[1] + GAZE_DOWN))


SUNK_POSE = replace(IDLE, rise=SUNK, look=(0.0, GAZE_DOWN))


class Eyes:
    """The eyes' state. Feed it the voice loop and the mouse; `step(now)` gives the pose to draw."""

    def __init__(self, clock: Callable[[], float] = time.monotonic, rng=None,
                 level: Callable[[], float] = lambda: 0.0):
        self.clock, self.rng, self.level = clock, rng or random.Random(), level
        now = clock()
        self.state = "idle"
        self.emotion: str | None = None
        self.emotion_until = 0.0
        self.up_until = 0.0
        self.hovered = False
        self.hover_x = 0.0                    # -1 (left edge of Perch) .. 1 (right edge)
        self.glance: str | None = None
        self.glance_until = 0.0
        self.next_glance = now + self.rng.uniform(*LOOK_EVERY)
        self.pose_name = "sunk"
        self.cur = SUNK_POSE
        self.rise_v = 0.0
        self.last = now
        self.goal = SUNK_POSE                  # the target of the last step

    # --- what happens ------------------------------------------------------------

    def set_state(self, state: str, text: str = "") -> None:
        now = self.clock()
        if state == "speaking":
            feeling = emotion_from_text(text)
            self.emotion = "happy" if feeling == "greeting" else feeling
        elif state in ("listening", "thinking"):
            self.emotion, self.emotion_until = None, 0.0
        if state == "idle" and self.state != "idle":
            if self.state == "speaking" and self.emotion:
                self.emotion_until = now + EMOTION_HOLD
            self.up_until = max(self.up_until, now + (EMOTION_HOLD if self.emotion else STAY_UP))
        self.state = state

    def said(self, text: str) -> None:
        feeling = emotion_from_text(text or "")
        if feeling and self.state == "speaking":
            self.emotion = "happy" if feeling == "greeting" else feeling

    def hover(self, on: bool, x: float = 0.0) -> None:
        if on:
            self.hover_x = max(-1.0, min(1.0, x))
        elif self.hovered:
            self.up_until = max(self.up_until, self.clock() + HOVER_STAY)
        self.hovered = on

    # --- where the eyes should be -------------------------------------------------------

    def up(self, now: float) -> bool:
        return self.state != "idle" or self.hovered or now < self.up_until or now < self.emotion_until

    def target(self, now: float) -> Pose:
        if now >= self.emotion_until and self.state != "speaking":
            self.emotion = None
        if not self.up(now):
            self.glance = None
            self.pose_name = "sunk"
            return SUNK_POSE
        if self.state == "speaking":
            self.pose_name = TALK_POSE.get(self.emotion, "talk_1")
            pose = POSES[self.pose_name]
            pose = replace(pose, rise=pose.rise + TALK_BOB * max(0.0, min(1.0, self.level())))
            return at_notch(pose)
        if self.state in STATE_POSE:
            self.pose_name = STATE_POSE[self.state]
            return at_notch(POSES[self.pose_name])
        if self.emotion:
            self.pose_name = FEELING_POSE.get(self.emotion, "idle")
            return at_notch(POSES[self.pose_name])
        if self.hovered:                       # it watches the mouse
            self.glance = None
            self.pose_name = "watch"
            return at_notch(replace(IDLE, look=(34.0 * self.hover_x, -2.0)))
        if self.glance and now >= self.glance_until:
            self.glance = None
            self.next_glance = now + self.rng.uniform(*LOOK_EVERY)
        elif not self.glance and now >= self.next_glance:
            self.glance = self.rng.choice(GLANCES)
            self.glance_until = now + LOOK_FOR
        self.pose_name = self.glance or "idle"
        return at_notch(POSES[self.pose_name])

    # --- moving there ---------------------------------------------------------------------

    def step(self, now: float | None = None) -> Pose:
        """Move toward the target and give the pose to draw now (with a blink when it's time)."""
        now = self.clock() if now is None else now
        dt = max(0.0, min(MAX_STEP, now - self.last))
        self.last = now
        goal = self.goal = self.target(now)
        if dt > 0:
            rise = self.cur.rise
            self.rise_v += (SPRING * (goal.rise - rise) - DAMPING * self.rise_v) * dt
            rise += self.rise_v * dt
            self.cur = replace(blend(self.cur, goal, 1.0 - math.exp(-dt / GLIDE)), rise=rise)
        return self.drawn(now)

    def jump(self) -> Pose:
        """Straight to the target, no gliding (a new size, the tests)."""
        now = self.clock()
        self.last = now
        self.cur, self.rise_v = self.target(now), 0.0
        self.goal = self.cur
        return self.drawn(now)

    def drawn(self, now: float) -> Pose:
        if self.cur.closed is None and self.cur.rise > SUNK + 20 and blinking(now):
            return replace(self.cur, closed="line")
        return self.cur

    def resting(self, now: float) -> bool:
        """Nothing will move until something happens: sunk and still."""
        return (not self.up(now) and abs(self.rise_v) < 0.5 and settled(self.cur, SUNK_POSE))

    def still(self) -> bool:
        """At the last target and not moving (only a blink can change what is drawn)."""
        return abs(self.rise_v) < 0.5 and settled(self.cur, self.goal)

    def visible(self) -> bool:
        """Any of the eyes is over the pocket's rim."""
        return self.cur.rise > SUNK + 4


__all__ = ["Eyes", "at_notch", "SUNK", "SUNK_POSE", "NOTCH_TOP", "EMOTION_HOLD", "STAY_UP", "HOVER_STAY",
           "LOOK_EVERY", "LOOK_FOR"]
