"""The right-click menu, its dialogs, size, sleep, quiet and quit."""

from __future__ import annotations

import functools
import logging
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QMenu
from . import SIDES, SIZES, available_companions, dialogs
from .tuning import FAST, NOTICE_SECONDS, TYPE_SPEED


log = logging.getLogger(__name__)


class MenuMixin:
    """The right-click menu, its dialogs, size, sleep, quiet and quit."""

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

    MENU_GROUPS = ("Talk", "Do", "Place", "State", "Perch")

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
        """The right-click menu, like a desktop companion's: talk, reminders and tasks, music, where it sits,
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
        others = available_companions(self.models_dir) if self.models_dir is not None else {}
        if len(others) > 1:                      # Perch alone (the others are on the shelf): no switch menu
            switch = menu.addMenu("Switch companion")
            for cid, name in others.items():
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
