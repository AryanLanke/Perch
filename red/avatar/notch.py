"""Perch's eyes at the notch: what they do, moment by moment (no Qt here; red/avatar/window.py draws them).

Perch sits upright at the top centre of the screen, its pocket's raised corners against the top edge, its
eyes always out between them (the owner's choices, 2026-12-11). Calm first: mostly the eyes rest.
- They blink about once a minute, slowly: a pale lid slides down and back up, never a jump to another shape.
  Only now and then they glide to look left, right or up (every 25-60 s).
- After a minute with nothing going on, Perch tucks itself away: it slides up into the top edge, leaving a
  thin strip of the pocket. The mouse on that strip, or anything from the voice loop, brings it back down.
- The mouse resting on Perch (half a second; passing by does nothing) makes it watch the cursor: the eyes
  follow it anywhere on the screen while it is on Perch and for a few seconds after it leaves, then go back
  to resting.
- They rise a little (a spring) while Perch listens, thinks or talks, bob with the voice, and show the
  reply's feeling for a few seconds after it.

Every number of the pose glides toward its target (`perch_draw.blend`); the height uses a spring. Nothing
jumps but a closed eye (^ ^) of a feeling.
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import replace
from typing import Callable

from . import emotion_from_text
from .perch_draw import EYE_CENTRE, EYE_TOP, IDLE, POSES, Pose, blend, settled

NOTCH_TOP = 280.0             # the top edge of the screen, in icon units (scripts/perch_render NOTCH_TOP)
HEADROOM = 6.0                # the eyes stop this far under the screen's edge
RISE_SCALE = 0.6              # the poses' rises are made for the open edge: smaller under the screen's top
GAZE_DOWN = 10.0              # the pupils sit a little low, looking down at the user
TALK_BOB = 16.0               # how far the voice lifts the eyes at full loudness
LOOK_EVERY = (25.0, 60.0)     # seconds between glances while resting: rare, so it never distracts
LOOK_FOR = 1.8                # how long a glance lasts
GLANCES = ("look_left", "look_right", "look_up")
EMOTION_HOLD = 4.0            # a feeling from the reply stays this long after Perch stops talking
BLINK_EVERY = (50.0, 70.0)    # seconds between blinks: about once a minute (the owner's choice)
BLINK_CLOSE, BLINK_HOLD, BLINK_OPEN = 0.22, 0.08, 0.32   # the lid's way down, shut, and back up
BLINK_LID = 396.0             # the lid line when shut: just over the pocket's rim, so it shows as a line
WATCH_DWELL = 0.5             # the mouse must rest on Perch this long before it watches (passing by: nothing)
WATCH_AFTER = 4.0             # seconds the eyes keep following the cursor after it leaves Perch
WATCH_REACH = (36.0, 8.0, -18.0)   # the farthest the pupils go to watch: sideways, down, up (icon units)
WATCH_NEAR = 260.0            # pixels: a cursor this far away or more gets the full turn
GLIDE = 0.14                  # seconds: the time constant of the lids, size and blush
GLIDE_LOOK = 0.22             # the pupils: a little slower, so a glance is a glide
SPRING, DAMPING = 220.0, 22.0 # the height's spring
MAX_STEP = 0.05               # longer gaps (a busy PC, a test's clock) are taken as this
TUCK_AFTER = 60.0             # seconds with nothing going on before Perch tucks itself away
TUCK_SECONDS = 0.45           # how long the slide up or down takes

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


def look_toward(dx: float, dy: float) -> tuple[float, float]:
    """Where the pupils go to look at a point dx, dy pixels from Perch's eyes (y down)."""
    dist = math.hypot(dx, dy)
    if dist < 1:
        return (0.0, 0.0)
    reach = min(1.0, dist / WATCH_NEAR)
    side, down, up = WATCH_REACH
    x = dx / dist * reach * side
    y = dy / dist * reach * (down if dy > 0 else -up)
    return (x, y)


REST = at_notch(IDLE)


