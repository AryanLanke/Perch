"""The right-click menu, its tiles and the reminder, task and to-do cards."""

import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from red.config import load_settings
from avatar_support import (
    FakeActions, app, as_peek, at_once, idle_window, live_menus, make_sprites, menu_labels, press_on,
    tile_window, window
)  # noqa: F401


def test_the_menu_has_everything_a_desktop_pet_has(window, tmp_path):
    w = window.window
    w.on_click = lambda: None
    w.actions = FakeActions(tmp_path).real
    w.on_settings = lambda: None
    w.on_conversation = lambda: True
    menu = w.build_menu()
    assert menu_labels(menu) == ["Talk to me", "Talk", "Open chat", "Set a reminder…", "Add a task…", "To-do list…",
                                 "Play music", "Move", "Switch companion", "Size", "Sleep", "Quiet mode",
                                 "Microphone off", "Settings…", "Tuck away", "Hide", "Quit Perch"]
    assert all(a.isEnabled() for a in menu.actions() if not a.isSeparator())
    size = next(a for a in menu.actions() if a.text() == "Size").menu()
    assert {a.text(): a.isChecked() for a in size.actions()} == {"Small": False, "Medium": True, "Large": False}


def test_menu_items_without_a_back_end_are_greyed_out(window):
    w = window.window
    menu = w.build_menu()
    off = {a.text() for a in menu.actions() if not a.isSeparator() and not a.isEnabled()}
    assert {"Talk", "Set a reminder…", "Add a task…", "To-do list…", "Play music", "Settings…"} <= off


def test_talk_music_settings_and_quit_call_the_host(window, tmp_path):
    w = window.window
    fake = FakeActions(tmp_path)
    w.actions = fake.real
    calls = []
    w.on_settings = lambda: calls.append("settings")
    w.on_quit = lambda: calls.append("quit")
    w.talk()
    w.play_music()
    w.open_settings()
    w.quit_red()
    assert fake.talked == [True] and calls == ["settings", "quit"]
    assert w.bubble_text == "Putting on a song."


def test_size_from_the_menu_is_kept(window, tmp_path):
    w = window.window
    before = w.pixmaps["peek_idle"].width()
    w.set_size_name("large")
    assert w.size_name == "large" and w.pixmaps["peek_idle"].width() > before
    assert json.loads((tmp_path / "spot.json").read_text())["size"] == "large"
    w.set_size_name("nonsense")
    assert w.size_name == "large"


def test_the_saved_size_wins_when_red_starts(app, monkeypatch, tmp_path):
    from red.avatar import window as win
    monkeypatch.setattr(win, "play_clip", lambda p: None)
    make_sprites(tmp_path / "models" / "companion" / "red")
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache" / "companion.json").write_text(json.dumps({"size": "small", "keep": 1}))
    for key in [k for k in os.environ if k.startswith("RED_")]:
        monkeypatch.delenv(key)
    settings = load_settings(tmp_path)
    overlay = win.companion_overlay(settings)
    try:
        assert overlay.window.size_name == "small"
        overlay.window.set_size_name("large")
        saved = json.loads((tmp_path / "cache" / "companion.json").read_text())
        assert saved["size"] == "large" and saved["keep"] == 1       # other keys survive a save
    finally:
        overlay.close()


def test_sleep_wake_and_quiet(window):
    w = window.window
    idle_window(window)
    w.sleep_now()
    assert w.look.state == "sleeping" and as_peek(w.frame_name) == "peek_sleep"
    menu = w.build_menu()
    assert next(a for a in menu.actions() if a.text() in ("Wake up", "Sleep")).text() == "Wake up"
    w.wake()
    assert w.look.state == "idle"
    seen = []
    w.on_quiet = seen.append
    w.toggle_quiet()
    w.until.clear()
    w.turn_emotion = None
    w.bubble_until = 0
    assert w.quiet and seen == [True] and not w.start_idle("look_around")      # quiet: nothing on its own
    w.toggle_quiet()
    assert not w.quiet and seen == [True, False]
    w.until.clear()
    assert w.start_idle("look_around")


def test_switching_from_the_menu_goes_through_the_host_and_the_event_follows(app, window, tmp_path):
    from red import events
    w = window.window
    make_sprites(tmp_path / "models" / "companion" / "remy")
    asked = []
    w.on_switch = asked.append
    w.choose_companion("remy")
    assert asked == ["remy"] and w.companion == "red"        # the host does the switching...
    events.emit("companion", id="remy")                      # ...and tells everyone, the look included
    app.processEvents()
    window.clock.t += 0.3                                    # red slides off, then remy slides in
    w.tick()
    assert w.companion == "remy"
    events.emit("companion", id="nobody")                    # a companion without a look: nothing happens
    app.processEvents()
    assert w.companion == "remy"
    w.on_switch = None
    w.choose_companion("red")                                # no host: only the look changes
    assert w.companion == "red"


