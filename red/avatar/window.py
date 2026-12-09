"""The companion's window (PySide6): it peeks over the bottom edge of the screen.

- It sits on the bottom edge of the work area (above the taskbar), anywhere along it or in a corner,
  forearms on the edge. Breathing is a slight stretch of the picture, so it never looks frozen.
- Hover: it brightens up (or wakes up if it was asleep). Click: the chat window opens. Right-click: a menu.
- Press and drag: you pick it up. The whole body shows, dangling and swinging under the cursor, and it
  says "whoa!". Let go and it drops back to the edge where you let go.
- While Milo talks, the mouth follows the voice (MouthMeter) and a speech bubble types the reply out.
- Marks over the head (zzz, !, ?, a tear, an anger mark, a note) make the feeling readable when small.
- Asleep after 5 minutes of nothing; hidden while a full-screen app or game is in front.

`set_state()` is safe from any thread (a Qt signal), like the other overlays in red/overlay.py.
Transparent pixels let clicks through to the window below (a Windows layered window), so only the
character itself is clickable.
"""

from __future__ import annotations

import functools
import json
import logging
import math
import random
import time
from pathlib import Path
from typing import Callable

from . import (DEFAULT_ACCENT, FALLBACK, HOVER_LOOKS, SIDE_OF, SIDES, SIZES, TOP_SIDES, SLEEP_AFTER_SECONDS, WINDOW_SETS,
               Look, MouthMeter, Sprites, available_companions, clip_paths, companion_folder,
               emotion_from_text, frame_for_side, hover_look, kokoro_synthesizer, load_sprites, make_clips,
               mark_for, meter_speaker, mouth_offset, pick_frame, play_clip, side_for, side_height, uncut)
from .. import events
from . import dialogs, idle
from ..overlay import STATES, Overlay, _check_state, _clean

log = logging.getLogger(__name__)

BUBBLE_SPACE = 190         # logical pixels above the head kept for the bubbles and the marks
BUBBLE_WIDTH = 270
BUBBLE_TEXT = 200          # characters shown in Milo's bubble
HEARD_TEXT = 120           # characters shown in the "you:" line
TYPE_SPEED = 38            # characters per second (a reply with no `said` events)
SAID_SPEED = 90            # characters per second for a piece that has just started to be spoken
NEW_REPLY_GAP = 8.0        # a piece this long after the last one starts a new reply
USER_INK = "#6b6f7a"       # grey: what Milo heard, against what Milo says
BUBBLE_HOLD = 5.0          # seconds the bubble stays after Milo goes quiet
DRAG_START = 6             # pixels of movement before a press becomes a pickup
GRAVITY = 3200.0           # pixels per second squared when dropped
HOVER_SECONDS = 1.6
NOTICE_SECONDS = 0.9
GREETING_SECONDS = 1.6
SLIDE_IN_SECONDS = 0.35    # called while hidden: from behind the screen's edge to all the way out
SLIDE_OUT_SECONDS = 0.25   # another companion named: this one slides off before the other slides in
EMOTION_HOLD = 4.0         # an emotion lingers this long after Milo stops talking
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


# Pictures, scaled for the screen, shared by every window: a companion seen before, or preloaded, comes
# back without reading a file (switching in well under 1 s). (path, px per metre, dpr) -> QPixmap.
_PIXMAPS: dict[tuple[str, float, float], object] = {}


