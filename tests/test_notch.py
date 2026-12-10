"""Perch at the notch (2026-12-11): upright at the top centre of the screen, its corners against the top edge;
the eyes stay in the pocket until they're needed, then pop up and glide."""

import json
import os
import random

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from red.avatar import SIZES, blinking  # noqa: E402
from red.avatar.notch import (EMOTION_HOLD, HOVER_STAY, LOOK_EVERY, LOOK_FOR, NOTCH_TOP, STAY_UP, SUNK,  # noqa: E402
                              Eyes, at_notch)
from red.avatar.perch_draw import EYE_CENTRE, EYE_TOP, POSES, Pose, blend, settled  # noqa: E402
from avatar_support import Clock, FakeActions, app, menu_labels, window  # noqa: E402,F401


def run(eyes, clock, seconds, step=0.016):
    """Let the eyes move for `seconds` of the fake clock, frame by frame."""
    for _ in range(round(seconds / step)):
        clock.t += step
        eyes.step()
    return eyes.cur


def awake(clock):
    """Move the clock to a moment that isn't a blink."""
    while blinking(clock.t):
        clock.t += 0.05


@pytest.fixture
def eyes():
    clock = Clock(100.0)
    e = Eyes(clock, random.Random(3))
    e.clock_ = clock
    return e


# --- the eyes: up when needed ------------------------------------------------------------------------

def test_the_eyes_start_sunk_in_the_pocket(eyes):
    assert eyes.cur.rise == SUNK and not eyes.visible()
    run(eyes, eyes.clock_, 2)
    assert not eyes.visible() and eyes.resting(eyes.clock_.t)


@pytest.mark.parametrize("state", ["listening", "thinking", "speaking", "confirm", "error"])
def test_they_pop_up_for_the_voice_loop(eyes, state):
    eyes.set_state(state, "Okay.")
    run(eyes, eyes.clock_, 0.8)
    assert eyes.visible() and eyes.cur.rise > -10            # shy (an error) sits a little lower


def test_the_pop_has_a_little_spring(eyes):
    eyes.set_state("listening")
    goal = at_notch(POSES["listen"]).rise
    highest = max(run(eyes, eyes.clock_, 0.016).rise for _ in range(60))
    assert highest > goal                                       # overshoots...
    run(eyes, eyes.clock_, 1.0)
    assert abs(eyes.cur.rise - goal) < 0.5                      # ...and settles


def test_they_stay_a_moment_then_sink(eyes):
    eyes.set_state("listening")
    run(eyes, eyes.clock_, 0.5)
    eyes.set_state("idle")
    run(eyes, eyes.clock_, STAY_UP - 0.3)
    assert eyes.visible()
    run(eyes, eyes.clock_, 1.5)
    assert not eyes.visible()


def test_a_feeling_keeps_them_up_longer(eyes):
    eyes.set_state("speaking", "I'm so sorry about that.")
    assert eyes.emotion == "sad"
    run(eyes, eyes.clock_, 0.5)
    eyes.set_state("idle")
    run(eyes, eyes.clock_, EMOTION_HOLD - 0.5)
    assert eyes.visible() and eyes.pose_name == "sad"
    run(eyes, eyes.clock_, 1.5)
    assert not eyes.visible()


def test_a_greeting_is_happy(eyes):
    eyes.set_state("speaking", "Hey there!")
    assert eyes.emotion == "happy"
    eyes.step()
    assert eyes.pose_name == "happy_talk_1"


def test_the_mouse_brings_them_up_and_they_watch_it(eyes):
    eyes.hover(True, 1.0)
    run(eyes, eyes.clock_, 0.8)
    assert eyes.visible() and eyes.pose_name == "watch" and eyes.cur.look[0] > 25
    eyes.hover(True, -1.0)
    run(eyes, eyes.clock_, 0.8)
    assert eyes.cur.look[0] < -25
    eyes.hover(False)
    run(eyes, eyes.clock_, HOVER_STAY - 0.2)
    assert eyes.visible()
    run(eyes, eyes.clock_, 1.5)
    assert not eyes.visible()


def test_the_voice_bobs_them(eyes):
    level = [0.0]
    eyes.level = lambda: level[0]
    eyes.set_state("speaking", "Okay, here it is.")
    run(eyes, eyes.clock_, 1.0)
    quiet = eyes.cur.rise
    level[0] = 1.0
    run(eyes, eyes.clock_, 1.0)
    assert eyes.cur.rise > quiet + 3


# --- smooth, and never cut by the screen's edge ------------------------------------------------------

def test_the_eyes_glide_instead_of_jumping(eyes):
    eyes.hover(True, 0.0)
    run(eyes, eyes.clock_, 1.0)
    eyes.hover(True, 1.0)
    steps = []
    for _ in range(40):
        before = eyes.cur.look[0]
        run(eyes, eyes.clock_, 0.016)
        steps.append(eyes.cur.look[0] - before)
    assert max(steps) < 5.0                     # pupils move a few units a frame (34 in all)
    assert sum(steps) > 25