def test_the_reminder_dialog(app, window, tmp_path):
    from red.avatar import dialogs
    fake = FakeActions(tmp_path)
    shown = []
    w = window.window
    w.actions = fake.real
    w.open_reminder()
    dialog = w.dialogs[-1]
    assert dialog.isVisible() and dialog.testAttribute(__import__("PySide6.QtCore", fromlist=["Qt"]).Qt.WidgetAttribute.WA_TranslucentBackground)
    dialog.what.setText("call mom")
    dialog.submit()                                          # no time yet
    assert not dialog.error.isHidden() and "Add a time" in dialog.error.text() and dialog.isVisible()
    dialog.what.setText("call mom in 10 minutes")            # one field: the words and the time together
    dialog.submit()
    assert [t for _, t in fake.added] == ["Reminder: call mom."]
    assert not dialog.isVisible() and w.bubble_text.startswith("Okay, I'll remind you at 10:10")
    d2 = dialogs.reminder_dialog(fake.real)
    d2.show()
    assert not d2.grab().isNull()
    d2.what.setText("in 5 min")                              # a time and no words
    d2.submit()
    assert "remind you about" in d2.error.text()
    d2.close()


def test_the_reminder_card_splits_words_and_time_and_previews_what_will_be_set(app, tmp_path):
    from red.avatar import dialogs
    fake = FakeActions(tmp_path)
    card = dialogs.reminder_dialog(fake.real)
    card.show()
    assert card.preview.text() == dialogs.HINT and not card.save.isEnabled()
    card.what.setText("drink water")
    assert card.preview.text() == dialogs.NO_TIME and not card.save.isEnabled()
    card.what.setText("drink water in 10 minutes")
    assert card.preview.text() == "Remind you to “drink water” at 10:10 AM, in 10 minutes."
    assert card.save.isEnabled() and card.preview.property("ready") == "true"
    card.what.setText("remind me to call mom at 3pm")
    assert "Remind you to “call mom” at 3:00 PM" in card.preview.text()
    card.what.setText("tomorrow 9am call the bank")           # the time first
    assert "Remind you to “call the bank”" in card.preview.text() and "tomorrow" in card.preview.text()
    card.close()


def test_a_reminder_is_set_in_two_taps_after_opening_the_card(app, window, tmp_path):
    """A chip, then Set (the words are typed once): the same scheduler backend as before."""
    fake = FakeActions(tmp_path)
    w = window.window
    w.actions = fake.real
    w.open_reminder()
    card = w.dialogs[-1]
    card.what.setText("stretch")
    card.chips["in 10 min"].click()                          # tap 1
    assert card.what.text() == "stretch in 10 minutes" and card.save.isEnabled()
    card.chips["in 1 hour"].click()                          # a second chip replaces the time, keeps the words
    assert card.what.text() == "stretch in 1 hour"
    card.chips["in 10 min"].click()
    card.save.click()                                        # tap 2
    assert [t for _, t in fake.added] == ["Reminder: stretch."]
    assert not card.isVisible()


def test_the_cards_wear_the_companions_accent_point_at_it_and_have_accessible_names(app, window, tmp_path):
    fake = FakeActions(tmp_path)
    w = window.window
    w.actions = fake.real
    w.sprites.accent = "#2f8fa6"
    w.open_reminder()
    card = w.dialogs[-1]
    assert card.accent == "#2f8fa6" and "#2f8fa6" in card.styleSheet()
    assert card.tail is not None and card.tail[0] in ("down", "up")
    assert not card.grab().isNull()                          # draws, tail and all
    assert card.what.accessibleName() == "What to remind you about, and when"
    assert card.save.accessibleName() == "Set reminder" and card.chips["tomorrow"].accessibleName() == "Remind tomorrow"
    card.close()
    w.open_task()
    assert w.dialogs[-1].text.accessibleName() == "What needs doing"
    w.dialogs[-1].close()
    fake.real.add_task("buy milk")
    w.open_todo()
    todo = w.dialogs[-1]
    assert todo.scroll.accessibleName() == "Your tasks"
    assert any(b.accessibleName() == "Remove buy milk" for b in todo.holder.findChildren(__import__("PySide6.QtWidgets", fromlist=["x"]).QPushButton))
    todo.close()