class Eyes:
    """The eyes' state. Feed it the voice loop and the mouse; `step(now)` gives the pose to draw."""

    def __init__(self, clock: Callable[[], float] = time.monotonic, rng=None,
                 level: Callable[[], float] = lambda: 0.0):
        self.clock, self.rng, self.level = clock, rng or random.Random(), level
        now = clock()
        self.state = "idle"
        self.emotion: str | None = None
        self.emotion_until = 0.0
        self.hovered = False
        self.hover_since = 0.0
        self.watch_until = 0.0                # following the cursor until then (and while hovered)
        self.watch_look = (0.0, 0.0)          # where the cursor is, as a pupil offset
        self.glance: str | None = None
        self.glance_until = 0.0
        self.next_glance = now + self.rng.uniform(*LOOK_EVERY)
        self.blink_at = now + self.rng.uniform(*BLINK_EVERY)
        self.pose_name = "idle"
        self.cur = REST
        self.goal = REST                      # the target of the last step
        self.rise_v = 0.0
        self.last = now
        self.last_activity = now              # the voice loop or the mouse; quiet for TUCK_AFTER: tuck away
        self.tuck_pos = 0.0                   # 0 out .. 1 tucked away, moving at a steady pace

    # --- what happens ------------------------------------------------------------

    def set_state(self, state: str, text: str = "") -> None:
        now = self.clock()
        self.last_activity = now
        if state == "speaking":
            feeling = emotion_from_text(text)
            self.emotion = "happy" if feeling == "greeting" else feeling
        elif state in ("listening", "thinking"):
            self.emotion, self.emotion_until = None, 0.0
        if state == "idle" and self.state == "speaking" and self.emotion:
            self.emotion_until = now + EMOTION_HOLD
        self.state = state

    def said(self, text: str) -> None:
        feeling = emotion_from_text(text or "")
        if feeling and self.state == "speaking":
            self.emotion = "happy" if feeling == "greeting" else feeling

    def hover(self, on: bool) -> None:
        """The mouse came onto Perch (on) or left it. Rested there long enough, it watches the cursor, and
        keeps watching a few seconds after it leaves."""
        now = self.clock()
        self.last_activity = now
        if on and not self.hovered:
            self.hover_since = now
        elif not on and self.hovered and now - self.hover_since >= WATCH_DWELL:
            self.watch_until = now + WATCH_AFTER
        self.hovered = on

    def busy(self, now: float) -> bool:
        """Something is going on: the voice loop, a feeling, the mouse."""
        return (self.state != "idle" or self.hovered or now < self.emotion_until or now < self.watch_until)

    def tucked_target(self, now: float) -> float:
        if self.busy(now):
            self.last_activity = now
            return 0.0
        return 1.0 if now - self.last_activity >= TUCK_AFTER else 0.0

    def tuck(self) -> float:
        """How far Perch is tucked away right now: 0 out .. 1 away, eased."""
        x = self.tuck_pos
        return x * x * (3 - 2 * x)

    def watching(self, now: float | None = None) -> bool:
        now = self.clock() if now is None else now
        return (self.hovered and now - self.hover_since >= WATCH_DWELL) or now < self.watch_until

    def cursor(self, dx: float, dy: float) -> None:
        """Where the cursor is now, in pixels from Perch's eyes (the window asks while watching)."""
        self.watch_look = look_toward(dx, dy)

    # --- where the eyes should be -------------------------------------------------------

    def target(self, now: float) -> Pose:
        if now >= self.emotion_until and self.state != "speaking":
            self.emotion = None
        if self.state == "speaking":
            self.pose_name = TALK_POSE.get(self.emotion, "talk_1")
            pose = POSES[self.pose_name]
            return at_notch(replace(pose, rise=pose.rise + TALK_BOB * max(0.0, min(1.0, self.level()))))
        if self.state in STATE_POSE:
            self.pose_name = STATE_POSE[self.state]
            return at_notch(POSES[self.pose_name])
        if self.emotion:
            self.pose_name = FEELING_POSE.get(self.emotion, "idle")
            return at_notch(POSES[self.pose_name])
        if self.watching(now):                 # it watches the cursor
            self.glance = None
            self.pose_name = "watch"
            return at_notch(replace(IDLE, look=self.watch_look))
        if self.tuck_pos > 0:                  # tucking away or away: no glances, nobody sees them
            self.glance = None
            self.pose_name = "idle"
            return REST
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
        tuck_goal = self.tucked_target(now)
        if dt > 0 and self.tuck_pos != tuck_goal:
            move = dt / TUCK_SECONDS
            self.tuck_pos = min(tuck_goal, self.tuck_pos + move) if tuck_goal > self.tuck_pos \
                else max(tuck_goal, self.tuck_pos - move)
        if dt > 0:
            rise = self.cur.rise
            self.rise_v += (SPRING * (goal.rise - rise) - DAMPING * self.rise_v) * dt
            rise += self.rise_v * dt
            moved = blend(self.cur, goal, 1.0 - math.exp(-dt / GLIDE))
            k = 1.0 - math.exp(-dt / GLIDE_LOOK)
            look = (self.cur.look[0] + (goal.look[0] - self.cur.look[0]) * k,
                    self.cur.look[1] + (goal.look[1] - self.cur.look[1]) * k)
            self.cur = replace(moved, rise=rise, look=look)
        return self.drawn(now)

    def jump(self) -> Pose:
        """Straight to the target, no gliding (a new size, the tests)."""
        now = self.clock()
        self.last = now
        self.cur, self.rise_v = self.target(now), 0.0
        self.goal = self.cur
        return self.drawn(now)

    def blink(self, now: float) -> float:
        """How shut the lids are for the blink right now: 0 open .. 1 shut, eased both ways."""
        t = now - self.blink_at
        total = BLINK_CLOSE + BLINK_HOLD + BLINK_OPEN
        if t >= total:
            self.blink_at = now + self.rng.uniform(*BLINK_EVERY)
            return 0.0
        if t < 0:
            return 0.0
        if t < BLINK_CLOSE:
            x = t / BLINK_CLOSE
            return x * x * (3 - 2 * x)
        if t < BLINK_CLOSE + BLINK_HOLD:
            return 1.0
        x = 1.0 - (t - BLINK_CLOSE - BLINK_HOLD) / BLINK_OPEN
        return x * x * (3 - 2 * x)

    def blinking(self, now: float, lead: float = 0.0) -> bool:
        """A blink is on (or starts within `lead` seconds)."""
        return self.blink_at - lead <= now < self.blink_at + BLINK_CLOSE + BLINK_HOLD + BLINK_OPEN

    def drawn(self, now: float) -> Pose:
        """The pose to paint: the current one with the blink's lids over it."""
        shut = self.blink(now) if self.cur.closed is None else 0.0
        if shut <= 0.0:
            return self.cur
        outer, inner = self.cur.lid if self.cur.lid is not None else (EYE_TOP - 25, EYE_TOP - 25)
        return replace(self.cur, lid=(outer + (BLINK_LID - outer) * shut, inner + (BLINK_LID - inner) * shut))

    def still(self) -> bool:
        """At the last target and not moving (only a blink can change what is drawn)."""
        now = self.clock()
        return (abs(self.rise_v) < 0.5 and settled(self.cur, self.goal)
                and (self.away() or not self.blinking(now, lead=0.06))
                and self.tuck_pos == self.tucked_target(now))

    def away(self) -> bool:
        """Tucked away all the way, and staying there."""
        return self.tuck_pos == 1.0


__all__ = ["Eyes", "at_notch", "look_toward", "REST", "NOTCH_TOP", "EMOTION_HOLD", "WATCH_AFTER", "WATCH_DWELL",
           "BLINK_EVERY", "TUCK_AFTER", "TUCK_SECONDS",
           "LOOK_EVERY", "LOOK_FOR"]
