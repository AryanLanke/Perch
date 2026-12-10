"""Perch at the notch (2026-12-11): a small pocket at the top centre of the screen, only the eyes alive."""

import json
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from red.avatar import SIZES, Look, load_sprites, shipped_look  # noqa: E402
from red.avatar.window import EMOTION_HOLD, LOOK_EVERY, LOOK_FOR, notch_frame  # noqa: E402
from avatar_support import AWAKE, FakeActions, app, menu_labels, window  # noqa: E402,F401


def screen(app):
    return app.primaryScreen().geometry()


# --- where and how big -----------------------------------------------------------------------------

def test_it_hangs_at_the_top_centre_of_the_screen(app, window):
    w = window.window
    geo = screen(app)
    assert w.isVisible()
    assert w.y() == geo.y()                                              # flush with the top edge
    assert abs((w.x() + w.width() / 2) - (geo.x() + geo.width() / 2)) <= 1  # under the camera


def test_it_is_small_and_each_size_is_bigger_than_the_last(app, window):
    w = window.window
    assert w.width() == SIZES["medium"] == 60
    widths = []
    for name in ("small", "medium", "large"):
        w.set_size_name(name)
        widths.append(w.width())
        assert abs((w.x() + w.width() / 2) - (screen(app).x() + screen(app).width() / 2)) <= 1
    assert widths == sorted(widths) and len(set(widths)) == 3
    assert max(widths) <= 80


def test_the_size_is_saved_and_comes_back(app, window, tmp_path):
    w = window.window
    w.set_size_name("small")
    saved = json.loads((tmp_path / "spot.json").read_text())
    assert saved["size"] == "small" and saved["companion"] == "perch"
    from red.avatar import window as win
    again = win._window_class()(w.sprites, state_file=tmp_path / "spot.json", check_fullscreen=lambda: False)
    try:
        assert again.size_name == "small" and again.width() == SIZES["small"]
    finally:
        again.close()


def test_a_size_picked_in_the_app_is_followed(app, window, tmp_path):
    w = window.window
    state = tmp_path / "spot.json"
    state.write_text(json.dumps({"size": "large", "x": 5}))
    os.utime(state, ns=(10**18, 10**18))                               # a stamp the window hasn't seen
    w._slow_checks()
    assert w.size_name == "large" and w.width() == SIZES["large"]


def test_perchs_own_pictures_have_the_notch_set():
    sprites = load_sprites(shipped_look("perch"))
    assert "top" in sprites.sizes and "body" not in sprites.sizes      # no drag pictures now
    for name in ("top_idle", "top_idle_blink", "top_talk_1", "top_talk_2", "top_listen", "top_think",
                 "top_happy", "top_sad", "top_look_left", "top_look_right", "top_look_up"):
        assert sprites.has(name), name
    for gone in ("top_sleep", "top_wave_1", "top_yawn"):                # effects not drawn at the notch
        assert not sprites.has(gone), gone


# --- the eyes --------------------------------------------------------------------------------------

def have(*names):
    return set(names).__contains__


def test_notch_frames_come_from_the_top_set():
    top = have("top_idle", "top_listen", "top_talk_1", "top_happy")
    assert notch_frame(Look(), AWAKE, top) == "top_idle"
    assert notch_frame(Look(state="listening"), AWAKE, top) == "top_listen"
    assert notch_frame(Look(state="sleeping"), AWAKE, top) == "top_idle"           # no sleep at the notch
    assert notch_frame(Look(state="greeting"), AWAKE, top) == "top_idle"           # no waving either
    assert notch_frame(Look(dragging=True), AWAKE, top) == "top_idle"
    assert notch_frame(Look(), AWAKE, have("peek_idle")) == "peek_idle"           # no top set: the peek one


def test_it_blinks(app, window):
    w = window.window
    from red.avatar import blinking
    blink_at = next(t / 100 for t in range(1000) if blinking(t / 100))
    window.clock.t = blink_at
    w.next_glance = float("inf")
    w.tick()
    assert w.frame_name == "top_idle_blink"
    window.clock.t = AWAKE
    w.tick()
    assert w.frame_name == "top_idle"