def test_the_right_click_menu_is_tiles_with_every_action_of_the_old_menu(app, window, tmp_path):
    """W5 step 3: same actions, same order, grouped; each tile and each choice has a name."""
    w = tile_window(window, tmp_path)
    model = w.build_menu()
    card = w.open_menu()
    assert type(card).__name__ == "MenuCard" and card.isVisible()
    top = [a.text() for a in model.actions() if not a.isSeparator()]
    assert list(card.tiles) == top
    assert top == ["Talk to me", "Talk", "Open chat", "Set a reminder…", "Add a task…", "To-do list…", "Play music",
                   "Move", "Switch companion", "Size", "Sleep", "Quiet mode", "Microphone off", "Settings…",
                   "Tuck away", "Hide", "Quit Perch"]
    for name, tile in card.tiles.items():
        assert tile.accessibleName() == name
    choices = {f"{a.text()}: {c.text()}" for a in model.actions() if a.menu() for c in a.menu().actions()}
    assert set(card.subtiles) == choices and "Move: Top edge (hanging)" in choices and "Size: Large" in choices
    assert all(chip.accessibleName() == key for key, chip in card.subtiles.items())
    assert not card.grab().isNull()
    card.close()


def test_a_tile_fires_what_the_menu_item_fired(app, window, tmp_path):
    w = tile_window(window, tmp_path)
    fired = []
    w.on_settings = lambda: fired.append("settings")
    card = w.open_menu()
    card.tiles["Settings…"].click()
    assert fired == ["settings"] and not card.isVisible()                   # fires, and the card goes
    card = w.open_menu()
    card.tiles["Quiet mode"].click()
    assert w.quiet is True
    card = w.open_menu()
    assert card.tiles["Quiet mode"].isChecked()                               # a checkable one shows its state
    card.tiles["Tuck away"].click()
    assert w.tucked
    w.untuck()
    card = w.open_menu()
    assert not card.subtiles["Size: Large"].isChecked() and card.subtiles["Size: Medium"].isChecked()
    card.tiles["Size"].click()                                               # opens the choices under the group
    assert not card._sub_rows["Size"].isHidden()
    card.subtiles["Size: Large"].click()
    assert w.size_name == "large"
    card = w.open_menu()
    card.tiles["Move"].click()
    card.subtiles["Move: Top edge (hanging)"].click()
    assert w.side == "top"
    card = w.open_menu()
    card.tiles["Talk"].click()
    assert w.actions.can_talk and not card.isVisible()
    card.close()


def test_disabled_actions_are_disabled_tiles_and_a_second_menu_replaces_the_first(app, window, tmp_path):
    w = window.window                                         # no actions, no settings, no chat: those are off
    first = w.open_menu()
    assert not first.tiles["Set a reminder…"].isEnabled() and not first.tiles["Settings…"].isEnabled()
    assert "Open chat" not in first.tiles
    second = w.open_menu()
    assert not first.isVisible() and second.isVisible()
    assert [type(d).__name__ for d in w.dialogs if d.isVisible()] == ["MenuCard"]
    second.close()


def test_the_menu_and_cards_open_again_after_a_card_closed_and_was_deleted(app, window, tmp_path):
    """A card closes on a click outside (a Popup) or Escape, and WA_DeleteOnClose deletes its C++ object
    a moment later. The next open asked that deleted card isVisible(), which raised, so the second
    right-click did nothing (2026-12-08). The deferred delete is run here, as the event loop runs it."""
    from PySide6.QtCore import QCoreApplication, QEvent
    w = tile_window(window, tmp_path)
    menu = w.open_menu()
    w.open_reminder()
    reminder = w.dialogs[-1]
    menu.close()                                                   # what a click outside does to a Popup
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    again = w.open_menu()                                          # the second right-click: it must open
    assert type(again).__name__ == "MenuCard" and again.isVisible()
    assert [type(d).__name__ for d in w.live_dialogs()] == ["ReminderCard", "MenuCard"]
    reminder.close()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    w.open_reminder()                                              # a card after a deleted card opens too
    assert type(w.dialogs[-1]).__name__ == "ReminderCard" and w.dialogs[-1].isVisible()


def test_a_second_right_click_on_the_companion_shows_the_menu(app, window, tmp_path, at_once):
    """The user, 2026-12-09: right-click the companion, do nothing, right-click it again: nothing. The open
    menu (a Popup) got that press and dropped it: Card's drag handler had replaced Qt's "close on a press
    outside". Now the menu shows beside the companion: the same one, kept open and only moved (closing
    and making a popup again, or activating it again, can make Qt shut it)."""
    from PySide6.QtCore import QCoreApplication, QEvent, Qt
    w = tile_window(window, tmp_path)
    w.contextMenuEvent(None)                                        # the first right-click
    first = live_menus(w)[0]
    on_companion = w.geometry().center()
    assert not first.geometry().contains(on_companion)
    beside = first.pos()
    first.move(first.x() + 300, first.y())                          # the companion walked off meanwhile
    press_on(first, on_companion, Qt.MouseButton.RightButton)       # the second right-click, on the companion
    assert live_menus(w) == [first] and first.isVisible()
    assert first.pos() == beside                                    # back beside the companion
    w.contextMenuEvent(None)                       # a context-menu event for the same click: still that menu
    assert live_menus(w) == [first] and first.isVisible()
    first.close()                                  # a click elsewhere, or Escape, closes it
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    w.contextMenuEvent(None)                       # and the next right-click opens a new one
    again = live_menus(w)
    assert len(again) == 1 and again[0].isVisible()


