"""Perch's window (PySide6): a small pocket at the top centre of the screen, just below the camera, like a
notch. It sits upright, the pocket's two raised corners against the screen's top edge.

Only the eyes are alive (since 2026-12-11; everything else starts again from scratch). They are always
out and mostly rest (no eyelids: about once a minute they glide to look around); the mouse resting on Perch makes it watch the cursor
anywhere on the screen for a few seconds. After a minute with nothing going on it tucks itself away, slid up
into the top edge with a sliver showing; the mouse on the sliver, or the voice loop, brings it back
(red/avatar/notch.py decides; the eyes are drawn live by red/avatar/perch_draw.py, so they glide instead of
jumping between pictures). The pocket is a picture (notch_pocket.png); the whole is
drawn at the companion's opacity, pale and see-through.

Click: the chat window opens. Right-click: the menu. Hidden while a full-screen app or game is in front;
the summon hotkey shows or hides it. No bubbles, marks, mic badge, zip, hearts, sleep, dragging, falling,
waving or wandering: the old window with all of that is on the shelf (shelf/avatar/, see shelf/README.md).
A companion without a notch pocket shows its peek pictures instead.

`set_state()` is safe from any thread (a Qt signal), like the other overlays in red/overlay.py.
Transparent pixels let clicks through to the window below (a Windows layered window).
"""

from __future__ import annotations

import functools
import json
import logging
import random
import time
from pathlib import Path
from typing import Callable

from . import (SIZES, Look, MouthMeter, Sprites, available_companions, companion_folder, load_sprites,
               meter_speaker, pick_frame)
from .notch import Eyes
from .. import events
from ..overlay import Overlay, _check_state, _clean
from .frames import _PIXMAPS, _pixmap, forget_pixmaps, Frames  # noqa: F401 - the tests read them here

log = logging.getLogger(__name__)

MOVING_MS = 16                # the frame rate while the eyes move or watch the cursor (60 a second)
UP_MS = 50                    # the eyes still: often enough to start a look-around on time
AWAY_MS = 250                 # tucked away and still: only watching for news
SLIVER = 5                    # pixels of the pocket left showing when tucked away (the mouse brings it back)
EYES_X, EYES_Y = 351.5, 362.0  # between the eyes, in icon units: where Perch looks from
CHECK_MS = 2000               # full-screen app in front? a new size from the app?


def fullscreen_app_in_front() -> bool:
    """True when Perch should stay out of the way: a game in front (even windowed), or any window
    covering its whole monitor (a video, a presentation). red.windows.foreground_app() decides."""
    try:
        from ..windows import foreground_app
        app = foreground_app()
        return app.full_screen or app.kind == "game"
    except Exception:  # noqa: BLE001 - not Windows, or the call failed: never hide by mistake
        return False


