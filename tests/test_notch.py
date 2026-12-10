"""Perch at the notch (2026-12-11): upright at the top centre of the screen, its corners against the top edge,
its eyes always out: calm, rare glances, watching the cursor for a few seconds after the mouse visits."""

import json
import math
import os
import random
from dataclasses import replace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from red.avatar import SIZES, blinking  # noqa: E402
from red.avatar.notch import (BLINK_EVERY, EMOTION_HOLD, LOOK_EVERY, LOOK_FOR, NOTCH_TOP, REST,  # noqa: E402
                              TUCK_AFTER, TUCK_SECONDS, WATCH_AFTER, WATCH_DWELL, Eyes, at_notch,
                              look_toward)
from red.avatar.perch_draw import EYE_CENTRE, EYE_TOP, POSES, Pose, blend, settled  # noqa: E402
from avatar_support import Clock, FakeActions, app, menu_labels, window  # noqa: E402,F401


def run(eyes, clock, seconds, step=0.016):
    """Let the eyes move for `seconds` of the fake clock, frame by frame."""
    for _ in range(round(seconds / step)):
        clock.t += step
        eyes.step()
    return eyes.cur


def awake(clock, eyes=None):
    """Move the clock to a moment that isn't a blink."""
    while blinking(clock.t) or (eyes is not None and eyes.blinking(clock.t)):
        clock.t += 0.05


@pytest.fixture
def eyes():
    clock = Clock(100.0)
    e = Eyes(clock, random.Random(3))
    e.clock_ = clock
    return e


# --- the eyes: always out, mostly resting ---------------------------------------------------------------

def test_the_eyes_are_always_out_and_mostly_rest(eyes):
    assert eyes.cur == REST and eyes.cur.rise == 0
    eyes.next_glance = float("inf")
    run(eyes, eyes.clock_, 10)
    assert eyes.cur.rise == pytest.approx(0, abs=0.01) and eyes.still() and eyes.pose_name == "idle"


def test_glances_are_rare(eyes):
    assert LOOK_EVERY[0] >= 20                           # never every few seconds: it would distract
    seen, t_end = 0, eyes.clock_.t + 600
    last = None
    while eyes.clock_.t < t_end:
        eyes.clock_.t += 0.25
        eyes.last_activity = eyes.clock_.t                # out on screen the whole time (no tucking away)
        eyes.step()
        if eyes.glance and eyes.glance != last:
            seen += 1
        last = eyes.glance
    assert 600 / LOOK_EVERY[1] - 2 <= seen <= 600 / LOOK_EVERY[0] + 1


def test_a_glance_glides_and_comes_back(eyes):
    eyes.next_glance = eyes.clock_.t
    eyes.rng = random.Random(1)
    eyes.step()
    glance = eyes.glance
    assert glance in ("look_left", "look_right", "look_up")
    steps = []
    for _ in range(30):
        before = eyes.cur.look
        run(eyes, eyes.clock_, 0.016)
        steps.append(math.dist(before, eyes.cur.look))
    assert max(steps) < 4.0 and sum(steps) > 15          # a glide, a few units a frame
    run(eyes, eyes.clock_, LOOK_FOR + 1.5)
    assert eyes.glance is None and math.dist(eyes.cur.look, REST.look) < 1


@pytest.mark.parametrize("state", ["listening", "thinking", "speaking", "confirm"])
def test_they_rise_a_little_for_the_voice_loop(eyes, state):
    eyes.set_state(state, "Okay.")
    run(eyes, eyes.clock_, 1.0)
    assert eyes.cur.rise > 1


def test_a_feeling_stays_a_while_after_the_reply(eyes):
    eyes.set_state("speaking", "I'm so sorry about that.")
    assert eyes.emotion == "sad"
    run(eyes, eyes.clock_, 0.5)
    eyes.set_state("idle")
    run(eyes, eyes.clock_, EMOTION_HOLD - 0.5)
    assert eyes.pose_name == "sad"
    run(eyes, eyes.clock_, 1.0)
    assert eyes.pose_name in ("idle", "look_left", "look_right", "look_up")


def test_a_greeting_is_happy(eyes):
    eyes.set_state("speaking", "Hey there!")
    assert eyes.emotion == "happy"
    eyes.step()
    assert eyes.pose_name == "happy_talk_1"


def test_the_voice_bobs_them(eyes):
    level = [0.0]
    eyes.level = lambda: level[0]
    eyes.set_state("speaking", "Okay, here it is.")
    run(eyes, eyes.clock_, 1.0)
    quiet = eyes.cur.rise
    level[0] = 1.0
    run(eyes, eyes.clock_, 1.0)
    assert eyes.cur.rise > quiet + 3


# --- watching the cursor ---------------------------------------------------------------------------------

