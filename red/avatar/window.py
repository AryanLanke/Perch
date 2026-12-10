"""The companion's window (PySide6): it peeks over the bottom edge of the screen.

- It sits on the bottom edge of the work area (above the taskbar), anywhere along it or in a corner,
  forearms on the edge. Breathing is a slight stretch of the picture, so it never looks frozen.
- Hover: it brightens up (or wakes up if it was asleep). Click: the chat window opens. Right-click: a menu.
- Press and drag: you pick it up. The whole body shows, dangling and swinging under the cursor, and it
  says "whoa!". Let go and it drops back to the edge where you let go.
- While Perch talks, the mouth follows the voice (MouthMeter) and a speech bubble types the reply out.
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
import random
import time
from pathlib import Path
from typing import Callable

from . import (SIZES, Look, MouthMeter, Sprites, available_companions, companion_folder, hover_look,
               kokoro_synthesizer, load_sprites, make_clips, meter_speaker, play_clip)
from .. import events
from . import idle
from ..overlay import Overlay, _check_state, _clean

# What the helper modules define is also read from here (the tests, the overlay, the other windows).
from .tuning import (
    BUBBLE_SPACE, BUBBLE_WIDTH, BUBBLE_TEXT, HEARD_TEXT, TYPE_SPEED, SAID_SPEED, NEW_REPLY_GAP, USER_INK, BUBBLE_HOLD,
    DRAG_START, GRAVITY, HOVER_SECONDS, NOTICE_SECONDS, GREETING_SECONDS, SLIDE_IN_SECONDS, SLIDE_OUT_SECONDS,
    EMOTION_HOLD, FAST, NORMAL, SLOW, SIDE_PAD, CORNER_SNAP, JUMP_PX, BLEND_SECONDS, TUCK_LENGTH, TUCK_THICK,
    TUCK_HOVER_SECONDS, FADE_FROM, ANIM_SECONDS, MAX_SWING, STRETCH, CARRY_MARGIN, WARM_EVERY, WARM_BATCH
)  # noqa: F401
from .frames import (
    _PIXMAPS, _pixmap, forget_pixmaps, Frames
)  # noqa: F401
from .geometry import (
    body_edge, carry_box, fullscreen_app_in_front
)  # noqa: F401

log = logging.getLogger(__name__)


@functools.cache
def _window_class():
    from PySide6.QtCore import QPointF, QRectF, QTimer, Qt, Signal
    from PySide6.QtWidgets import QWidget
    from .win_place import PlaceMixin
    from .win_talk import TalkMixin
    from .win_life import LifeMixin
    from .win_drag import DragMixin
    from .win_menu import MenuMixin
    from .win_companion import CompanionMixin
    from .win_paint import PaintMixin

    class CompanionWindow(PlaceMixin, TalkMixin, LifeMixin, DragMixin, MenuMixin, CompanionMixin, PaintMixin, QWidget):
        state_changed = Signal(str, str)
        heard_signal = Signal(str)            # events "heard", "said" and "mic" arrive on Perch's voice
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
            self.setWindowTitle("Perch companion")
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
            self.pieces: list[tuple[str, float]] = []   # what Perch has said this reply, with when each began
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
            self.convo = False                           # every sentence is for Perch: a glowing ring
            self.zipped = False                          # the mouth is zipped: deaf until clicked or Hey Perch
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

        def _react(self, kind: str, every: float = 0.0, quiet: bool | None = None) -> bool:
            """A sound of the companion's own pack (companion.toml `sounds`, red/sounds.py) for `kind`
            (pickup, drop, hover, poke, dizzy...). False when there is none, so the caller can fall
            back. At most one reaction a second (`sounds.MIN_GAP`), never over Perch's voice, and none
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
                    return True                                   # never over Perch's own voice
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
            sound played or was held back on purpose (too soon, quiet, Perch is talking); False when
            this companion's pack has no sound of that kind. Never raises."""
            from .. import sounds
            if kind not in sounds.KINDS:
                return False
            return self._react(kind, quiet=quiet)

        def _sound(self, clips: list[Path], kind: str | None = None) -> None:
            if kind and self._react(kind):
                return
            existing = [p for p in clips if p.exists()]
            if existing and self.meter.level() == 0.0:          # never over Perch's own voice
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

    return CompanionWindow


class CompanionOverlay(Overlay):
    """The companion as Perch's overlay: `set_state()` from any thread, like GlowOverlay."""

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
        # red.events handlers run on Perch's voice thread: each one only emits a queued Qt signal.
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
        """Let the mouth follow Perch's voice, and make the "whoa!" clips in this voice if missing."""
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
                    make_clips(sprites.folder, sprites.voice or voice or "af_bella", synthesize)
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
    """Perch's companion from its settings. Raises if the companion's pictures aren't there."""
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
        from red.companions import DEFAULT_ID
        companion = DEFAULT_ID if DEFAULT_ID in installed else next(iter(installed), DEFAULT_ID)
    sprites = load_sprites(companion_folder(models_dir, companion))
    return CompanionOverlay(sprites, size=size, models_dir=models_dir,
                            companion=companion, state_file=state_file, voice=settings.voice)


__all__ = ["CompanionOverlay", "companion_overlay", "fullscreen_app_in_front", "STATES"]