def test_it_glances_around_now_and_then(app, window):
    w = window.window
    window.clock.t = 1000.5
    w.next_glance = 1000.0
    w.tick()
    assert w.frame_name in ("top_look_left", "top_look_right", "top_look_up")
    window.clock.t += LOOK_FOR + 0.01
    w.tick()
    assert w.frame_name in ("top_idle", "top_idle_blink")
    assert LOOK_EVERY[0] <= w.next_glance - window.clock.t <= LOOK_EVERY[1]


def test_the_eyes_bob_with_the_voice_and_keep_the_feeling_a_while(app, window):
    w = window.window
    window.clock.t = 200.5
    w._apply("speaking", "I'm so sorry about that.")
    assert w.look.emotion == "sad"
    w.meter.level = lambda: 0.9
    w.tick()
    assert w.frame_name.startswith("top_sad")
    w._apply("idle", "")
    w.tick()
    assert w.frame_name == "top_sad"                                      # the feeling stays...
    window.clock.t += EMOTION_HOLD + 0.1
    w.next_glance = float("inf")
    w.tick()
    assert w.frame_name in ("top_idle", "top_idle_blink")                 # ...then goes


def test_a_greeting_is_a_happy_look_not_a_wave(app, window):
    w = window.window
    window.clock.t = 300.5
    w._apply("speaking", "Hey there!")
    assert w.look.emotion == "happy" and w.look.state == "speaking"


def test_listening_and_thinking(app, window):
    w = window.window
    window.clock.t = 400.5
    w._apply("listening", "")
    assert w.frame_name == "top_listen"
    w._apply("thinking", "")
    assert w.frame_name == "top_think"


# --- click, menu, summon, full screen ------------------------------------------------------------------

def test_a_click_opens_the_chat(app, window):
    opened = []
    window.on_click = lambda: opened.append(True)
    window.window.click()
    assert opened == [True]
    window.on_click = lambda: 1 / 0                                      # a failing chat never breaks it
    window.window.click()


def test_the_menu_has_no_old_effects(app, window, tmp_path):
    w = window.window
    w.on_click = lambda: None
    w.actions = FakeActions(tmp_path).real
    w.on_settings = lambda: None
    w.on_conversation = lambda: True
    labels = menu_labels(w.build_menu())
    assert labels == ["Talk to me", "Talk", "Open chat", "Set a reminder…", "Add a task…", "To-do list…",
                      "Play music", "Size", "Microphone off", "Settings…", "Hide", "Quit Perch"]
    for gone in ("Move", "Switch companion", "Sleep", "Quiet mode", "Tuck away"):
        assert gone not in labels
    w._on_conv("conversation", True)
    assert menu_labels(w.build_menu())[0] == "Zip it (stop listening)"


def test_the_menu_card_opens_and_music_says_so_in_the_tooltip(app, window, tmp_path):
    w = window.window
    w.actions = FakeActions(tmp_path).real
    card = w.show_menu()
    assert card.isVisible()
    card.close()
    w.play_music()
    assert w.toolTip() == "Putting on a song."


def test_the_microphone_menu(app, window):
    w = window.window
    calls = []
    w.on_mic = calls.append
    w.toggle_mic()
    assert calls == [True] and w.muted
    w.toggle_mic()
    assert calls == [True, False] and not w.muted


def test_summon_hides_and_brings_it_back(app, window):
    w = window.window
    w.summon()
    assert not w.isVisible()
    w.summon()
    assert w.isVisible() and w.y() == screen(app).y()


def test_it_hides_for_a_full_screen_app_and_comes_back(app, window):
    w = window.window
    full = [True]
    w.check_fullscreen = lambda: full[0]
    w._slow_checks()
    assert not w.isVisible() and w.hidden_for_fullscreen
    w._apply("speaking", "Hello")
    assert not w.isVisible()                                            # not over the game, even talking
    full[0] = False
    w._slow_checks()
    assert w.isVisible()


def test_hey_perch_brings_a_hidden_perch_back(app, window):
    w = window.window
    w.hide()
    window.set_state("listening")
    app.processEvents()
    assert w.isVisible()


def test_a_bad_state_raises_and_close_is_safe_twice(app, window):
    with pytest.raises(ValueError):
        window.set_state("dancing")
    window.close()
    window.close()
    window.set_state("idle")                                            # after close: nothing, no error