@functools.cache
def _window_class():
    from PySide6.QtCore import QPoint, QPointF, QRectF, QTimer, Qt, Signal
    from PySide6.QtGui import QCursor, QGuiApplication, QImage, QPainter
    from .perch_draw import SOFT_LID, draw_blush, draw_eyes
    from PySide6.QtWidgets import QMenu, QWidget
    from . import dialogs

    class CompanionWindow(QWidget):
        state_changed = Signal(str, str)
        heard_signal = Signal(str)            # events "heard", "said" and "mic" arrive on Perch's voice
        said_signal = Signal(str)             # thread: these queued signals hand them to Qt
        mic_signal = Signal(bool)
        conv_signal = Signal(str, bool)       # events conversation / zipped / paused / not_for_me (kind, on)
        summon_signal = Signal()              # the summon/hide hotkey (pynput's thread -> Qt)
        companion_signal = Signal(str)        # event "companion" (one companion for now: unused)
        idle_signal = Signal(str)             # event "idle_action" (no idle actions for now: unused)
        finished = Signal()

        MENU_GROUPS = ("Talk", "Do", "Perch")

        def __init__(self, sprites: Sprites, *, size: str = "medium", models_dir: Path | None = None,
                     companion: str = "perch", state_file: Path | None = None,
                     clock: Callable[[], float] = time.monotonic, meter: MouthMeter | None = None,
                     check_fullscreen: Callable[[], bool] = fullscreen_app_in_front, rng=None):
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
            self.rng = rng or random.Random()
            self.size_name = size if size in SIZES else "medium"
            self.eyes = Eyes(clock, self.rng, self.meter.level)
            self.look = Look(since=clock())       # for a companion without a notch pocket (peek pictures)
            self.drawn = None                     # the pose last painted
            self.cursor_pos = QCursor.pos         # where the mouse is on the screen (the tests replace it)
            self.frame_name = ""
            self.muted = False                    # the microphone is off (the menu and the tray say so)
            self.convo = False                    # conversation mode: the menu offers "Zip it"
            self.hidden_for_fullscreen = False
            self.note = ""                        # the last short line from a menu action (no bubble now)
            self.dialogs: list = []
            self.on_click: Callable[[], None] | None = None
            self.on_mic: Callable[[bool], None] | None = None
            self.on_conversation: Callable[[], bool] | None = None
            self.actions = None                   # MenuActions: reminders, tasks, talk, music
            self.on_settings: Callable[[], None] | None = None
            self.on_quit: Callable[[], None] | None = None
            self.on_quiet: Callable[[bool], None] | None = None   # set by wire_menu; nothing uses it now
            self.on_switch: Callable[[str], None] | None = None   # one companion for now: nothing to switch
            self._restore()
            self.load(sprites)
            self._state_seen = self._state_stamp()

            self.state_changed.connect(self._apply, Qt.ConnectionType.QueuedConnection)
            self.said_signal.connect(self._on_said, Qt.ConnectionType.QueuedConnection)
            self.mic_signal.connect(self._on_mic, Qt.ConnectionType.QueuedConnection)
            self.conv_signal.connect(self._on_conv, Qt.ConnectionType.QueuedConnection)
            self.summon_signal.connect(self.summon, Qt.ConnectionType.QueuedConnection)
            self.timer = QTimer(self)
            self.timer.timeout.connect(self.tick)
            self.timer.start(MOVING_MS)
            self.full_timer = QTimer(self)
            self.full_timer.timeout.connect(self._slow_checks)
            self.full_timer.start(CHECK_MS)

        # --- pictures and place -------------------------------------------------

        def load(self, sprites: Sprites) -> None:
            """Use these pictures at this size: Perch is SIZES[size] pixels wide."""
            self.sprites = sprites
            screen = self.screen() or QGuiApplication.primaryScreen()
            dpr = screen.devicePixelRatio() if screen is not None else 1.0
            self.notch = sprites.notch if sprites.notch and (sprites.folder / sprites.notch["pocket"]).is_file() \
                else None
            if self.notch:
                w, h = self.notch["size"]
            else:
                w, h = sprites.sizes["peek"]
            self.scale = SIZES[self.size_name] / w
            self.frames = Frames(sprites, self.scale, dpr)
            forget_pixmaps(lambda key: abs(key[1] - self.scale) < 1e-6)
            self.setFixedSize(round(w * self.scale), round(h * self.scale))
            self.frame_name = ""
            self.drawn = None
            self.perch()
            self.eyes.jump()
            self.tick()

        def notch_screen(self):
            return QGuiApplication.primaryScreen()

        def perch(self) -> None:
            """At the top centre of the screen, its raised corners against the top edge (under the camera)."""
            screen = self.notch_screen()
            if screen is None:
                return
            geo = screen.geometry()
            self.move(round(geo.x() + (geo.width() - self.width()) / 2), geo.y())

        # --- the eyes -----------------------------------------------------------

        def tick(self) -> None:
            now = self.clock()
            if not self.notch:
                return self._tick_pictures(now)
            watching = self.eyes.watching(now)
            if watching:                          # the eyes follow the cursor, wherever it is on the screen
                eye = self.mapToGlobal(QPoint(round((EYES_X - self.notch["left"]) * self.scale),
                                              round((EYES_Y - self.notch["top"]) * self.scale)))
                cursor = self.cursor_pos()
                self.eyes.cursor(cursor.x() - eye.x(), cursor.y() - eye.y())
            pose = self.eyes.step(now)
            if pose != self.drawn:
                self.drawn = pose
                self.update()
            offset = self.tuck_offset()
            if offset != getattr(self, "_offset", None):
                self._offset = offset
                self.update()
            if self.eyes.still() and not watching:
                interval = AWAY_MS if self.eyes.away() else UP_MS
            else:
                interval = MOVING_MS
            timer = getattr(self, "timer", None)          # not yet made while __init__ loads the pictures
            if timer is not None and timer.interval() != interval:
                timer.setInterval(interval)

        def tuck_offset(self) -> int:
            """How many pixels Perch is slid up into the top edge (tucked away: all but a sliver)."""
            return round(self.eyes.tuck() * max(0, self.height() - SLIVER))

        def _tick_pictures(self, now: float) -> None:
            self.look.mouth = self.meter.level() if self.look.state == "speaking" else 0.0
            name = pick_frame(self.look, now, self.frames.__contains__)
            if name != self.frame_name:
                self.frame_name = name
                self.update()

        def paintEvent(self, event):  # noqa: N802
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            if not self.notch:
                pm = self.frames.get(self.frame_name) if self.frame_name else None
                if pm is not None:
                    p.drawPixmap(QRectF(0, 0, self.width(), self.height()), pm, QRectF(pm.rect()))
                p.end()
                return
            # Eyes, then the pocket over them (it hides their lower part), all solid; then the whole at the
            # companion's opacity, so nothing of the eyes shows through the pale pocket.
            dpr = self.devicePixelRatioF()
            img = QImage(round(self.width() * dpr), round(self.height() * dpr),
                         QImage.Format.Format_ARGB32_Premultiplied)
            img.setDevicePixelRatio(dpr)
            img.fill(Qt.GlobalColor.transparent)
            q = QPainter(img)
            q.setRenderHint(QPainter.RenderHint.Antialiasing)
            q.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            pose = self.drawn or self.eyes.cur
            q.translate(0, -self.tuck_offset())           # tucked away: slid up into the top edge
            q.save()
            q.scale(self.scale, self.scale)
            q.translate(-self.notch["left"], -self.notch["top"])
            draw_eyes(q, pose, SOFT_LID)
            q.restore()
            pocket = _pixmap(self.sprites.folder / self.notch["pocket"], self.scale, dpr)
            q.drawPixmap(QPointF(0, 0), pocket)
            if pose.blush > 0.01:
                q.scale(self.scale, self.scale)
                q.translate(-self.notch["left"], -self.notch["top"])
                draw_blush(q, pose.blush)
            q.end()
            p.setOpacity(self.sprites.opacity)
            p.drawImage(QRectF(0, 0, self.width(), self.height()), img)
            p.end()

        # --- the voice loop -----------------------------------------------------

        def _apply(self, state: str, text: str) -> None:
            self.eyes.set_state(state, text)
            self.look.state, self.look.since = state, self.clock()
            if state != "idle" and not self.hidden_for_fullscreen and not self.isVisible():
                self.show()                       # "Hey Perch" while it was hidden: it comes back
            self.tick()

        def _on_said(self, text: str) -> None:
            self.eyes.said(text)

        def _on_mic(self, muted: bool) -> None:
            self.muted = bool(muted)

        def _on_conv(self, kind: str, on: bool) -> None:
            if kind == "conversation":
                self.convo = bool(on)

        # --- mouse ----------------------------------------------------------------

        def enterEvent(self, event):  # noqa: N802
            self.eyes.hover(True)                 # it watches the cursor (and a few seconds after it leaves)
            self.tick()

        def leaveEvent(self, event):  # noqa: N802
            self.eyes.hover(False)
            self.tick()

        def mouseReleaseEvent(self, event):  # noqa: N802
            if event.button() == Qt.MouseButton.LeftButton:
                self.click()

        def click(self) -> None:
            self.eyes.last_activity = self.clock()
            if self.on_click is None:
                return
            try:
                self.on_click()
            except Exception:  # noqa: BLE001 - the window must survive it
                log.exception("Opening the chat failed")

        def contextMenuEvent(self, event):  # noqa: N802
            self.show_menu()

        # --- the menu -------------------------------------------------------------

        def live_dialogs(self) -> list:
            """The cards still on screen (a closed card's C++ object is deleted: asking it raises)."""
            alive = []
            for card in self.dialogs:
                try:
                    if card.isVisible():
                        alive.append(card)
                except RuntimeError:
                    continue
            return alive

        def _area(self):
            screen = self.notch_screen()
            return screen.availableGeometry() if screen is not None else self.geometry()

        def show_menu(self):
            self.eyes.last_activity = self.clock()
            self.dialogs = self.live_dialogs()
            for old in self.dialogs:
                if type(old).__name__ == "MenuCard":
                    old.close()
            card = dialogs.menu_card(self.build_menu(), accent=self.sprites.accent, titles=self.MENU_GROUPS)
            self.dialogs.append(card)
            card.show_near(self.geometry(), self._area())
            return card

        def build_menu(self):
            """Talk, the things Perch does for you, then size, microphone, settings, hide and quit."""
            menu = QMenu()
            have = self.actions is not None
            menu.addAction("Zip it (stop listening)" if self.convo else "Talk to me",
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
            size = menu.addMenu("Size")
            for name in SIZES:
                action = size.addAction(name.capitalize(), functools.partial(self.set_size_name, name))
                action.setCheckable(True)
                action.setChecked(name == self.size_name)
            menu.addAction("Microphone on" if self.muted else "Microphone off", self.toggle_mic)
            menu.addAction("Settings…", self.open_settings).setEnabled(self.on_settings is not None)
            menu.addAction("Hide", self.hide)
            menu.addAction("Quit Perch", self.quit_red)
            return menu

        def show_note(self, text: str) -> None:
            """A short line from a menu action. There are no bubbles now: it is the tooltip and the log."""
            self.note = (text or "").strip()
            self.setToolTip(self.note)
            if self.note:
                log.info("Perch: %s", self.note)

        def click_mic(self) -> None:
            """Conversation mode on, or (while it listens) zipped."""
            if self.on_conversation is None:
                log.warning("No conversation control is connected")
                return
            try:
                self.on_conversation()
            except Exception:  # noqa: BLE001
                log.exception("The conversation button failed")

        def toggle_mic(self) -> None:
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
            inner = dialog.on_done

            def done(text: str) -> None:
                self.show_note(text)
                if inner is not None:
                    inner(text)
            dialog.on_done = done
            dialog.show_near(self.geometry(), self._area())

        def open_reminder(self) -> None:
            if self.actions is not None:
                self._open_dialog(dialogs.reminder_dialog(self.actions, accent=self.sprites.accent))

        def open_task(self) -> None:
            if self.actions is not None:
                self._open_dialog(dialogs.task_dialog(self.actions, accent=self.sprites.accent))

        def open_todo(self) -> None:
            if self.actions is not None:
                self._open_dialog(dialogs.todo_dialog(self.actions, accent=self.sprites.accent))

        def set_size_name(self, name: str) -> None:
            if name not in SIZES or name == self.size_name:
                return
            self.size_name = name
            self.load(self.sprites)
            self._save()

        def summon(self) -> None:
            """The summon/hide hotkey: tucked away, it comes out; showing, it goes away; hidden, it comes
            back (not over a game)."""
            if self.isVisible() and self.eyes.tuck_pos > 0:
                self.eyes.last_activity = self.clock()
                self.tick()
                return
            if self.isVisible():
                self.hide()
                return
            if self.check_fullscreen():
                return
            self.hidden_for_fullscreen = False
            self.perch()
            self.show()
            self.tick()

        def open_settings(self) -> None:
            if self.on_settings is not None:
                self.on_settings()

        def quit_red(self) -> None:
            if self.on_quit is not None:
                self.on_quit()
            else:
                QGuiApplication.instance().quit()

        # --- full screen, and the app's size choice ----------------------------------

        def _slow_checks(self) -> None:
            full = bool(self.check_fullscreen())
            if full and self.isVisible():
                self.hidden_for_fullscreen = True
                self.hide()
            elif not full and self.hidden_for_fullscreen:
                self.hidden_for_fullscreen = False
                self.perch()
                self.show()
            stamp = self._state_stamp()
            if stamp != self._state_seen:          # the Perch app picked a size
                self._state_seen = stamp
                size = self._saved().get("size")
                if size in SIZES and size != self.size_name:
                    self.size_name = size
                    self.load(self.sprites)

        def _state_stamp(self) -> int:
            try:
                return Path(self.state_file).stat().st_mtime_ns if self.state_file else 0
            except OSError:
                return 0

        def _saved(self) -> dict:
            try:
                data = json.loads(Path(self.state_file).read_text(encoding="utf-8")) if self.state_file else {}
                return data if isinstance(data, dict) else {}
            except (OSError, ValueError):
                return {}

        def _restore(self) -> None:
            size = self._saved().get("size")
            if size in SIZES:
                self.size_name = size

        def _save(self) -> None:
            """The size and companion go to cache/companion.json; other keys there are kept."""
            if not self.state_file:
                return
            try:
                path = Path(self.state_file)
                path.parent.mkdir(parents=True, exist_ok=True)
                data = self._saved()
                data.update({"companion": self.companion, "size": self.size_name})
                path.write_text(json.dumps(data), encoding="utf-8")
                self._state_seen = self._state_stamp()     # our own write is not news
            except OSError:
                log.debug("Couldn't save Perch's size", exc_info=True)

    return CompanionWindow


class CompanionOverlay(Overlay):
    """Perch as the voice loop's overlay: `set_state()` from any thread, like GlowOverlay."""

    def __init__(self, sprites: Sprites, *, size: str = "medium", models_dir: Path | None = None,
                 companion: str = "perch", state_file: Path | None = None, voice: str | None = None,
                 **window_args):
        self.meter = MouthMeter()
        self.window = _window_class()(sprites, size=size, models_dir=models_dir, companion=companion,
                                      state_file=state_file, meter=self.meter, **window_args)
        self.voice = voice
        if self.window.check_fullscreen():
            self.window.hidden_for_fullscreen = True      # a game is in front: it shows once it's gone
        else:
            self.window.show()
        self._closed = False
        # red.events handlers run on Perch's voice thread: each one only emits a queued Qt signal.
        self._unsubscribe = [events.on("heard", self._heard), events.on("said", self._said),
                             events.on("mic", self._mic),
                             events.on("conversation", lambda on=False, **_: self._conv("conversation", on)),
                             events.on("zipped", lambda on=False, **_: self._conv("zipped", on)),
                             events.on("paused", lambda on=False, **_: self._conv("paused", on)),
                             events.on("not_for_me", lambda **_: self._conv("not_for_me", True))]

    def _heard(self, text: str = "", **_) -> None:
        self._emit(self.window.heard_signal, str(text))

    def _said(self, text: str = "", **_) -> None:
        self._emit(self.window.said_signal, str(text))

    def _mic(self, muted: bool = False, **_) -> None:
        self._emit(self.window.mic_signal, bool(muted))

    def _conv(self, kind: str, on: bool) -> None:
        if not self._closed:
            try:
                self.window.conv_signal.emit(kind, bool(on))
            except RuntimeError:
                pass

    def _emit(self, signal, value) -> None:
        if self._closed:
            return
        try:
            signal.emit(value)
        except RuntimeError:          # the window is already gone
            pass

    @property
    def on_conversation(self):
        return self.window.on_conversation

    @on_conversation.setter
    def on_conversation(self, callback) -> None:
        self.window.on_conversation = callback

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
        """Let the eyes bob with Perch's voice."""
        meter_speaker(speaker, self.meter)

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
    """Perch from its settings. Raises if its pictures aren't there."""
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


__all__ = ["CompanionOverlay", "companion_overlay", "fullscreen_app_in_front"]