def _pixmap(path: Path, scale: float, dpr: float):
    """The picture at `path`, scaled by `scale` for a screen with `dpr`, from the cache or the disk."""
    key = (str(path), round(scale, 6), dpr)
    pm = _PIXMAPS.get(key)
    if pm is None:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QPixmap
        pm = QPixmap(str(path))
        if not pm.isNull():
            pm = pm.scaled(round(pm.width() * scale * dpr), round(pm.height() * scale * dpr),
                           Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            pm.setDevicePixelRatio(dpr)
        _PIXMAPS[key] = pm
    return pm


def forget_pixmaps(keep: Callable[[tuple], bool]) -> None:
    """Drop the cached pictures `keep` says no to (another size, a companion that isn't preloaded)."""
    for key in [k for k in _PIXMAPS if not keep(k)]:
        del _PIXMAPS[key]


class Frames:
    """A companion's pictures for the window: name -> QPixmap, loaded on first use (from the cache)."""

    def __init__(self, sprites: Sprites, scale: float, dpr: float):
        self.sprites, self.scale, self.dpr = sprites, scale, dpr

    def __contains__(self, name: str) -> bool:
        frame = self.sprites.frames.get(name)
        return frame is not None and frame.set in WINDOW_SETS

    def get(self, name: str, default=None):
        if name not in self:
            return default
        pm = _pixmap(self.sprites.frames[name].path, self.scale, self.dpr)
        return default if pm.isNull() else pm

    def __getitem__(self, name: str):
        pm = self.get(name)
        if pm is None:
            raise KeyError(name)
        return pm

    def loaded(self, name: str) -> bool:
        return (str(self.sprites.frames[name].path), round(self.scale, 6), self.dpr) in _PIXMAPS


def body_edge(path: Path, row: float, band: float, left: bool) -> float | None:
    """The outermost opaque column of a picture (its pixels) within `band` rows of `row`, on the left or
    the right; None if that band is empty."""
    import numpy as np
    from PySide6.QtGui import QImage
    image = QImage(str(path))
    if image.isNull():
        return None
    image = image.convertToFormat(QImage.Format.Format_RGBA8888)
    raw = np.frombuffer(image.constBits(), np.uint8, count=image.sizeInBytes())
    alpha = raw.reshape(image.height(), image.bytesPerLine())[:, : image.width() * 4][:, 3::4]
    top = max(0, int(row - band))
    bottom = min(image.height(), int(row + band) + 1)
    cols = np.flatnonzero((alpha[top:bottom] > 60).any(axis=0))
    if cols.size == 0:
        return None
    return float(cols.min() if left else cols.max())


@functools.lru_cache(maxsize=32)
def carry_box(width: float, height: float, grab_x: float, grab_y: float) -> tuple[float, float, float, float]:
    """Where a carried picture (width x height, held at grab) can reach, around the grab point, while it
    swings up to MAX_SWING either way and stretches as much as STRETCH: (left, top, right, bottom)."""
    corners = [(-grab_x, -grab_y), (width - grab_x, -grab_y), (-grab_x, height - grab_y),
               (width - grab_x, height - grab_y)]
    xs, ys = [], []
    for degrees in range(-int(MAX_SWING), int(MAX_SWING) + 1):
        a = math.radians(degrees)
        cos, sin = math.cos(a), math.sin(a)
        for s in STRETCH + (0.0,):
            sx, sy = 1 - s * 0.5, 1 + s
            for x, y in corners:
                x, y = x * sx, y * sy
                xs.append(x * cos - y * sin)
                ys.append(x * sin + y * cos)
    return min(xs), min(ys), max(xs), max(ys)


def fullscreen_app_in_front() -> bool:
    """True when the companion should stay out of the way: a game in front (even windowed), or any
    window covering its whole monitor (a video, a presentation). red.windows.foreground_app() decides."""
    try:
        from ..windows import foreground_app
        app = foreground_app()
        return app.full_screen or app.kind == "game"
    except Exception:  # noqa: BLE001 - not Windows, or the call failed: never hide by mistake
        return False


@functools.cache
def _window_class():
    from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer, Signal
    from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QGuiApplication, QImage, QLinearGradient, QPainter,
                               QPainterPath, QPen, QPixmap)
    from PySide6.QtWidgets import QMenu, QWidget

    class CompanionWindow(QWidget):
        state_changed = Signal(str, str)
        heard_signal = Signal(str)            # events "heard", "said" and "mic" arrive on Milo's voice
        said_signal = Signal(str)             # thread: these queued signals hand them to Qt
        mic_signal = Signal(bool)
        conv_signal = Signal(str, bool)       # events conversation / zipped / paused / not_for_me (kind, on)
        summon_signal = Signal()              # the summon/hide hotkey (pynput's thread -> Qt)
        companion_signal = Signal(str)        # event "companion": switched by a voice command or the app
        idle_signal = Signal(str)             # event "idle_action": look around, yawn, doze, wander...
        finished = Signal()

        def __init__(self, sprites: Sprites, *, size: str = "medium", models_dir: Path | None = None,
                     companion: str = "red", state_file: Path | None = None,
                     clock: Callable[[], float] = time.monotonic, meter: MouthMeter | None = None,
                     check_fullscreen: Callable[[], bool] = fullscreen_app_in_front):
            super().__init__(None)
            self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                                | Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            self.setMouseTracking(True)
            self.setWindowTitle("Milo companion")
            self.clock = clock
            self.meter = meter or MouthMeter()
            self.models_dir = models_dir
            self.companion = companion
            self.state_file = state_file
            self.check_fullscreen = check_fullscreen
            self.on_click: Callable[[], None] | None = None
            self.size_name = size if size in SIZES else "medium"
            self.look = Look(since=clock())
            self.last_activity = clock()
            self.until: dict[str, float] = {}           # temporary states and emotions -> end time
            self.turn_emotion: str | None = None
            self.bubble_text = ""
            self.bubble_started = 0.0
            self.bubble_until = 0.0
            self.pieces: list[tuple[str, float]] = []   # what Milo has said this reply, with when each began
            self.pending_text = ""                       # the reply text of a "speaking" state, not yet voiced
            self.said_this_turn = False
            self.fresh = True                            # the next `said` starts a new reply
            self.pending_shown = False                   # the bubble shows a fallback line, not pieces
            self.reveal_from = 0                         # the characters before this are already shown
            self.type_speed = TYPE_SPEED
            self.heard_text = ""                         # what the user said, shown as "you: ..."
            self.heard_at = 0.0
            self.heard_until = 0.0
            self.muted = False                           # microphone off: a crossed mic on the companion
            self.on_mic: Callable[[bool], None] | None = None     # the host mutes the listener
            # Conversation mode (the mic button, like Windows Copilot): red/conversation.py
            self.convo = False                           # every sentence is for Milo: a glowing ring
            self.zipped = False                          # the mouth is zipped: deaf until clicked or Hey Milo
            self.paused = False                          # another app has the microphone
            self.not_for_me_until = 0.0                  # not for me? in grey on the bubble
            self.not_for_me_at = (QRectF(), QPointF())   # where it was last painted, and the head (tests)
            self.on_conversation: Callable[[], bool] | None = None   # VoiceApp.toggle_conversation
            self.mic_rect = QRectF()                     # where the mic button was painted (for clicks)
            self.rng = random.Random()
            self.actions = None                           # MenuActions: reminders, tasks, talk, music
            self.on_settings: Callable[[], None] | None = None
            self.on_quit: Callable[[], None] | None = None
            self.on_quiet: Callable[[bool], None] | None = None
            self.on_switch: Callable[[str], None] | None = None   # switch everywhere (voice, persona)
            self.quiet = False
            self.script: idle.Script | None = None        # an idle frame sequence being played
            self.walk: idle.Walk | None = None            # a hop-walk along the edge
            self.idle_frame: str | None = None
            self.idle_next = clock() + idle.next_gap(self.rng, first=True)
            self.idle_events_until = 0.0                  # idle_action events are arriving: no own timer
            self.idle_switches: dict = {}                 # companion.toml [idle]; missing means on
            self._load_traits()
            self.press_at: QPointF | None = None
            self.grab_offset = QPointF(0, 0)
            self.drag_pos = QPointF(0, 0)
            self.last_drag = (QPointF(0, 0), 0.0)
            self.swing = 0.0
            self.swing_speed = 0.0
            self.fall_y = 0.0
            self.fall_v = 0.0
            self.hidden_for_fullscreen = False
            self.frame_name = ""
            self.pickup_clips: list[Path] = []
            self.drop_clips: list[Path] = []
            self.x_center: float | None = None
            self.side = "right"                          # edge, left, right (bottom corners) or top
            self.side_y: float | None = None             # left/right only: the picture's top when it holds the
            #                                              side edge above the corner (B-2); None: the corner
            self.blend: tuple[str, float] | None = None  # B-4: (the frame fading out, when it began)
            self.tucked = False                          # B-3: shrunk to a thin bar at its edge
            self.tuck_hover: float | None = None         # when the mouse came onto the bar
            self.anims: dict[str, float] = {}
            self.hover_kind: str | None = None           # wave, smile, curious or shy (HOVER_LOOKS)
            self.handover: tuple[str, float] | None = None   # (the named companion, when it slides in)
            self.load(sprites)
            self._restore()
            self._state_seen = self._state_stamp()
            self._pack_seen = self._pack_stamp()

            self.state_changed.connect(self._apply, Qt.ConnectionType.QueuedConnection)
            self.heard_signal.connect(self._on_heard, Qt.ConnectionType.QueuedConnection)
            self.said_signal.connect(self._on_said, Qt.ConnectionType.QueuedConnection)
            self.mic_signal.connect(self._on_mic, Qt.ConnectionType.QueuedConnection)
            self.conv_signal.connect(self._on_conv, Qt.ConnectionType.QueuedConnection)
            self.idle_signal.connect(self._on_idle_action, Qt.ConnectionType.QueuedConnection)
            self.companion_signal.connect(self._on_companion, Qt.ConnectionType.QueuedConnection)
            self.summon_signal.connect(self.summon, Qt.ConnectionType.QueuedConnection)
            self.timer = QTimer(self)
            self.timer.timeout.connect(self.tick)
            self.timer.start(NORMAL)
            self.full_timer = QTimer(self)
            self.full_timer.timeout.connect(self._slow_checks)
            self.full_timer.start(2000)
            self.warm_timer = QTimer(self)                 # preloading pictures, a few at a time
            self.warm_timer.timeout.connect(self._warm)
            if self.warm_queue:
                self.warm_timer.start(WARM_EVERY)

        # --- pictures --------------------------------------------------------

        def load(self, sprites: Sprites) -> None:
            """Take a companion's pictures. They load when first shown, from a cache shared with the
            other companions (preloaded in the background, _warm), so this is quick."""
            self.sprites = sprites
            dpr = max(1.0, self.devicePixelRatioF())
            self.scale = SIZES[self.size_name] / sprites.px_per_metre
            self.pixmaps = Frames(sprites, self.scale, dpr)
            self.pixmaps["peek_idle"]                    # the one picture every companion has, now
            self.set_size = {}                           # frame set -> (width, height) on screen
            for set_name in WINDOW_SETS:
                if set_name in sprites.sizes and any(f.set == set_name for f in sprites.frames.values()):
                    w, h = sprites.sizes[set_name]
                    self.set_size[set_name] = (round(w * self.scale * dpr) / dpr, round(h * self.scale * dpr) / dpr)
            self.body_w, self.body_h = self.set_size.get("body", self.set_size["peek"])
            self.badge_spots: dict[str, QPointF | None] = {}
            self._plan_warm()

        # --- preloading: the pictures of this companion and the next ones, a few at a time ---------

        def _plan_warm(self) -> None:
            """What to preload: this companion's pictures for where it sits and for being carried, then
            the rest of them, then the same two sets of every other companion, so a switch shows the
            new one at once. Cached pictures of another size, or of another companion's other sets, go."""
            dpr = self.pixmaps.dpr
            wanted: list[tuple[Frames, str]] = []
            keep: set[str] = set()

            def add(frames: Frames, sets: tuple[str, ...] | None) -> None:
                for name, frame in frames.sprites.frames.items():
                    if frame.set in WINDOW_SETS and (sets is None or frame.set in sets):
                        wanted.append((frames, name))
                        keep.add(str(frame.path))
            first = (self.prefix, "body")
            add(self.pixmaps, first)
            add(self.pixmaps, None)
            others = []
            if self.models_dir is not None:
                for cid in available_companions(self.models_dir):
                    if cid == self.companion:
                        continue
                    try:
                        other = load_sprites(companion_folder(self.models_dir, cid))
                    except (OSError, ValueError, KeyError):
                        continue
                    others.append(Frames(other, SIZES[self.size_name] / other.px_per_metre, dpr))
            for frames in others:
                add(frames, (self.prefix, "body"))
            forget_pixmaps(lambda key: key[0] in keep and key[2] == dpr
                           and any(key[1] == round(SIZES[self.size_name] / f.sprites.px_per_metre, 6)
                                   for f in [self.pixmaps, *others]))
            self.warm_queue = []
            seen: set[tuple[int, str]] = set()
            for frames, name in wanted:
                if (id(frames), name) not in seen and not frames.loaded(name):
                    seen.add((id(frames), name))
                    self.warm_queue.append((frames, name))
            timer = getattr(self, "warm_timer", None)
            if timer is not None and self.warm_queue and not timer.isActive():
                timer.start(WARM_EVERY)

        def _warm(self) -> None:
            """One preloading step: a few pictures (about 4 ms each), then back to the window's life."""
            for _ in range(WARM_BATCH):
                if not self.warm_queue:
                    self.warm_timer.stop()
                    return
                frames, name = self.warm_queue.pop(0)
                frames.get(name)

        def has(self, name: str) -> bool:
            return name in self.pixmaps

        @property
        def prefix(self) -> str:
            """The frame set for where it sits; a corner the model has no frames for is the edge."""
            prefix = SIDES.get(self.side, "peek")
            while prefix not in self.set_size and prefix in FALLBACK:
                prefix = FALLBACK[prefix]
            return prefix if prefix in self.set_size else "peek"

        @property
        def perch_size(self) -> tuple[float, float]:
            return self.set_size[self.prefix]

        def mark_point(self, name: str, key: str = "head") -> QPointF:
            """A mark of the current frame, in the frame's display pixels."""
            frame = self.sprites.frames.get(name) or self.sprites.frames["peek_idle"]
            x, y = frame.marks.get(key, [0, 0])
            return QPointF(x * self.scale, y * self.scale)

        # --- where it sits ---------------------------------------------------

        def perch(self) -> None:
            """Sit in a bottom corner (side left/right, flush with the screen's side) or on the bottom
            edge at x_center (the middle of the character)."""
            area = QGuiApplication.primaryScreen().availableGeometry() if self.x_center is None \
                else self._area_for(self.x_center)
            w, h = self.perch_size
            if self.tucked:
                self.setGeometry(self._tuck_rect(area, w, h))
                return
            width = max(w, BUBBLE_WIDTH) + (SIDE_PAD if self.prefix != "peek" else 2 * SIDE_PAD)
            height = BUBBLE_SPACE + h
            top = round(area.bottom() + 1 - height)
            if self.prefix in ("cornerR", "topR"):
                left = area.right() + 1 - width
                self.x_center = area.right() + 1 - w / 2
            elif self.prefix in ("cornerL", "topL"):
                left = area.left()
                self.x_center = area.left() + w / 2
            else:
                if self.side in ("left", "top-left"):         # a corner this model has no frames for
                    self.x_center = area.left() + w / 2
                elif self.side in ("right", "top-right"):
                    self.x_center = area.right() - w / 2
                elif self.x_center is None:
                    self.x_center = area.right() - w / 2 - SIDE_PAD
                self.x_center = min(max(self.x_center, area.left() + w / 2), area.right() - w / 2)
                left = self.x_center - width / 2
            if self.hanging:
                top = area.top()                         # hanging: the picture's top on the top edge
            elif self.on_side_edge:                      # holding the side edge at the spot it was put
                top = round(min(max(self.side_y - BUBBLE_SPACE, area.top()), area.bottom() + 1 - height))
            self.setGeometry(round(left), top, round(width), round(height))

        @property
        def on_side_edge(self) -> bool:
            """Holding the left or right screen edge above the corner, at the saved height (B-2)."""
            return self.side_y is not None and self.prefix in ("cornerL", "cornerR")

        # --- tucked away (B-3) -----------------------------------------------------

        def _tuck_rect(self, area, w: float, h: float):
            """The thin bar it shrinks to, on the screen edge it sits at: along the bottom edge (in its
            corner, or under where it stands), along the top edge when hanging, down the side edge
            at its saved height."""
            length, thick = TUCK_LENGTH, TUCK_THICK
            if self.on_side_edge:
                x = area.left() if self.prefix == "cornerL" else area.right() + 1 - thick
                y = min(max(self.side_y, area.top()), area.bottom() + 1 - length)
                return QRect(round(x), round(y), thick, length)
            if self.prefix in ("cornerL", "topL"):
                x = area.left()
            elif self.prefix in ("cornerR", "topR"):
                x = area.right() + 1 - length
            else:
                centre = self.x_center if self.x_center is not None else area.right() - w / 2
                x = min(max(centre - length / 2, area.left()), area.right() + 1 - length)
            y = area.top() if self.hanging else area.bottom() + 1 - thick
            return QRect(round(x), round(y), length, thick)

        def tuck_away(self) -> None:
            """From the menu: shrink to a thin bar at its edge. The mouse resting on it, a click, its
            name, the hotkey or anything it has to say brings it back (`untuck`)."""
            if self.tucked or self.look.dragging or self.look.falling:
                return
            self.cancel_idle()
            self.handover = None
            self.tucked, self.tuck_hover = True, None
            self.mic_rect = QRectF()
            self.perch()
            self._save()
            self.update()

        def untuck(self) -> None:
            """Back from the bar: it slides out from its edge and waves, like being called."""
            if not self.tucked:
                return
            now = self.clock()
            self.tucked, self.tuck_hover = False, None
            self.perch()
            self._save()
            self.anims.pop("slide_out", None)
            self.animate("slide_in")
            self.until["greeting"] = now + GREETING_SECONDS
            self.last_activity = now
            self._speed(FAST)
            self.tick()

        def out_of_sight(self) -> bool:
            """Hidden (not shown, but not for a full-screen app) or tucked into its bar: called, it comes out."""
            return (self.tucked or not self.isVisible()) and not self.hidden_for_fullscreen

        def _paint_tucked(self) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            accent = QColor(self.sprites.accent)
            if not accent.isValid():
                accent = QColor(DEFAULT_ACCENT)
            p.setPen(Qt.PenStyle.NoPen)
            glow = QColor(accent)
            glow.setAlpha(200 if self.tuck_hover is not None else 150)
            p.setBrush(glow)
            r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
            p.drawRoundedRect(r, min(r.width(), r.height()) / 2, min(r.width(), r.height()) / 2)
            p.end()

        @property
        def hanging(self) -> bool:
            """Upside down from the top edge: the picture is at the top and the bubble below it."""
            return self.prefix in ("top", "topL", "topR")

        def sprite_top(self, h: float) -> float:
            return 0.0 if self.hanging else self.height() - h

        def sprite_left(self, w: float) -> float:
            """Where the picture starts inside the window: flush with the screen side in a corner."""
            if self.prefix in ("cornerR", "topR"):
                return self.width() - w
            if self.prefix in ("cornerL", "topL"):
                return 0.0
            return (self.width() - w) / 2

        def place(self, side: str) -> None:
            self.side = side if side in SIDES else "edge"
            self.side_y = None                           # a named place is the corner or the edge
            self.perch()
            self._save()
            self._plan_warm()                            # the other companions' pictures for this spot
            self.until["notice"] = self.clock() + NOTICE_SECONDS
            self.animate("land")

        # --- little animations ------------------------------------------------
        # pop: picked up (a springy stretch); land: a squash when it settles; hop: a hop toward you on
        # hover, with a heart floating off; jolt: a startled shake when woken.

        def animate(self, name: str) -> None:
            self.anims[name] = self.clock()

        def anim_age(self, name: str, now: float, length: float) -> float | None:
            start = self.anims.get(name)
            if start is None or now - start > length:
                return None
            return now - start

        def animating(self, now: float) -> bool:
            return any(now - start < ANIM_SECONDS for start in self.anims.values())

        def _area_for(self, x: float):
            for screen in QGuiApplication.screens():
                g = screen.availableGeometry()
                if g.left() <= x <= g.right():
                    return g
            return QGuiApplication.primaryScreen().availableGeometry()

        def _restore(self) -> None:
            try:
                saved = json.loads(Path(self.state_file).read_text(encoding="utf-8")) if self.state_file else {}
                self.x_center = float(saved["x"]) if saved.get("x") is not None else None
                self.side = saved.get("side", "right") if saved.get("side") in SIDES else "right"
                self.side_y = float(saved["y"]) if saved.get("y") is not None and self.side in ("left", "right") \
                    else None
                self.tucked = bool(saved.get("tucked"))
            except (OSError, ValueError, KeyError, TypeError):
                self.x_center = None
                self.side_y = None
                self.tucked = False
            self.perch()

        def _save(self) -> None:
            if not self.state_file:
                return
            try:
                path = Path(self.state_file)
                path.parent.mkdir(parents=True, exist_ok=True)
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                    data = data if isinstance(data, dict) else {}
                except (OSError, ValueError):
                    data = {}
                data.update({"x": self.x_center, "side": self.side, "y": self.side_y, "tucked": self.tucked,
                             "companion": self.companion, "size": self.size_name})
                path.write_text(json.dumps(data), encoding="utf-8")
                self._state_seen = self._state_stamp()          # our own write is not news
            except OSError:
                log.debug("Couldn't save the companion's spot", exc_info=True)

        # --- states from Milo ---------------------------------------------------

        def _apply(self, state: str, text: str) -> None:
            now = self.clock()
            previous = self.look.state
            if state != "idle":
                self.last_activity = now
                self.cancel_idle()
                if self.out_of_sight():
                    self.come_out()                      # hidden or tucked ("Hey Milo"): it slides out and waves
            if previous == "sleeping" and state != "idle":
                self.until["notice"] = now + NOTICE_SECONDS
            if state == "listening" and previous in ("idle", "sleeping"):
                self.until["notice"] = now + NOTICE_SECONDS
            if state == "speaking":
                feeling = emotion_from_text(text)
                if feeling == "greeting":
                    self.until["greeting"] = now + GREETING_SECONDS
                    feeling = "happy"
                if feeling:
                    self.turn_emotion = feeling
                # The words appear with the voice (the `said` events), never before it. This state comes
                # before the audio starts, so the text only waits here as a fallback for a speaker that
                # sends no `said`: tick() shows it once the voice is really sounding.
                if not self.said_this_turn:
                    self.pending_text = self._first_line(text)
            elif state in ("error", "confirm") and text:
                self._bubble(text, now)
            elif state in ("listening", "thinking"):
                if state == "listening":
                    self.turn_emotion = None
                    self.heard_until = now           # the user talks again: their last line goes too
                self._next_reply()
                self.bubble_until = now          # the last reply goes once you talk again
            if state == "idle":
                self.bubble_until = now + BUBBLE_HOLD
                if self.heard_until == float("inf"):
                    self.heard_until = now + BUBBLE_HOLD
                if self.turn_emotion:
                    self.until["emotion"] = now + EMOTION_HOLD
            self.look.state = state
            self.look.since = now
            self._speed(FAST)
            self.tick()

        @staticmethod
        def _first_line(text: str) -> str:
            first = (text or "").strip().splitlines()[0] if (text or "").strip() else ""
            if len(first) > BUBBLE_TEXT:
                first = first[:BUBBLE_TEXT - 1].rstrip() + "…"
            return first

        def _bubble(self, text: str, now: float) -> None:
            """Show a whole line at once (a question or a problem, and the fallback for a reply)."""
            first = self._first_line(text)
            if first != self.bubble_text:
                self.bubble_text = first
                self.bubble_started = now
                self.reveal_from = 0
                self.type_speed = TYPE_SPEED
            self.pieces = []
            self.bubble_until = float("inf")

        def _next_reply(self) -> None:
            """What comes next is a new reply: the pieces so far are old."""
            self.fresh = True
            self.said_this_turn = False
            self.pending_text = ""

        # --- the user's words, Milo's words, the microphone ----------------------
        # Handlers of red.events run on Milo's voice thread: the overlay turns them into these queued
        # signals, so the slots below run on the Qt thread.

        def _on_heard(self, text: str) -> None:
            """The transcript is final: show it at once, grey and italic ("you: ...")."""
            now = self.clock()
            text = " ".join((text or "").split())
            if not text:
                return
            if len(text) > HEARD_TEXT:
                text = text[:HEARD_TEXT - 1].rstrip() + "…"
            self.heard_text, self.heard_at, self.heard_until = text, now, float("inf")
            self.bubble_text, self.pieces, self.bubble_until = "", [], now
            self._next_reply()
            self.last_activity = now
            if self.out_of_sight():
                self.come_out()
            self._speed(FAST)
            self.tick()

        def _on_said(self, text: str) -> None:
            """One piece of Milo's reply, right after its audio started: reveal it now."""
            now = self.clock()
            text = " ".join((text or "").split())
            if not text:
                return
            gap = now - (self.pieces[-1][1] if self.pieces else now)
            if self.fresh or self.pending_shown or gap > NEW_REPLY_GAP:
                self.pieces = []
            self.fresh = self.pending_shown = False
            self.said_this_turn = True
            self.pending_text = ""
            self.pieces.append((text, now))
            while len(self.pieces) > 1 and sum(len(t) + 1 for t, _ in self.pieces) > BUBBLE_TEXT:
                self.pieces.pop(0)                   # the oldest pieces make room
            before = " ".join(t for t, _ in self.pieces[:-1])
            joined = " ".join(t for t, _ in self.pieces)
            if len(joined) > BUBBLE_TEXT:
                joined = "…" + joined[-(BUBBLE_TEXT - 1):]
                before = joined[: max(0, len(joined) - len(self.pieces[-1][0]))]
            self.bubble_text = joined
            self.reveal_from = len(before) + (1 if before else 0)
            self.bubble_started = now
            self.type_speed = SAID_SPEED
            self.bubble_until = float("inf")
            self.last_activity = now
            if self.out_of_sight():
                self.come_out()
            self._speed(FAST)
            self.tick()

        def _on_conv(self, kind: str, on: bool) -> None:
            if kind == "conversation":
                self.convo = bool(on)
                if on:
                    self.zipped = False
            elif kind == "zipped":
                self.zipped = bool(on)
            elif kind == "paused":
                self.paused = bool(on)
            elif kind == "not_for_me":
                self.not_for_me_until = self.clock() + 3.0
            self.last_activity = self.clock()
            self.update()

        def click_mic(self) -> None:
            """The mic button: conversation mode on, or (while it listens) the zipped mouth."""
            if self.on_conversation is None:
                log.warning("No conversation control is connected")
                return
            try:
                self.on_conversation()
            except Exception:  # noqa: BLE001 - the window must survive it
                log.exception("The mic button failed")

        def _on_mic(self, muted: bool) -> None:
            self.muted = bool(muted)
            self.update()

        def toggle_mic(self) -> None:
            """Microphone off or on from the menu: the host mutes the listener, then the badge shows."""
            muted = not self.muted
            if self.on_mic is None:
                log.warning("No microphone control is connected, so the microphone stays as it is")
                return
            try:
                self.on_mic(muted)
            except Exception:  # noqa: BLE001 - the menu must survive a listener that can't mute
                log.exception("Couldn't turn the microphone %s", "off" if muted else "on")
                return
            self.muted = muted
            self.update()

        # --- idle life ----------------------------------------------------------
        # Left alone, it looks around, yawns, stretches, gets bored, dozes off, hop-walks along the edge
        # and now and then goes to another corner. Lane 2's `idle_action` events say when; until they
        # arrive (idle_events_until), a timer of its own does (red/avatar/idle.py has the choices).

        def _load_traits(self) -> None:
            try:
                from .. import companions
                home = Path(self.state_file).parent.parent if self.state_file else None
                self.idle_switches = dict(companions.load(self.companion, home=home).idle)
            except Exception:  # noqa: BLE001 - no pack for this look: everything is allowed
                self.idle_switches = {}

        def allows(self, action: str) -> bool:
            return bool(self.idle_switches.get(idle.SWITCH.get(action, action), True))

        def _calm(self, now: float) -> bool:
            """Nothing is going on that an idle action would get in the way of."""
            look = self.look
            return (look.state == "idle" and not look.dragging and not look.falling and self.isVisible()
                    and not self.tucked
                    and not self.until and not (self.bubble_text and now < self.bubble_until)
                    and not (self.heard_text and now < self.heard_until))

        def cancel_idle(self) -> None:
            self.script = None
            self.idle_frame = None
            if self.walk is not None:
                self.walk = None
                self._save()

        def _on_idle_action(self, name: str) -> None:
            now = self.clock()
            self.idle_events_until = now + 900.0          # someone else is choosing: wait for them
            self.start_idle(name)

        def start_idle(self, name: str) -> bool:
            """Begin an idle action by name. False if it isn't allowed or now is not a calm moment."""
            now = self.clock()
            name = idle.EVENT_ALIASES.get(name, name)
            if self.quiet or name not in idle.SWITCH or not self.allows(name) or not self._calm(now):
                return False
            if self.script is not None or self.walk is not None:
                return False
            if name == "wander" and self.prefix not in ("peek", "top"):
                name = "corner"                           # in a corner it can't walk: it moves instead
            if name == "wander":
                area = self._area_for(self.x_center or 0)
                target = idle.walk_target(self.x_center, area.left(), area.right(), self.perch_size[0] / 2,
                                          self.rng)
                if target is None:
                    return False
                self.walk = idle.Walk(self.x_center, target, now)
            elif name == "corner":
                places = [s for s in SIDES if s != self.side and SIDES[s] in self.set_size]
                if not places:
                    return False
                self.place(self.rng.choice(places))
            elif name == "hum":
                self.turn_emotion = "happy"
                self.until["emotion"] = now + 3.5
            else:
                self.script = idle.script_for(name, now)
                if self.script is None:
                    return False
                if any(f and uncut(self.sprites, f"{self.prefix}_{f}") != f"{self.prefix}_{f}"
                       for f, _ in self.script.steps):
                    self.script = None                    # a hand would run off the picture: don't start it
                    return False
            self.idle_next = now + idle.next_gap(self.rng)
            self._speed(FAST if self.walk is not None else NORMAL)
            return True

        def _idle_life(self, now: float) -> None:
            if not self._calm(now):
                if self.script is not None or self.walk is not None:
                    self.cancel_idle()
                self.idle_frame = None
                return
            if self.walk is not None:
                self.x_center = self.walk.x_at(now)
                self.perch()
                self.idle_frame = self.walk.direction
                if self.walk.done(now):
                    self.walk = None
                    self.idle_frame = None
                    self._save()
                    self.animate("land")
            elif self.script is not None:
                finished, frame = self.script.at(now)
                self.idle_frame = frame
                if finished:
                    then, self.script, self.idle_frame = self.script.then, None, None
                    if then == "sleep":
                        self.look.state = "sleeping"
                        self.look.since = now
            else:
                self.idle_frame = None
                if now >= self.idle_next and now >= self.idle_events_until:
                    name = idle.choose(now - self.last_activity, self.rng, self.allows, self.side)
                    self.idle_next = now + idle.next_gap(self.rng)
                    if name:
                        self.start_idle(name)

        # --- the clock --------------------------------------------------------

        def _speed(self, interval: int) -> None:
            if self.timer.interval() != interval:
                self.timer.setInterval(interval)

        def tick(self) -> None:
            now = self.clock()
            look = self.look
            if self.tucked:                              # a bar: nothing to animate, only the mouse to watch
                if self.tuck_hover is not None and now - self.tuck_hover >= TUCK_HOVER_SECONDS:
                    self.untuck()
                    return
                self._speed(NORMAL)
                self.update()
                return
            for key in [k for k, end in self.until.items() if end <= now]:
                del self.until[key]
                if key == "emotion":
                    self.turn_emotion = None
            if look.state == "idle" and now - self.last_activity > SLEEP_AFTER_SECONDS and not look.dragging:
                look.state = "sleeping"
            look.mouth = self.meter.level() if look.state == "speaking" else 0.0
            if (self.pending_text and not self.said_this_turn and look.state == "speaking"
                    and self.meter.playing()):
                self._bubble(self.pending_text, now)     # no `said` came, but the voice is sounding
                self.pending_shown, self.pending_text = True, ""
            hovered = "hover" in self.until and look.state == "idle"
            look.emotion = None if hovered else self.turn_emotion

            self._finish_handover(now)                   # may switch the pictures, so before the frame
            if look.falling:
                self._fall(now)                          # may land, so before the frame is picked
            self._idle_life(now)
            look.action = (HOVER_LOOKS.get(self.hover_kind) if hovered else None) or self.idle_frame
            shown = Look(**vars(look))
            if "greeting" in self.until:
                shown.state, shown.since = "greeting", self.until["greeting"] - GREETING_SECONDS
            elif "notice" in self.until and look.state in ("listening", "idle", "sleeping"):
                shown.state = "notice"
            previous_frame = self.frame_name
            self.frame_name = uncut(self.sprites, frame_for_side(pick_frame(shown, now, self.has),
                                                                 SIDE_OF[self.prefix], self.has))
            self._blend_if_it_jumps(previous_frame, now)
            self.shown = shown

            busy = (look.dragging or look.falling or look.state in ("speaking", "greeting") or self.until
                    or self._typing(now) or self.animating(now) or self.walk is not None
                    or self.blend is not None
                    or self.handover is not None)
            self._speed(FAST if busy else SLOW if look.state == "sleeping" else NORMAL)
            self.update()

        def _blend_if_it_jumps(self, previous: str, now: float) -> None:
            """B-4: when the head moves more than JUMP_PX between two frames of the same set (falling asleep,
            a stretch), the old picture fades into the new one over BLEND_SECONDS instead of snapping."""
            old, new = self.sprites.frames.get(previous), self.sprites.frames.get(self.frame_name)
            if (not previous or previous == self.frame_name or old is None or new is None or old.set != new.set
                    or not old.marks.get("head") or not new.marks.get("head")):
                return
            dx = (old.marks["head"][0] - new.marks["head"][0]) * self.scale
            dy = (old.marks["head"][1] - new.marks["head"][1]) * self.scale
            if math.hypot(dx, dy) > JUMP_PX:
                self.blend = (previous, now)

        def _typed(self, now: float) -> int:
            """How many characters of the bubble are shown: the old pieces, then the new one typing in."""
            return self.reveal_from + int(max(0.0, now - self.bubble_started) * self.type_speed)

        def _typing(self, now: float) -> bool:
            return bool(self.bubble_text) and self._typed(now) < len(self.bubble_text)

        # --- changes made in the Perch app (size, place, who is on duty, idle switches) -------

        def _slow_checks(self) -> None:
            self._check_fullscreen()
            self._check_external()

        def _state_stamp(self) -> int:
            try:
                return Path(self.state_file).stat().st_mtime_ns if self.state_file else 0
            except OSError:
                return 0

        def _pack_stamp(self) -> int:
            """When this companion's own companion.toml (the app's edits) last changed."""
            if not self.state_file:
                return 0
            try:
                home = Path(self.state_file).parent.parent
                return (home / "companions" / self.companion / "companion.toml").stat().st_mtime_ns
            except OSError:
                return 0

        def _check_external(self) -> None:
            """The Perch app writes cache/companion.json and companions/<id>/companion.toml: follow them."""
            pack = self._pack_stamp()
            if pack != self._pack_seen:
                self._pack_seen = pack
                self._load_traits()
            stamp = self._state_stamp()
            if stamp == self._state_seen or self.look.dragging or self.look.falling:
                return
            self._state_seen = stamp
            try:
                saved = json.loads(Path(self.state_file).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return
            if not isinstance(saved, dict):
                return
            if saved.get("companion"):
                self._on_companion(str(saved["companion"]), slide=False)   # the app chose: at once
            if saved.get("size") in SIZES and saved["size"] != self.size_name:
                self.set_size_name(saved["size"])
            if saved.get("side") in SIDES and saved["side"] != self.side:
                self.cancel_idle()
                self.place(saved["side"])

        def _check_fullscreen(self) -> None:
            if self.look.dragging:
                return
            full = bool(self.check_fullscreen())
            if full and self.isVisible():
                self.hidden_for_fullscreen = True
                self.hide()
            elif not full and self.hidden_for_fullscreen:
                self.hidden_for_fullscreen = False
                self.show()

        # --- picking it up ----------------------------------------------------

        def press(self, pos: QPointF) -> None:
            self.press_at = QPointF(pos)

        def move(self, pos: QPointF) -> None:
            if self.press_at is None or self.tucked:
                return
            if not self.look.dragging:
                if (pos - self.press_at).manhattanLength() < DRAG_START:
                    return
                self._pick_up(pos)
            now = self.clock()
            last_pos, last_t = self.last_drag
            dt = max(1e-3, now - last_t)
            vx = (pos.x() - last_pos.x()) / dt
            self.swing_speed = max(-2500.0, min(2500.0, vx))
            self.last_drag = (QPointF(pos), now)
            self.drag_pos = QPointF(pos)
            self._place_dragged()

        def release(self, pos: QPointF) -> None:
            pressed, self.press_at = self.press_at, None
            if self.look.dragging:
                self.look.dragging = False
                self.look.falling = True
                self.fall_v = 0.0
                self.fall_y = self.geometry().top()
                area = self._area_for(pos.x())
                self.side = side_for(pos.x(), area.left(), area.right(), CORNER_SNAP, pos.y(), area.top())
                self.side_y = None
                if self.side in ("left", "right") and self.prefix in ("cornerL", "cornerR"):
                    # dropped on a side edge above the corner: it holds on there, at that height (B-2)
                    self.side_y = side_height(pos.y(), area.top(), area.bottom(), self.perch_size[1], CORNER_SNAP)
                self._sound(self.drop_clips, "drop")
                self._speed(FAST)
                if self.side in TOP_SIDES or self.side_y is not None:   # it grabs an edge: no falling
                    self.look.falling = False
                    self.x_center = pos.x()
                    self.until["notice"] = self.clock() + NOTICE_SECONDS
                    self.perch()
                    self._save()
                    self.animate("land")
                return
            if self.tucked:                              # a click on the bar brings it back (it opens nothing)
                if pressed is not None:
                    self.untuck()
                return
            if pressed is not None and not self.mic_rect.isEmpty():
                local = self.mapFromGlobal(pressed.toPoint())
                if self.mic_rect.contains(QPointF(local)):
                    self.click_mic()
                    return
            if pressed is not None and self.on_click:
                try:
                    self.on_click()
                except Exception:  # noqa: BLE001 - the window must survive a broken callback
                    log.exception("Companion click failed")

        def _pick_up(self, pos: QPointF) -> None:
            self.cancel_idle()
            self.look.dragging = True
            self.last_activity = self.clock()
            self.until.pop("hover", None)
            if self.look.state == "sleeping":
                self.look.state = "idle"
            self.turn_emotion = "happy" if random.random() < 0.25 else None      # sometimes it enjoys it
            self.last_drag = (QPointF(pos), self.clock())
            self.swing = 0.0
            self.animate("pop")
            self._sound(self.pickup_clips, "pickup")
            # Hold it by the top of the head: the grab point is above the head mark.
            body_head = self.mark_point("body_drag_1")
            self.grab_offset = QPointF(body_head.x(), body_head.y() - 0.16 * SIZES[self.size_name])
            self._speed(FAST)

        # While carried, the window holds everywhere the whole body can reach, swinging either way and
        # stretched by the pickup (carry_box), so hands and feet are never cut. The grab point (the top
        # of the head) sits at `hold` inside it, under the cursor.
        def _carry_box(self) -> tuple[float, float, float, float]:
            left, top, right, bottom = carry_box(self.body_w, self.body_h, self.grab_offset.x(), self.grab_offset.y())
            # The pickup's surprise lines reach (75 + 20) * unit from the head, above and to the sides.
            unit = SIZES[self.size_name] / 300.0
            head = self.mark_point("body_drag_1") - self.grab_offset
            reach = 100 * unit
            return (min(left, head.x() - reach), min(top, head.y() - reach), max(right, head.x() + reach), bottom)

        @property
        def hold(self) -> QPointF:
            left, top, _, _ = self._carry_box()
            return QPointF(CARRY_MARGIN - left, CARRY_MARGIN - top)

        def _place_dragged(self) -> None:
            hold = self.hold
            left, top, right, bottom = self._carry_box()
            self.setGeometry(round(self.drag_pos.x() - hold.x()), round(self.drag_pos.y() - hold.y()),
                             math.ceil(right - left) + 2 * CARRY_MARGIN, math.ceil(bottom - top) + 2 * CARRY_MARGIN)

        def _fall(self, now: float) -> None:
            dt = 1 / 30
            self.fall_v += GRAVITY * dt
            self.fall_y += self.fall_v * dt
            area = self._area_for(self.drag_pos.x())
            # Lands when the falling head reaches where the head is when peeking, so the switch from
            # the whole body to peeking happens with the head in the same place.
            grab_to_head = self.mark_point("body_drop").y() - self.grab_offset.y()
            head_y = self.fall_y + self.hold.y() + grab_to_head
            peek_head_y = area.bottom() + 1 - self.perch_size[1] + self.mark_point(f"{self.prefix}_idle").y()
            if head_y >= peek_head_y:
                self.look.falling = False
                self.x_center = self.drag_pos.x()
                self.until["notice"] = now + NOTICE_SECONDS
                self.perch()
                self._save()
                self.animate("land")
                return
            g = self.geometry()
            self.setGeometry(g.left(), round(self.fall_y), g.width(), g.height())

        def _react(self, kind: str, every: float = 0.0, quiet: bool | None = None) -> bool:
            """A sound of the companion's own pack (companion.toml `sounds`, red/sounds.py) for `kind`
            (pickup, drop, hover, poke, dizzy...). False when there is none, so the caller can fall
            back. At most one reaction a second (`sounds.MIN_GAP`), never over Milo's voice, and none
            in quiet mode (`quiet` overrides the window's own flag)."""
            try:
                from .. import companions, sounds
                now = self.clock()
                last = self.__dict__.setdefault("_react_at", {})
                if every and now - last.get(kind, -1e9) < every:
                    return True                                   # too soon: say nothing, not the old clip
                if self.quiet if quiet is None else quiet:
                    return True                                   # quiet mode: no sounds
                if now - last.get("*", -1e9) < sounds.MIN_GAP:
                    return True                                   # one reaction a second at most
                if self.meter.level() != 0.0 or sounds.red_speaking():
                    return True                                   # never over Milo's own voice
                home = Path(self.state_file).parent.parent if self.state_file else None
                path = sounds.pick(companions.load(self.companion, home=home).sounds, kind, home=home,
                                   avoid=self.__dict__.get("_react_last"))
                if path is None:
                    return False
                last[kind] = last["*"] = now
                self._react_last = path
                sounds.play(path)
                return True
            except Exception:  # noqa: BLE001 - sounds are a nicety
                log.debug("Reaction sound failed", exc_info=True)
                return False

        def react(self, kind: str, *, quiet: bool | None = None) -> bool:
            """The one call the motion code makes for a funny reaction: "poke", "drag_fast", "dizzy",
            "pout", "sneeze", "hiccup", "climb", "zip" (or any kind in `sounds.KINDS`). True when a
            sound played or was held back on purpose (too soon, quiet, Milo is talking); False when
            this companion's pack has no sound of that kind. Never raises."""
            from .. import sounds
            if kind not in sounds.KINDS:
                return False
            return self._react(kind, quiet=quiet)

        def _sound(self, clips: list[Path], kind: str | None = None) -> None:
            if kind and self._react(kind):
                return
            existing = [p for p in clips if p.exists()]
            if existing and self.meter.level() == 0.0:          # never over Milo's own voice
                play_clip(random.choice(existing))

        # --- Qt events --------------------------------------------------------

        def mousePressEvent(self, event):  # noqa: N802
            if event.button() == Qt.MouseButton.LeftButton:
                self.press(event.globalPosition())

        def mouseMoveEvent(self, event):  # noqa: N802
            self.move(event.globalPosition())

        def mouseReleaseEvent(self, event):  # noqa: N802
            if event.button() == Qt.MouseButton.LeftButton:
                self.release(event.globalPosition())

        def leaveEvent(self, event):  # noqa: N802
            if self.tucked:
                self.tuck_hover = None
                self.update()

        def enterEvent(self, event):  # noqa: N802
            now = self.clock()
            if self.tucked:                              # the bar: it comes back once the mouse rests on it
                self.tuck_hover = now
                self._speed(FAST)
                self.update()
                return
            if self.look.dragging or self.look.falling:
                return
            self.cancel_idle()
            # Hovering never makes a sound (B3): a wave, a smile, a curious look or a shy one.
            if self.look.state == "sleeping":
                self.look.state = "idle"
                self.until["notice"] = now + NOTICE_SECONDS
                self.animate("jolt")                      # woken by the mouse: startled, silently
            elif self.look.state == "idle":
                if "hover" not in self.until:             # a new hover, not the mouse coming back at once
                    self.hover_kind = hover_look(self.rng, self.hover_kind)
                    if self.hover_kind == "wave":
                        self.until["greeting"] = now + GREETING_SECONDS
                    if self.hover_kind in ("wave", "smile") and self.anim_age("hop", now, 1.5) is None:
                        self.animate("hop")              # a little hop toward you, a heart floating off
                self.until["hover"] = now + HOVER_SECONDS
            self.last_activity = now
            self.tick()

        def contextMenuEvent(self, event):  # noqa: N802
            self.show_menu()

        def show_menu(self):
            """A right-click on the companion: the menu beside it. One already open stays open and is only
            moved back beside the companion (it may have walked off): closing and making it again, or
            activating it again, can make Qt shut the popup (2026-12-09)."""
            menus = [d for d in self.live_dialogs() if type(d).__name__ == "MenuCard"]
            if not menus:
                return self.open_menu()
            menus[-1].place_near(self.geometry(), self._area_for(self.x_center or 0))   # no show, no activate
            return menus[-1]

        def _right_click_outside_menu(self, where) -> bool:
            """A right-click outside the open menu (MenuCard.on_right_click_outside). The open menu gets
            every press in Red's windows, so a right-click on the companion lands here, not in
            contextMenuEvent: on the companion it shows the menu (True). Windows only gives the companion's
            window a press on the character's own pixels (a layered window), so a press inside its
            rectangle is on the character."""
            if not (self.isVisible() and self.geometry().contains(where)):
                return False
            self.show_menu()
            return True

        MENU_GROUPS = ("Talk", "Do", "Place", "State", "Milo")

        def live_dialogs(self) -> list:
            """The cards still on screen. A card closes itself on a click outside (a Popup) or on Escape,
            and WA_DeleteOnClose then deletes its C++ object a moment later: asking a deleted card
            `isVisible()` raises, so every open after the first one failed (the right-click menu did
            nothing the second time, 2026-12-08)."""
            alive = []
            for card in getattr(self, "dialogs", []):
                try:
                    if card.isVisible():
                        alive.append(card)
                except RuntimeError:                  # the card was deleted after it closed
                    continue
            return alive

        def open_menu(self):
            """The right-click menu: grouped tiles next to the companion (dialogs.MenuCard), made from
            the same actions as `build_menu`."""
            self.dialogs = self.live_dialogs()
            for old in self.dialogs:
                if type(old).__name__ == "MenuCard":
                    old.close()
            card = dialogs.menu_card(self.build_menu(), accent=self.sprites.accent, titles=self.MENU_GROUPS)
            card.on_right_click_outside = self._right_click_outside_menu
            self.dialogs.append(card)
            card.show_near(self.geometry(), self._area_for(self.x_center or 0))
            return card

        def build_menu(self):
            """The right-click menu, like Desktop Mate's: talk, reminders and tasks, music, where it sits,
            who it is, how big, asleep or quiet, the microphone, settings, hide and quit."""
            menu = QMenu()
            have = self.actions is not None
            menu.addAction("Talk to me" if not self.convo else "Zip it (stop listening)",
                           self.click_mic).setEnabled(self.on_conversation is not None)
            menu.addAction("Talk", self.talk).setEnabled(have and self.actions.can_talk)
            if self.on_click:
                menu.addAction("Open chat", self.on_click)
            menu.addSeparator()
            menu.addAction("Set a reminder…", self.open_reminder).setEnabled(have)
            menu.addAction("Add a task…", self.open_task).setEnabled(have)
            menu.addAction("To-do list…", self.open_todo).setEnabled(have)
            menu.addAction("Play music", self.play_music).setEnabled(have and self.actions.can_play_music)
            menu.addSeparator()
            move = menu.addMenu("Move")
            for side, label in (("left", "Bottom-left corner"), ("edge", "Bottom edge"),
                                ("right", "Bottom-right corner"), ("top", "Top edge (hanging)"),
                                ("top-left", "Top-left corner (hanging)"),
                                ("top-right", "Top-right corner (hanging)")):
                action = move.addAction(label, functools.partial(self.place, side))
                action.setCheckable(True)
                action.setChecked(side == self.side)
                action.setEnabled(SIDES[side] in self.set_size)
            if self.models_dir is not None:
                switch = menu.addMenu("Switch companion")
                for cid, name in available_companions(self.models_dir).items():
                    action = switch.addAction(name, functools.partial(self.choose_companion, cid))
                    action.setCheckable(True)
                    action.setChecked(cid == self.companion)
            size = menu.addMenu("Size")
            for name in SIZES:
                action = size.addAction(name.capitalize(), functools.partial(self.set_size_name, name))
                action.setCheckable(True)
                action.setChecked(name == self.size_name)
            menu.addSeparator()
            asleep = self.look.state == "sleeping"
            menu.addAction("Wake up" if asleep else "Sleep", self.wake if asleep else self.sleep_now)
            quiet = menu.addAction("Quiet mode", self.toggle_quiet)
            quiet.setCheckable(True)
            quiet.setChecked(self.quiet)
            menu.addAction("Microphone on" if self.muted else "Microphone off", self.toggle_mic)
            menu.addSeparator()
            menu.addAction("Settings…", self.open_settings).setEnabled(self.on_settings is not None)
            menu.addAction("Tuck away", self.tuck_away)
            menu.addAction("Hide", self.hide)
            menu.addAction("Quit Perch", self.quit_red)
            return menu

        # --- what the menu does ---------------------------------------------------

        def show_note(self, text: str, seconds: float = 4.5) -> None:
            """A short line from the companion itself (not spoken): shown, then it fades."""
            if self.tucked:
                self.untuck()                            # something to say: it comes out of its bar
            now = self.clock()
            self.pieces = []
            self.bubble_text = self._first_line(text)
            self.bubble_started, self.reveal_from, self.type_speed = now, 0, TYPE_SPEED
            self.bubble_until = now + seconds
            self.last_activity = now
            self._speed(FAST)
            self.tick()

        def talk(self) -> None:
            if self.actions is not None:
                self.actions.talk()

        def play_music(self) -> None:
            line = self.actions.play_music() if self.actions is not None else None
            if line:
                self.show_note(line)

        def _open_dialog(self, dialog) -> None:
            self.dialogs = self.live_dialogs()
            self.dialogs.append(dialog)
            dialog.on_done = self._dialog_done(dialog.on_done)
            dialog.show_near(self.geometry(), self._area_for(self.x_center or 0))

        def _dialog_done(self, inner):
            def done(text: str) -> None:
                self.show_note(text)
                if inner is not None:
                    inner(text)
            return done

        def open_reminder(self) -> None:
            if self.actions is not None:
                self._open_dialog(dialogs.reminder_dialog(self.actions, accent=self.sprites.accent))

        def open_task(self) -> None:
            if self.actions is not None:
                self._open_dialog(dialogs.task_dialog(self.actions, accent=self.sprites.accent))

        def open_todo(self) -> None:
            if self.actions is not None:
                self._open_dialog(dialogs.todo_dialog(self.actions, accent=self.sprites.accent))

        def choose_companion(self, companion: str) -> None:
            """From the menu: the host switches the companion everywhere (voice, persona, look); on its
            own, only the look changes."""
            if companion == self.companion:
                return
            if self.on_switch is not None:
                try:
                    self.on_switch(companion)
                    return
                except Exception:  # noqa: BLE001 - fall back to changing only the look
                    log.exception("Couldn't switch the companion everywhere")
            self.switch(companion)

        def _on_companion(self, companion: str, slide: bool = True) -> None:
            """The companion event (a voice command, "Hey Asha", the menu): follow it. On screen, the
            one there slides off and the named one slides in waving (plan 1b); hidden, while it's
            being carried, or with `slide` off (the app's own setting), the look just changes."""
            if (companion and companion != self.companion and self.models_dir is not None
                    and companion in available_companions(self.models_dir)):
                if slide and self.isVisible() and not self.tucked and not (self.look.dragging or self.look.falling):
                    self.hand_over(companion)
                else:
                    self.handover = None
                    self.switch(companion)

        # --- coming out and handing over (plan 1b, B4) ------------------------------

        def come_out(self) -> None:
            """Hidden, and called ("Hey Milo", the hotkey, Milo talking): it slides out from its edge
            and waves, on screen in SLIDE_IN_SECONDS."""
            now = self.clock()
            if self.hidden_for_fullscreen:
                return
            if self.tucked:
                self.untuck()
                return
            self.anims.pop("slide_out", None)
            if not self.isVisible():
                self.perch()
                self.show()
            self.animate("slide_in")
            self.until["greeting"] = now + GREETING_SECONDS
            self._speed(FAST)

        def hand_over(self, companion: str) -> None:
            """Another companion was named: this one waves and slides off, then the other slides in."""
            now = self.clock()
            if self.handover is None:
                self.animate("slide_out")
                self.until["greeting"] = now + GREETING_SECONDS     # a wave goodbye as it goes
                self.handover = (companion, now + SLIDE_OUT_SECONDS)
            else:
                self.handover = (companion, self.handover[1])       # named again: the newest wins
            self._speed(FAST)
            self.tick()

        def _finish_handover(self, now: float) -> None:
            if self.handover is None or now < self.handover[1]:
                return
            companion, self.handover = self.handover[0], None
            self.anims.pop("slide_out", None)
            if companion != self.companion:
                self.switch(companion)
            self.come_out()

        def slide_offset(self, now: float, h: float) -> float:
            """How far the picture is still behind the screen's edge, in pixels (0 = all the way out)."""
            age = self.anim_age("slide_out", now, SLIDE_OUT_SECONDS + 1.0)
            if age is not None and self.handover is not None:
                t = min(1.0, age / SLIDE_OUT_SECONDS)
                return h * t * t                                      # eases in: off it goes
            age = self.anim_age("slide_in", now, SLIDE_IN_SECONDS)
            if age is not None:
                t = min(1.0, age / SLIDE_IN_SECONDS)
                return h * (1 - t) ** 3                               # eases out: settles on the edge
            return 0.0

        def out_at(self) -> float | None:
            """When the last slide-in is (or was) all the way out, on the window's clock."""
            start = self.anims.get("slide_in")
            return None if start is None else start + SLIDE_IN_SECONDS

        def set_size_name(self, name: str) -> None:
            if name not in SIZES or name == self.size_name:
                return
            self.size_name = name
            self.load(self.sprites)
            self.perch()
            self._save()
            self.animate("land")
            self.tick()

        def sleep_now(self) -> None:
            self.cancel_idle()
            self.look.state = "sleeping"
            self.look.since = self.clock()
            self.bubble_until = 0
            self.tick()

        def wake(self) -> None:
            now = self.clock()
            self.look.state = "idle"
            self.last_activity = now
            self.until["notice"] = now + NOTICE_SECONDS
            self.animate("jolt")
            self.tick()

        def toggle_quiet(self) -> None:
            """Quiet mode: no idle actions and no unasked words (the host stops its idle life)."""
            self.quiet = not self.quiet
            self.cancel_idle()
            if self.on_quiet is not None:
                try:
                    self.on_quiet(self.quiet)
                except Exception:  # noqa: BLE001
                    log.exception("Couldn't switch quiet mode")

        def summon(self) -> None:
            """The summon/hide hotkey: hidden, it appears and waves; showing, it goes away."""
            now = self.clock()
            if self.tucked:
                self.untuck()                            # the hotkey calls it back from its bar
                return
            if self.isVisible() and not self.hidden_for_fullscreen:
                self.cancel_idle()
                self.hide()
                return
            if self.check_fullscreen():
                return                                   # a game or a video: not now
            self.hidden_for_fullscreen = False
            self.look.state = "idle"
            self.look.since = now
            self.last_activity = now
            self.come_out()
            self._react("happy")                          # it is glad to be called
            self._speed(FAST)
            self.tick()

        def open_settings(self) -> None:
            if self.on_settings is not None:
                self.on_settings()

        def quit_red(self) -> None:
            if self.on_quit is not None:
                self.on_quit()
            else:
                QGuiApplication.instance().quit()

        def switch(self, companion: str) -> None:
            try:
                sprites = load_sprites(companion_folder(self.models_dir, companion))
            except (OSError, ValueError, KeyError) as e:
                log.warning("Couldn't switch to %s: %s", companion, e)
                return
            self.companion = companion
            self.cancel_idle()
            self._load_traits()
            self.load(sprites)
            self.perch()
            self._save()
            self.set_clips(self._clips_for(companion, None))
            self.until["notice"] = self.clock() + NOTICE_SECONDS

        def _clips_for(self, companion: str, default_voice: str | None) -> tuple[list[Path], list[Path], str]:
            voice = self.sprites.voice or default_voice or getattr(self, "default_voice", None) or "af_heart"
            self.default_voice = default_voice or getattr(self, "default_voice", None)
            folder = self.sprites.folder
            return clip_paths(folder, voice, "pickup"), clip_paths(folder, voice, "drop"), voice

        def set_clips(self, clips) -> None:
            self.pickup_clips, self.drop_clips = list(clips[0]), list(clips[1])

        # --- drawing ----------------------------------------------------------

        def paintEvent(self, event):  # noqa: N802
            now = self.clock()
            pm = self.pixmaps.get(self.frame_name) or self.pixmaps["peek_idle"]
            if self.tucked:
                self._paint_tucked()
                return
            dpr = pm.devicePixelRatio()
            w, h = pm.width() / dpr, pm.height() / dpr
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            if self.look.dragging or self.look.falling:
                self._paint_dangling(p, pm, w, h, now)
                p.end()
                return
            if self.on_side_edge:                        # mid-screen, the cut at the picture's bottom fades out
                pm = self._faded(pm)
            unit = SIZES[self.size_name] / 300.0
            inward = 1.0 if self.hanging else -1.0       # toward the middle of the screen
            left = self.sprite_left(w)
            top = self.sprite_top(h)
            asleep = self.look.state == "sleeping"
            breath = (0.014 if asleep else 0.007) * math.sin(now * 2 * math.pi / (5.0 if asleep else 3.6))
            sx, sy, dx, dy = 1.0, 1.0 + breath, 0.0, 0.0
            age = self.anim_age("land", now, 0.6)
            if age is not None:                          # squash on the edge, then spring back
                squash = 0.14 * math.exp(-age * 9) * math.cos(age * 22)
                sx, sy = sx * (1 + squash * 0.6), sy * (1 - squash)
            age = self.anim_age("hop", now, 0.38)
            if age is not None:                          # a little hop toward you
                dy += inward * 12 * unit * math.sin(math.pi * age / 0.38)
                sy *= 1 + 0.04 * math.sin(math.pi * age / 0.38)
            age = self.anim_age("jolt", now, 0.5)
            if age is not None:                          # startled awake
                dx += 5 * unit * math.sin(age * 70) * math.exp(-age * 7)
            if self.walk is not None:                    # hop-walking along the edge
                dy += inward * idle.HOP_HEIGHT * unit * self.walk.hop_at(now)
            dy -= inward * self.slide_offset(now, h)     # sliding out from (or off behind) its edge
            edge_y = 0.0 if self.hanging else self.height()   # it stretches and squashes from the edge
            p.save()
            p.translate(left + w / 2 + dx, edge_y + dy)
            p.scale(sx, sy)
            fade = 1.0
            if self.blend is not None:                    # the old picture fades out as the new one fades in
                old_name, since = self.blend
                t = (now - since) / BLEND_SECONDS
                old_pm = self.pixmaps.get(old_name)
                if 0.0 <= t < 1.0 and old_pm is not None:
                    p.setOpacity(1.0 - t)
                    ow, oh = old_pm.width() / dpr, old_pm.height() / dpr
                    p.drawPixmap(QPointF(-ow / 2, 0.0 if self.hanging else -oh), old_pm)
                    fade = t
                else:
                    self.blend = None
            p.setOpacity(fade)
            p.drawPixmap(QPointF(-w / 2, 0.0 if self.hanging else -h), pm)
            p.restore()
            head = self.mark_point(self.frame_name) + QPointF(left + dx, top + dy)
            if self.zipped and not self.muted:
                # the zip rides on the same transform as the picture (scale from the edge, hop, slide)
                step = mouth_offset(self.prefix, self.frame_name)
                if step is not None:
                    size = SIZES[self.size_name]
                    at = self.mark_point(self.frame_name)
                    mouth = QPointF(at.x() + step[0] * size, at.y() + step[1] * size)
                    self._paint_zip(p, self._on_picture(mouth, w, h, left, edge_y, sx, sy, dx, dy), unit, sx)
            mark = mark_for(self.shown) if hasattr(self, "shown") else None
            if mark:
                self._paint_mark(p, mark, head, now)
            age = self.anim_age("hop", now, 1.1)
            if age is not None:
                self._paint_heart(p, head, age, unit)
            self._paint_bubbles(p, head, now)
            self._paint_mic_badge(p, QRectF(left + dx, top + dy, w, h), unit)
            p.end()

        def _faded(self, pm):
            """The picture with its bottom quarter fading to nothing, for a companion holding a side edge
            high up: the pictures are cut at the chest because the screen's bottom edge cuts them, and
            there is no bottom edge there. Kept per picture."""
            cache = self.__dict__.setdefault("_fade_cache", {})
            key = pm.cacheKey()
            if key not in cache:
                image = pm.toImage().convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
                painter = QPainter(image)
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
                fade = QLinearGradient(0, image.height() * FADE_FROM, 0, image.height())
                fade.setColorAt(0.0, QColor(0, 0, 0, 255))
                fade.setColorAt(1.0, QColor(0, 0, 0, 0))
                painter.fillRect(image.rect(), fade)
                painter.end()
                out = QPixmap.fromImage(image)
                out.setDevicePixelRatio(pm.devicePixelRatio())
                cache[key] = out
            return cache[key]

        def _on_picture(self, point: QPointF, w: float, h: float, left: float, edge_y: float,
                        sx: float, sy: float, dx: float, dy: float) -> QPointF:
            """Where a spot of the picture (display pixels from its top left) lands in the window once
            paintEvent has moved and scaled the picture: the same translate/scale about the edge."""
            return QPointF(left + w / 2 + dx + sx * (point.x() - w / 2),
                           edge_y + dy + sy * (point.y() - (0.0 if self.hanging else h)))

        def _paint_heart(self, p, head: QPointF, age: float, unit: float) -> None:
            """A small heart that floats off the head and fades (on hover)."""
            t = age / 1.1
            away = -1.0 if not self.hanging else 1.0
            x = head.x() - 30 * unit + 8 * unit * math.sin(t * 6)
            y = head.y() + away * (60 + 45 * t) * unit
            font = QFont("Segoe UI Symbol", max(8, round((14 + 6 * t) * unit)))
            p.setFont(font)
            p.setPen(QColor(230, 80, 130, int(255 * (1 - t))))
            p.drawText(QPointF(x, y), "♥")

        def _paint_dangling(self, p, pm, w, h, now) -> None:
            # A pendulum: the body leans against the way you move it, then settles.
            target = -self.swing_speed / 2500.0 * (MAX_SWING - 3.0)
            self.swing += (target - self.swing) * 0.25
            self.swing = max(3.0 - MAX_SWING, min(MAX_SWING - 3.0, self.swing))
            self.swing_speed *= 0.85
            wobble = 3.0 * math.sin(now * 7.0) if self.look.dragging else 0.0
            p.translate(self.hold)
            p.rotate(self.swing + wobble)
            age = self.anim_age("pop", now, 0.8)
            if age is not None:                          # picked up: a springy stretch from your hand
                stretch = 0.16 * math.exp(-age * 7) * math.cos(age * 18)
                p.scale(1 - stretch * 0.5, 1 + stretch)
            p.drawPixmap(QPointF(-self.grab_offset.x(), -self.grab_offset.y()), pm)
            age = self.anim_age("pop", now, 0.5)
            if age is not None:                          # surprise lines around the head
                unit = SIZES[self.size_name] / 300.0
                head = self.mark_point("body_drag_1") - self.grab_offset
                p.setPen(QPen(QColor(40, 40, 50, int(230 * (1 - age / 0.5))), 2.5 * unit))
                for angle in (-150, -115, -65, -30):
                    a = math.radians(angle)
                    r1, r2 = (55 + 30 * age) * unit, (75 + 40 * age) * unit
                    p.drawLine(QPointF(head.x() + r1 * math.cos(a), head.y() + r1 * math.sin(a)),
                               QPointF(head.x() + r2 * math.cos(a), head.y() + r2 * math.sin(a)))

        def _paint_mark(self, p, mark: str, head: QPointF, now: float) -> None:
            unit = SIZES[self.size_name] / 300.0
            # Upside down the head's top points at the floor, so the marks go below it.
            down = -1.0 if self.hanging else 1.0
            past_hair = 92 if self.hanging else 70      # hanging hair falls past the head
            top = QPointF(head.x() + down * 34 * unit, head.y() - down * past_hair * unit)
            bob = 3 * unit * math.sin(now * 3.0)
            ink = QColor("#2b2b33")
            font = QFont("Segoe UI", max(9, round(20 * unit)))
            font.setBold(True)
            p.setFont(font)
            if mark == "zzz":
                for i, size in enumerate((14, 19, 25)):
                    t = (now * 0.5 + i * 0.33) % 1.0
                    f = QFont(font)
                    f.setPointSizeF(size * unit)
                    p.setFont(f)
                    p.setPen(QColor(60, 80, 150, int(255 * min(1.0, 1.4 * (1 - t)))))
                    p.drawText(QPointF(top.x() + i * 12 * unit, top.y() + 20 * unit - t * 30 * unit), "z")
            elif mark in ("exclaim", "question"):
                p.setPen(QPen(QColor("#e5484d") if mark == "exclaim" else ink))
                p.drawText(QPointF(top.x(), top.y() + bob), "!" if mark == "exclaim" else "?")
            elif mark == "dots":
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(ink)
                for i in range(3):
                    lift = 3 * unit * math.sin(now * 6 - i * 0.8)
                    p.drawEllipse(QPointF(top.x() + i * 9 * unit, top.y() + lift), 3 * unit, 3 * unit)
            elif mark == "note":
                p.setPen(QColor("#e0609a"))
                p.drawText(QPointF(top.x(), top.y() + bob), "♪")
            elif mark == "anger":
                pen = QPen(QColor("#e5484d"), 3.5 * unit)
                p.setPen(pen)
                c = QPointF(top.x() + 6 * unit, top.y() - 8 * unit)
                r = 9 * unit
                for dx, dy, start in ((-1, -1, 270), (1, -1, 180), (1, 1, 90), (-1, 1, 0)):
                    rect = QRectF(c.x() + dx * r - r, c.y() + dy * r - r, 2 * r, 2 * r)
                    p.drawArc(rect, start * 16, 90 * 16)
            elif mark in ("tear", "sweat"):
                # The head mark is the base of the skull: the eyes are about 7 cm above it.
                fall = ((now * 0.8) % 1.0) * 10 * unit if mark == "tear" else 0.0
                x = head.x() + down * (11 if mark == "tear" else 27) * unit
                y = head.y() - down * (19 if mark == "tear" else 44) * unit + fall
                path = QPainterPath()
                path.moveTo(x, y - 9 * unit)
                path.cubicTo(x + 7 * unit, y, x + 5 * unit, y + 7 * unit, x, y + 7 * unit)
                path.cubicTo(x - 5 * unit, y + 7 * unit, x - 7 * unit, y, x, y - 9 * unit)
                p.setPen(QPen(QColor(60, 120, 200), 1.2))
                p.setBrush(QColor(140, 195, 250, 220))
                p.drawPath(path)

        def _paint_bubbles(self, p, head: QPointF, now: float) -> None:
            """Milo's words nearest the head, and above them (below, hanging) what the user said."""
            reach = 0.27 * SIZES[self.size_name]          # how far from the head the first bubble starts
            if self.bubble_text and now < self.bubble_until:
                shown = self.bubble_text[: max(0, self._typed(now))]
                if shown:
                    reach += self._paint_bubble(p, head, now, shown, reach) + 8
            if now < self.not_for_me_until:          # newer than any "you: ..." (a let-go line is never heard)
                self.not_for_me_at = (self._paint_not_for_me(p, head, reach), QPointF(head))
            elif self.heard_text and now < self.heard_until:
                self._paint_heard(p, head, now, reach)

        def _paint_heard(self, p, head: QPointF, now: float, reach: float) -> None:
            """"you: ..." in grey italic, in a small quiet bubble: what Milo heard, not what Milo says."""
            font = QFont("Segoe UI", 9)
            font.setItalic(True)
            p.setFont(font)
            line = f"you: {self.heard_text}"
            inner = BUBBLE_WIDTH - 40
            full = QFontMetricsF(font).boundingRect(QRectF(0, 0, inner, 1000), Qt.TextFlag.TextWordWrap, line)
            height = min(full.height(), 2 * QFontMetricsF(font).lineSpacing() + 1) + 12
            width = min(inner, max(40.0, full.width())) + 22
            fade = 1.0 if self.heard_until == float("inf") else max(0.0, min(1.0, self.heard_until - now))
            fade = min(fade, min(1.0, (now - self.heard_at) * 6))        # and it fades in
            x = min(max(head.x() - width / 2, 4.0), self.width() - width - 4)
            if self.hanging:
                y = min(self.height() - height - 4.0, head.y() + reach)
            else:
                y = max(4.0, head.y() - reach - height)
            rect = QRectF(x, y, width, height)
            path = QPainterPath()
            path.addRoundedRect(rect, 9, 9)
            p.setOpacity(fade)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(236, 238, 242, 215))
            p.drawPath(path)
            p.setPen(QColor(USER_INK))
            p.drawText(rect.adjusted(11, 6, -11, -6), Qt.TextFlag.TextWordWrap, line)
            p.setOpacity(1.0)

        def _paint_mic_badge(self, p, sprite: QRectF, unit: float) -> None:
            """The mic button, on the outer top corner of the picture. Click it to talk (conversation mode),
            click again to zip Milo's mouth. Dark with a mic when idle, a pulsing red ring while listening,
            a zip line when zipped, three dots while another app has the microphone, crossed when off."""
            r = max(10.0, 15 * unit)
            spot = self._badge_spot(r)
            if spot is not None:                          # against the body, at the shoulder
                c = QPointF(min(max(sprite.left() + spot.x(), r + 2), self.width() - r - 2), sprite.top() + spot.y())
            else:
                toward_left = self.prefix not in ("cornerL", "topL")     # away from the screen's side
                c = QPointF(sprite.left() + r + 6 if toward_left else sprite.right() - r - 6,
                            sprite.bottom() - r - 6 if self.hanging else sprite.top() + r + 6)
            self.mic_rect = QRectF(c.x() - r * 1.15, c.y() - r * 1.15, r * 2.3, r * 2.3)
            p.save()
            p.setPen(Qt.PenStyle.NoPen)
            if self.convo and not self.muted:
                pulse = 0.5 + 0.5 * math.sin(self.clock() * 4.0)
                p.setBrush(QColor(229, 72, 77, int(60 + 60 * pulse)))
                p.drawEllipse(c, r * (1.25 + 0.2 * pulse), r * (1.25 + 0.2 * pulse))
                p.setBrush(QColor(229, 72, 77, 235))
            elif self.zipped or self.paused or self.muted:
                p.setBrush(QColor(90, 92, 100, 225))
            else:
                p.setBrush(QColor(38, 40, 48, 205))
            p.drawEllipse(c, r, r)
            ink = QPen(QColor(245, 245, 248), max(1.3, r * 0.13))
            ink.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(ink)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(c.x() - r * 0.2, c.y() - r * 0.58, r * 0.4, r * 0.7), r * 0.2, r * 0.2)
            p.drawArc(QRectF(c.x() - r * 0.40, c.y() - r * 0.38, r * 0.8, r * 0.68), 180 * 16, 180 * 16)
            p.drawLine(QPointF(c.x(), c.y() + r * 0.3), QPointF(c.x(), c.y() + r * 0.55))
            if self.muted:
                p.setPen(QPen(QColor("#e5484d"), max(1.8, r * 0.17), Qt.PenStyle.SolidLine,
                              Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(c.x() - r * 0.62, c.y() - r * 0.62), QPointF(c.x() + r * 0.62, c.y() + r * 0.62))
            elif self.zipped:       # a zip across the mic: a line with teeth
                p.setPen(QPen(QColor(245, 245, 248), max(1.2, r * 0.12)))
                for i in range(-3, 4):
                    x = c.x() + i * r * 0.22
                    d = r * 0.09 * (1 if i % 2 else -1)
                    p.drawLine(QPointF(x, c.y() - d), QPointF(x, c.y() + d))
                p.drawLine(QPointF(c.x() - r * 0.66, c.y()), QPointF(c.x() + r * 0.66, c.y()))
            elif self.paused:       # three dots: paused, another app is listening
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(245, 245, 248))
                for i in (-1, 0, 1):
                    p.drawEllipse(QPointF(c.x() + i * r * 0.34, c.y() + r * 0.72), r * 0.09, r * 0.09)
            p.restore()

        def _badge_spot(self, r: float) -> QPointF | None:
            """Where the mic button goes in the picture (display pixels): just outside the body at
            shoulder height, on the side away from the screen's edge, touching it (B3). Measured once
            per frame set on its idle frame, so the button stays put while the arms move."""
            prefix = self.prefix
            if prefix not in self.badge_spots:
                spot = None
                frame = self.sprites.frames.get(f"{prefix}_idle")
                if frame is not None:
                    ppm = self.sprites.px_per_metre
                    down = -1.0 if self.hanging else 1.0              # toward the feet in the picture
                    hx, hy = frame.marks.get("head", [0, 0])
                    neck = frame.marks.get("neck", [hx, hy + down * 0.07 * ppm])
                    h = self.sprites.sizes.get(prefix, (0, 1))[1]
                    row = min(max(neck[1] + down * 0.10 * ppm, 0.0), h - 1.0)
                    left = prefix not in ("cornerL", "topL")          # away from the screen's side
                    try:
                        edge = body_edge(frame.path, row, 0.03 * ppm, left)
                    except Exception:  # noqa: BLE001 - no numpy or a bad picture: the old corner spot
                        log.debug("Couldn't measure the body for the mic button", exc_info=True)
                        edge = None
                    if edge is not None:
                        spot = (edge * self.scale + (-0.75 if left else 0.75) * r, row * self.scale)
                self.badge_spots[prefix] = spot
            spot = self.badge_spots[prefix]
            return None if spot is None else QPointF(*spot)

        def _paint_zip(self, p, c: QPointF, unit: float, sx: float = 1.0) -> None:
            """A zipped mouth: a little zip across the companion's own mouth (`c`, already on the
            transformed picture), in the companion's accent colour, with its pull tab."""
            size = SIZES[self.size_name]
            half, tooth = 0.028 * size * sx, max(1.5, 0.004 * size)   # covers the whole mouth, corners included
            accent = QColor(self.sprites.accent)
            if not accent.isValid():
                accent = QColor(DEFAULT_ACCENT)
            p.save()
            p.setPen(QPen(QColor(250, 250, 252, 230), max(3.0, 4.2 * unit), Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(c.x() - half, c.y()), QPointF(c.x() + half, c.y()))       # a light rim
            p.setPen(QPen(accent, max(1.6, 2.2 * unit), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(c.x() - half, c.y()), QPointF(c.x() + half, c.y()))
            p.setPen(QPen(accent.darker(150), max(1.0, 1.3 * unit)))
            steps = 7
            for i in range(steps + 1):                   # the teeth
                x = c.x() - half + 2 * half * i / steps
                p.drawLine(QPointF(x, c.y() - tooth), QPointF(x, c.y() + tooth))
            hang = 5 * tooth                             # the pull tab hangs toward the feet
            tab = QRectF(c.x() + half - 1.5 * tooth, c.y() - tooth * 0.5 - hang if self.hanging else c.y() + tooth * 0.5,
                         3 * tooth, hang)
            p.setBrush(accent.lighter(130))
            p.setPen(QPen(accent.darker(150), max(1.0, 1.3 * unit)))
            p.drawRoundedRect(tab, tooth, tooth)
            p.restore()

        def _paint_not_for_me(self, p, head: QPointF, reach: float) -> QRectF:
            """'not for me?' in grey, a small tag in the bubbles' place (above the head, below it when
            hanging, never over the face), for 3 s after a sentence Milo let go. Returns where it went."""
            font = QFont("Segoe UI", 9)
            font.setItalic(True)
            p.save()
            p.setFont(font)
            width, height = 82.0, 22.0
            x = min(max(head.x() - width / 2, 4.0), self.width() - width - 4)
            if self.hanging:
                y = min(self.height() - height - 4.0, head.y() + reach)
            else:
                y = max(4.0, head.y() - reach - height)
            rect = QRectF(x, y, width, height)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(236, 238, 242, 200))
            p.drawRoundedRect(rect, 9, 9)
            p.setPen(QColor(120, 122, 130))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, "not for me?")
            p.restore()
            return rect

        def _paint_bubble(self, p, head: QPointF, now: float, shown: str, reach: float) -> float:
            """Milo's speech bubble, `reach` away from the head. Returns its height."""
            font = QFont("Segoe UI", 10)
            p.setFont(font)
            metrics = QFontMetricsF(font)
            inner = BUBBLE_WIDTH - 24
            full = metrics.boundingRect(QRectF(0, 0, inner, 1000), Qt.TextFlag.TextWordWrap, self.bubble_text)
            height = min(full.height(), BUBBLE_SPACE - 60) + 18
            width = min(inner, max(60.0, full.width())) + 24
            fade = 1.0 if self.bubble_until == float("inf") else max(0.0, min(1.0, (self.bubble_until - now)))
            x = min(max(head.x() - width / 2, 4.0), self.width() - width - 4)
            if self.hanging:                             # below the (upside-down) head
                y = min(self.height() - height - 4.0, head.y() + reach)
            else:
                y = max(4.0, head.y() - reach - height)
            rect = QRectF(x, y, width, height)
            path = QPainterPath()
            path.addRoundedRect(rect, 10, 10)
            tail = QPainterPath()
            tx = min(max(head.x(), x + 18), x + width - 18)
            if self.hanging:
                tail.moveTo(tx - 8, rect.top() + 1)
                tail.lineTo(tx + 2, rect.top() - 12)
                tail.lineTo(tx + 8, rect.top() + 1)
            else:
                tail.moveTo(tx - 8, rect.bottom() - 1)
                tail.lineTo(tx + 2, rect.bottom() + 12)
                tail.lineTo(tx + 8, rect.bottom() - 1)
            path = path.united(tail)
            p.setOpacity(fade)
            p.setPen(QPen(QColor(0, 0, 0, 40), 1))
            p.setBrush(QColor(255, 255, 255, 240))
            p.drawPath(path)
            p.setPen(QColor("#1f1f26"))
            p.drawText(rect.adjusted(12, 9, -12, -9), Qt.TextFlag.TextWordWrap, shown)
            p.setOpacity(1.0)
            return height

    return CompanionWindow


