"""Sizes, speeds and timings of the companion's window."""

from __future__ import annotations



BUBBLE_SPACE = 190         # logical pixels above the head kept for the bubbles and the marks
BUBBLE_WIDTH = 270
BUBBLE_TEXT = 200          # characters shown in Perch's bubble
HEARD_TEXT = 120           # characters shown in the "you:" line
TYPE_SPEED = 38            # characters per second (a reply with no `said` events)
SAID_SPEED = 90            # characters per second for a piece that has just started to be spoken
NEW_REPLY_GAP = 8.0        # a piece this long after the last one starts a new reply
USER_INK = "#6b6f7a"       # grey: what Perch heard, against what Perch says
BUBBLE_HOLD = 5.0          # seconds the bubble stays after Perch goes quiet
DRAG_START = 6             # pixels of movement before a press becomes a pickup
GRAVITY = 3200.0           # pixels per second squared when dropped
HOVER_SECONDS = 1.6
NOTICE_SECONDS = 0.9
GREETING_SECONDS = 1.6
SLIDE_IN_SECONDS = 0.35    # called while hidden: from behind the screen's edge to all the way out
SLIDE_OUT_SECONDS = 0.25   # another companion named: this one slides off before the other slides in
EMOTION_HOLD = 4.0         # an emotion lingers this long after Perch stops talking
FAST, NORMAL, SLOW = 33, 100, 500      # timer intervals (ms): animating, awake, asleep
SIDE_PAD = 24
CORNER_SNAP = 180          # dropped this close to a side (or the top) of the screen: it goes there
JUMP_PX = 3.0              # B-4: a head that moves more than this between two frames is blended, not snapped
BLEND_SECONDS = 0.18
TUCK_LENGTH, TUCK_THICK = 96, 10  # B-3: the thin bar it shrinks to (logical pixels)
TUCK_HOVER_SECONDS = 0.3   # the mouse rests on the bar this long (not just passing over it) and it comes back
FADE_FROM = 0.72          # holding a side edge high up: the picture fades out from this share of its height
ANIM_SECONDS = 1.2         # the longest of the little animations below
MAX_SWING = 31.0           # degrees a carried body leans at most: the pendulum (28) plus the wobble (3)
STRETCH = (-0.05, 0.16)    # how far the pickup's springy stretch goes, squashed and stretched
CARRY_MARGIN = 8           # pixels of air around a carried body, so hands and feet are never cut
WARM_EVERY = 40            # ms between preloading steps (pictures of the other companions)
WARM_BATCH = 4             # pictures per step