def test_look_toward_turns_the_pupils_to_the_point():
    assert look_toward(0, 0) == (0.0, 0.0)
    right = look_toward(400, 0)
    assert right[0] > 30 and abs(right[1]) < 0.01
    left_down = look_toward(-300, 300)
    assert left_down[0] < -20 and left_down[1] > 4
    near = look_toward(40, 0)
    assert 0 < near[0] < right[0]                        # a cursor close by gets a smaller turn


def test_the_mouse_makes_it_watch_the_cursor_anywhere_for_a_few_seconds(eyes):
    eyes.next_glance = float("inf")
    assert not eyes.watching()
    eyes.hover(True)
    eyes.cursor(0, 30)
    run(eyes, eyes.clock_, WATCH_DWELL + 0.1)
    assert eyes.watching() and eyes.pose_name == "watch"
    eyes.hover(False)                                    # the mouse goes off somewhere else...
    eyes.cursor(-600, 300)
    run(eyes, eyes.clock_, 1.0)
    assert eyes.cur.look[0] < -25                        # ...and the eyes follow it there
    eyes.cursor(700, 200)
    run(eyes, eyes.clock_, 1.0)
    assert eyes.cur.look[0] > 25
    run(eyes, eyes.clock_, WATCH_AFTER - 2.0 + 0.3)
    assert not eyes.watching()
    run(eyes, eyes.clock_, 1.5)
    assert eyes.pose_name == "idle" and math.dist(eyes.cur.look, REST.look) < 1   # back to normal


def test_the_mouse_just_passing_by_does_nothing(eyes):
    eyes.next_glance = float("inf")
    eyes.hover(True)
    eyes.cursor(-600, 300)
    run(eyes, eyes.clock_, WATCH_DWELL - 0.2)
    assert not eyes.watching() and eyes.pose_name == "idle"
    eyes.hover(False)
    run(eyes, eyes.clock_, 1.0)
    assert not eyes.watching() and math.dist(eyes.cur.look, REST.look) < 1


def test_the_voice_loop_wins_over_watching(eyes):
    eyes.hover(True)
    eyes.set_state("listening")
    eyes.step()
    assert eyes.pose_name == "listen"


# --- smooth, and never cut by the screen's edge ------------------------------------------------------

def test_no_pose_rises_past_the_screen_edge():
    for name, pose in POSES.items():
        fitted = at_notch(replace(pose, rise=pose.rise + 16))   # with the voice's bob on top
        cy = EYE_CENTRE[False][1]
        top = cy - (cy - EYE_TOP) * fitted.scale - fitted.rise
        assert top >= NOTCH_TOP + 5, name


def test_blend_and_settled():
    a, b = Pose(), Pose(look=(10, 0), lid=(338, 338), blush=1.0)
    half = blend(a, b, 0.5)
    assert half.look == (5, 0) and half.lid == (309, 309) and half.blush == 0.5
    assert not settled(half, b) and settled(blend(a, b, 1.0), b)


def test_a_blink_is_the_lid_sliding_down_and_up_never_a_jump(eyes):
    eyes.next_glance = float("inf")
    eyes.blink_at = eyes.clock_.t + 0.1
    lids, shapes = [], set()
    for _ in range(60):
        eyes.clock_.t += 0.016
        pose = eyes.step()
        shapes.add(pose.closed)
        lids.append(pose.lid[0] if pose.lid else 280.0)
    assert shapes == {None}                                  # the eye keeps its shape: no swap to a line
    assert max(lids) > 390                                   # shut for a moment...
    assert lids[0] == lids[-1] == 280.0                      # ...open before and after
    assert max(abs(a - b) for a, b in zip(lids, lids[1:])) < 25   # in small steps, not one jump


def test_blinks_are_rare(eyes):
    assert BLINK_EVERY[0] >= 45                              # about once a minute (the owner's choice)
    eyes.next_glance = float("inf")
    starts, was = 0, False
    for _ in range(round(300 / 0.02)):
        eyes.clock_.t += 0.02
        now = eyes.blinking(eyes.clock_.t)
        eyes.step()
        starts += now and not was
        was = now
    assert 300 / BLINK_EVERY[1] - 1 <= starts <= 300 / BLINK_EVERY[0] + 1


# --- tucking away --------------------------------------------------------------------------------------