def test_a_press_outside_the_menu_closes_it_and_one_inside_keeps_it(app, window, tmp_path, at_once):
    from PySide6.QtCore import QPoint, Qt
    w = tile_window(window, tmp_path)
    menu = w.open_menu()
    press_on(menu, menu.geometry().center(), Qt.MouseButton.LeftButton)        # on the menu: it stays
    assert menu.isVisible()
    press_on(menu, w.geometry().center(), Qt.MouseButton.LeftButton)           # a left-click on the companion
    assert not menu.isVisible() and live_menus(w) == []                         # closes, opens nothing
    menu = w.open_menu()
    far = w.geometry().topLeft() - QPoint(400, 400)
    press_on(menu, far, Qt.MouseButton.RightButton)                             # a right-click off the companion
    assert not menu.isVisible() and live_menus(w) == []                         # closes, opens nothing


def test_split_reminder_cases():
    from datetime import datetime
    from red.avatar.actions import describe_delay, split_reminder
    now = datetime(2026, 11, 13, 10, 0)

    def split(text):
        words, when, at = split_reminder(text, now)
        return words, when, at and at.strftime("%d %H:%M")
    assert split("drink water in 10 minutes") == ("drink water", "in 10 minutes", "13 10:10")
    assert split("call mom at 3pm") == ("call mom", "at 3pm", "13 15:00")
    assert split("take pills 15:30") == ("take pills", "15:30", "13 15:30")
    assert split("Remind me to stretch in 1 hour") == ("stretch", "in 1 hour", "13 11:00")
    assert split("in 20 minutes check the oven") == ("check the oven", "in 20 minutes", "13 10:20")
    assert split("pay rent tomorrow 9am") == ("pay rent", "tomorrow 9am", "14 09:00")
    assert split("buy 2 apples") == ("buy 2 apples", "", None)            # no time in it
    assert split("in 5 min") == ("", "in 5 min", "13 10:05")              # a time and no words: the words are missing
    assert split("") == ("", "", None)
    assert describe_delay(datetime(2026, 11, 13, 10, 10), now) == "in 10 minutes"
    assert describe_delay(datetime(2026, 11, 13, 12, 0), now) == "in 2 hours"
    assert describe_delay(datetime(2026, 11, 13, 10, 0, 20), now) == "in a minute"
    assert describe_delay(datetime(2026, 11, 14, 9, 0), now) == "tomorrow"


def test_the_task_and_todo_dialogs(app, window, tmp_path):
    fake = FakeActions(tmp_path)
    w = window.window
    w.actions = fake.real
    w.open_task()
    dialog = w.dialogs[-1]
    dialog.submit()
    assert "task" in dialog.error.text().lower() and dialog.isVisible()
    dialog.text.setText("send the invoice")
    dialog.submit()
    assert [t.text for t in fake.real.list_tasks()] == ["send the invoice"]
    assert w.bubble_text == "Added to your list: send the invoice"
    fake.real.add_task("buy milk")
    w.open_todo()
    todo = w.dialogs[-1]
    app.processEvents()
    assert not todo.empty.isVisible() and todo.rows.count() == 3          # two rows and the stretch
    todo.new.setText("water plants")
    todo.add()
    assert len(fake.real.list_tasks()) == 3 and todo.new.text() == ""
    first = fake.real.list_tasks()[0]
    todo.tick(first.id, True)
    assert fake.real.list_tasks()[0].done
    assert not todo.grab().isNull()
    todo.clear_done()
    assert [t.text for t in fake.real.list_tasks()] == ["buy milk", "water plants"]
    todo.remove(fake.real.list_tasks()[0].id)
    todo.remove(fake.real.list_tasks()[0].id)
    assert fake.real.list_tasks() == [] and todo.empty.isVisible() or not todo.empty.isHidden()
    todo.close()


def test_dialogs_open_next_to_the_companion_and_go_on_escape(app, window, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication, QKeyEvent
    fake = FakeActions(tmp_path)
    w = window.window
    w.actions = fake.real
    w.open_task()
    d = w.dialogs[-1]
    area = QGuiApplication.primaryScreen().availableGeometry()
    assert area.left() <= d.x() and d.x() + d.width() <= area.right() + 1
    assert area.top() <= d.y() and d.y() + d.height() <= area.bottom() + 1
    d.keyPressEvent(QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
    assert not d.isVisible()