class CompanionOverlay(Overlay):
    """The companion as Milo's overlay: `set_state()` from any thread, like GlowOverlay."""

    def __init__(self, sprites: Sprites, *, size: str = "medium", models_dir: Path | None = None,
                 companion: str = "red", state_file: Path | None = None, voice: str | None = None,
                 **window_args):
        self.meter = MouthMeter()
        self.window = _window_class()(sprites, size=size, models_dir=models_dir, companion=companion,
                                      state_file=state_file, meter=self.meter, **window_args)
        self.voice = voice
        self.window.set_clips(self.window._clips_for(companion, voice))
        self.window.show()
        self._closed = False
        # red.events handlers run on Milo's voice thread: each one only emits a queued Qt signal.
        self._unsubscribe = [events.on("heard", self._heard), events.on("said", self._said),
                             events.on("mic", self._mic),
                             events.on("conversation", lambda on=False, **_: self._conv("conversation", on)),
                             events.on("zipped", lambda on=False, **_: self._conv("zipped", on)),
                             events.on("paused", lambda on=False, **_: self._conv("paused", on)),
                             events.on("not_for_me", lambda **_: self._conv("not_for_me", True)),
                             events.on("idle_action", self._idle_action),
                             events.on("companion", self._companion)]

    def _heard(self, text: str = "", **_) -> None:
        self._emit(self.window.heard_signal, str(text))

    def _said(self, text: str = "", **_) -> None:
        self._emit(self.window.said_signal, str(text))

    def _companion(self, id: str = "", **_) -> None:  # noqa: A002 - the event's payload key
        self._emit(self.window.companion_signal, str(id))

    def _idle_action(self, name: str = "", **_) -> None:
        self._emit(self.window.idle_signal, str(name))

    def _mic(self, muted: bool = False, **_) -> None:
        self._emit(self.window.mic_signal, bool(muted))

    def _conv(self, kind: str, on: bool) -> None:
        if not self._closed:
            try:
                self.window.conv_signal.emit(kind, bool(on))
            except RuntimeError:
                pass

    @property
    def on_conversation(self):
        return self.window.on_conversation

    @on_conversation.setter
    def on_conversation(self, callback) -> None:
        self.window.on_conversation = callback

    def _emit(self, signal, value) -> None:
        if self._closed:
            return
        try:
            signal.emit(value)
        except RuntimeError:          # the window is already gone
            pass

    @property
    def on_mic(self):
        return self.window.on_mic

    @on_mic.setter
    def on_mic(self, callback) -> None:
        self.window.on_mic = callback

    @property
    def on_click(self):
        return self.window.on_click

    @on_click.setter
    def on_click(self, callback) -> None:
        self.window.on_click = callback

    def set_state(self, state: str, text: str = "") -> None:
        _check_state(state)
        if self._closed:
            return
        try:
            self.window.state_changed.emit(state, _clean(text))
        except RuntimeError:          # the window is already gone
            pass

    def attach_speaker(self, speaker) -> None:
        """Let the mouth follow Milo's voice, and make the "whoa!" clips in this voice if missing."""
        meter_speaker(speaker, self.meter)
        synthesize = kokoro_synthesizer(speaker)
        voice = self.voice or getattr(speaker, "voice_name", None)
        if synthesize is None or self.window.models_dir is None:
            return
        import threading

        def make() -> None:
            for cid in available_companions(self.window.models_dir):
                try:
                    sprites = load_sprites(companion_folder(self.window.models_dir, cid))
                    make_clips(sprites.folder, sprites.voice or voice or "af_heart", synthesize)
                except Exception:  # noqa: BLE001 - sounds are a nicety
                    log.exception("Couldn't make the pickup clips for %s", cid)
        threading.Thread(target=make, name="red-companion-clips", daemon=True).start()

    def close(self) -> None:
        self._closed = True
        tray = getattr(self, "tray", None)
        if tray is not None:
            tray.close()
        hotkey = getattr(self, "summon_hotkey", None)
        if hotkey is not None:
            try:
                hotkey.stop()
            except Exception:  # noqa: BLE001
                pass
        for undo in self._unsubscribe:
            undo()
        self._unsubscribe = []
        try:
            self.window.timer.stop()
            self.window.full_timer.stop()
            self.window._save()
            self.window.close()
        except RuntimeError:
            pass


def companion_overlay(settings) -> CompanionOverlay:
    """Milo's companion from its settings. Raises if the companion's pictures aren't there."""
    models_dir = settings.models_dir
    state_file = settings.home / "cache" / "companion.json"
    companion = settings.companion
    size = settings.companion_size
    try:
        saved = json.loads(state_file.read_text(encoding="utf-8"))
        if companion is None:
            companion = saved.get("companion")
        if saved.get("size") in SIZES:
            size = saved["size"]                  # what the menu or the app last picked wins
    except (OSError, ValueError, AttributeError):
        pass
    installed = available_companions(models_dir)
    if companion not in installed:
        companion = "red" if "red" in installed else next(iter(installed), "red")
    sprites = load_sprites(companion_folder(models_dir, companion))
    return CompanionOverlay(sprites, size=size, models_dir=models_dir,
                            companion=companion, state_file=state_file, voice=settings.voice)


__all__ = ["CompanionOverlay", "companion_overlay", "fullscreen_app_in_front", "STATES"]