def test_a_quiet_minute_tucks_it_away_smoothly(eyes):
    eyes.next_glance = float("inf")
    run(eyes, eyes.clock_, TUCK_AFTER - 1, step=0.25)
    assert eyes.tuck() == 0
    run(eyes, eyes.clock_, 0.99)
    assert eyes.tuck() == 0
    steps = []
    for _ in range(round(TUCK_SECONDS / 0.016) + 5):
        before = eyes.tuck()
        run(eyes, eyes.clock_, 0.016)
        steps.append(eyes.tuck() - before)
    assert eyes.tuck() == 1 and eyes.away()
    assert max(steps) < 0.1                                  # a slide, not a jump
    assert steps[0] < steps[len(steps) // 2]                 # eased: slow at the start


def test_the_mouse_brings_it_back_and_holds_it(eyes):
    run(eyes, eyes.clock_, TUCK_AFTER + 2, step=0.25)
    assert eyes.away()
    eyes.hover(True)
    run(eyes, eyes.clock_, TUCK_SECONDS + 0.1)
    assert eyes.tuck() == 0
    run(eyes, eyes.clock_, TUCK_AFTER + 5, step=0.25)
    assert eyes.tuck() == 0                                  # never tucks while the mouse is on it
    eyes.hover(False)                                        # it watches the cursor a few seconds more...
    run(eyes, eyes.clock_, TUCK_AFTER + WATCH_AFTER - 2, step=0.25)
    assert eyes.tuck() == 0                                  # ...then a fresh minute
    run(eyes, eyes.clock_, 3)
    assert eyes.away()


@pytest.mark.parametrize("state", ["listening", "speaking", "thinking"])
def test_the_voice_loop_brings_it_back(eyes, state):
    run(eyes, eyes.clock_, TUCK_AFTER + 2, step=0.25)
    assert eyes.away()
    eyes.set_state(state, "Hi")
    run(eyes, eyes.clock_, TUCK_SECONDS + 0.1)
    assert eyes.tuck() == 0


# --- the window ---------------------------------------------------------------------------------------

def screen(app):
    return app.primaryScreen().geometry()


def test_it_sits_at_the_top_centre_of_the_screen(app, window):
    w = window.window
    geo = screen(app)
    assert w.isVisible() and w.notch
    assert w.y() == geo.y()                                              # corners against the top edge
    assert abs((w.x() + w.width() / 2) - (geo.x() + geo.width() / 2)) <= 1  # under the camera


def test_it_is_upright_corners_up_and_eyes_out(app, window):
    w = window.window
    awake(window.clock, w.eyes)
    w.tick()
    image = w.grab().toImage()
    mid = image.width() // 2
    assert image.pixelColor(3, 1).alpha() > 60                           # a raised corner at the top
    assert image.pixelColor(mid, 1).alpha() == 0                         # the room between the corners
    assert image.pixelColor(mid, image.height() - 6).alpha() > 60        # the pocket below
    eye_rows = [image.pixelColor(x, y).alpha() for x in range(8, mid - 4) for y in range(3, 8)]
    assert max(eye_rows) > 60                                            # the eyes are out between them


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


def test_it_works_little_when_still_and_hurries_when_moving(app, window):
    w = window.window
    w.eyes.next_glance = float("inf")
    for _ in range(10):
        window.clock.t += 0.3
        w.tick()
    assert w.timer.interval() == 50                                     # still: only blinks to show
    w._apply("listening", "")
    window.clock.t += 0.016
    w.tick()
    assert w.timer.interval() == 16                                     # moving: smooth frames


def test_hovering_makes_the_eyes_follow_the_cursor_on_the_screen(app, window):
    from PySide6.QtCore import QPoint
    w = window.window
    w.eyes.next_glance = float("inf")
    w.eyes.hover(True)
    window.clock.t += WATCH_DWELL + 0.1                                 # rested on it...
    w.eyes.hover(False)                                                 # ...then left
    centre = w.mapToGlobal(QPoint(w.width() // 2, w.height() // 2))
    w.cursor_pos = lambda: QPoint(centre.x() - 700, centre.y() + 300)    # far down to the left
    for _ in range(60):
        window.clock.t += 0.016
        w.tick()
    assert w.eyes.pose_name == "watch" and w.eyes.cur.look[0] < -25
    assert w.timer.interval() == 16
    window.clock.t += WATCH_AFTER
    for _ in range(90):
        window.clock.t += 0.016
        w.tick()
    assert w.eyes.pose_name == "idle" and w.eyes.cur.look[0] > -1       # back to normal


def test_tucked_away_it_leaves_a_sliver_at_the_top(app, window):
    w = window.window
    window.clock.t += TUCK_AFTER + 1
    for _ in range(60):
        window.clock.t += 0.016
        w.tick()
    assert w.eyes.away() and w.tuck_offset() == w.height() - 5
    assert w.timer.interval() == 250                                    # away and still: hardly any work
    image = w.grab().toImage()
    mid = image.width() // 2
    assert image.pixelColor(mid, 2).alpha() > 60                        # the pocket's bottom, still there
    assert max(image.pixelColor(mid, y).alpha() for y in range(8, image.height())) == 0   # the rest is gone
    w.summon()                                                          # the hotkey brings it out
    for _ in range(60):
        window.clock.t += 0.016
        w.tick()
    assert w.tuck_offset() == 0 and w.isVisible()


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