def test_they_glance_around_smoothly_while_up(eyes):
    eyes.set_state("listening")
    run(eyes, eyes.clock_, 0.3)
    eyes.set_state("idle")
    eyes.up_until = float("inf")                # keep them up, as if something were still going on
    eyes.next_glance = eyes.clock_.t + 0.1
    run(eyes, eyes.clock_, 0.3)
    assert eyes.glance in ("look_left", "look_right", "look_up")
    run(eyes, eyes.clock_, LOOK_FOR + 0.1)
    assert eyes.glance is None
    assert LOOK_EVERY[0] - 0.5 <= eyes.next_glance - eyes.clock_.t <= LOOK_EVERY[1]


def test_no_pose_rises_past_the_screen_edge():
    for name, pose in POSES.items():
        fitted = at_notch(replace_rise(pose, pose.rise + 16))     # with the voice's bob on top
        cy = EYE_CENTRE[False][1]
        top = cy - (cy - EYE_TOP) * fitted.scale - fitted.rise
        assert top >= NOTCH_TOP + 5, name


def replace_rise(pose, rise):
    from dataclasses import replace
    return replace(pose, rise=rise)


def test_blend_and_settled():
    a, b = Pose(), Pose(look=(10, 0), lid=(338, 338), blush=1.0)
    half = blend(a, b, 0.5)
    assert half.look == (5, 0) and half.lid == (309, 309) and half.blush == 0.5
    assert not settled(half, b) and settled(blend(a, b, 1.0), b)


def test_they_blink_when_up(eyes):
    eyes.set_state("listening")
    run(eyes, eyes.clock_, 1.0)
    t = eyes.clock_.t
    blink_at = next(t + i / 100 for i in range(1000) if blinking(t + i / 100))
    eyes.clock_.t = blink_at
    assert eyes.step().closed == "line"
    eyes.set_state("idle")
    eyes.up_until = 0
    run(eyes, eyes.clock_, 3)
    eyes.clock_.t = next(eyes.clock_.t + i / 100 for i in range(1000) if blinking(eyes.clock_.t + i / 100))
    assert eyes.drawn(eyes.clock_.t).closed is None             # sunk: nothing to blink


# --- the window ---------------------------------------------------------------------------------------

def screen(app):
    return app.primaryScreen().geometry()


def test_it_sits_at_the_top_centre_of_the_screen(app, window):
    w = window.window
    geo = screen(app)
    assert w.isVisible() and w.notch
    assert w.y() == geo.y()                                              # corners against the top edge
    assert abs((w.x() + w.width() / 2) - (geo.x() + geo.width() / 2)) <= 1  # under the camera


def test_it_is_upright_corners_up_and_eyes_hidden_until_needed(app, window):
    w = window.window
    image = w.grab().toImage()
    mid = image.width() // 2
    assert image.pixelColor(3, 1).alpha() > 60                           # a raised corner at the top
    assert image.pixelColor(mid, 1).alpha() == 0                         # the room between the corners
    assert image.pixelColor(mid, image.height() - 6).alpha() > 60        # the pocket below
    assert not w.eyes.visible()
    w._apply("listening", "")
    for _ in range(60):
        window.clock.t += 0.016
        w.tick()
    awake(window.clock)
    w.tick()
    image = w.grab().toImage()
    top_rows = [image.pixelColor(x, y).alpha() for x in range(5, image.width() - 5) for y in range(2, 6)]
    assert max(top_rows) > 60                                            # the eyes are up between them


def test_it_is_small_and_each_size_is_bigger_than_the_last(app, window):
    w = window.window
    assert w.width() == SIZES["medium"] == 60 and w.height() < w.width()
    widths = []
    for name in ("small", "medium", "large"):
        w.set_size_name(name)
        widths.append(w.width())
        assert w.y() == screen(app).y()
    assert widths == sorted(widths) and len(set(widths)) == 3 and max(widths) <= 80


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


def test_it_rests_when_nothing_happens_and_hurries_when_moving(app, window):
    w = window.window
    for _ in range(10):
        window.clock.t += 0.3
        w.tick()
    assert w.timer.interval() == 200                                    # sunk and still: hardly any work
    w._apply("listening", "")
    window.clock.t += 0.016
    w.tick()
    assert w.timer.interval() == 16                                     # popping up: smooth frames


def test_the_mouse_on_it_brings_the_eyes_up(app, window):
    w = window.window
    w.eyes.hover(True, 0.5)
    for _ in range(60):
        window.clock.t += 0.016
        w.tick()
    assert w.eyes.visible()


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
    assert w.isVisible() and w.eyes.state == "listening"


def test_a_companion_without_a_notch_pocket_shows_its_pictures(app, tmp_path):
    from avatar_support import make_sprites
    from red.avatar import load_sprites, window as win
    sprites = load_sprites(make_sprites(tmp_path / "plain"))
    w = win._window_class()(sprites, clock=Clock(), check_fullscreen=lambda: False)
    try:
        assert w.notch is None and w.frame_name == "peek_idle" and w.width() == SIZES["medium"]
        w._apply("listening", "")
        assert w.frame_name == "peek_listen"
    finally:
        w.close()


def test_a_bad_state_raises_and_close_is_safe_twice(app, window):
    with pytest.raises(ValueError):
        window.set_state("dancing")
    window.close()
    window.close()
    window.set_state("idle")                                            # after close: nothing, no error
