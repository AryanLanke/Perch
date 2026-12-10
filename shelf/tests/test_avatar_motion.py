"""Moving the companion: pick up and drop, hanging from the top, tucking away, cut frames, blending."""

import json
import numpy as np
import os
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from red import avatar
from red.avatar import load_sprites
from red.config import load_settings
from avatar_support import Clock, _audit, app, flag_frames, make_sprites, window  # noqa: F401

# Written for several companions with Milo on duty: run in that world (tests/conftest.py with_shelf).
pytestmark = pytest.mark.usefixtures("with_shelf")



def test_click_opens_chat(window):
    from PySide6.QtCore import QPointF
    clicked = []
    window.on_click = lambda: clicked.append(True)
    w = window.window
    w.press(QPointF(10, 10))
    w.move(QPointF(12, 11))                   # a wobble, not a pickup
    w.release(QPointF(12, 11))
    assert clicked == [True]
    assert not w.look.dragging


def test_pick_up_carry_and_drop(window, tmp_path):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QGuiApplication
    w = window.window
    area = QGuiApplication.primaryScreen().availableGeometry()
    start = QPointF(area.center().x(), area.bottom() - 20)
    w.press(start)
    w.move(start + QPointF(40, -200))
    assert w.look.dragging
    assert w.frame_name.startswith("body_") or (w.tick() or w.frame_name.startswith("body_"))
    assert len(window.played) == 1 and "pickup" in window.played[0].name
    w.move(start + QPointF(-160, -300))
    assert not w.grab().isNull()
    w.release(start + QPointF(-160, -300))
    assert w.look.falling and "drop" in window.played[-1].name
    for _ in range(200):
        window.clock.t += 1 / 30
        w.tick()
        if not w.look.falling:
            break
    assert not w.look.falling
    assert w.side == "edge"                                # let go mid-screen: the bottom edge
    assert w.x_center == pytest.approx(start.x() - 160, abs=2)
    assert w.geometry().bottom() == area.bottom()
    assert json.loads((tmp_path / "spot.json").read_text())["x"] == pytest.approx(w.x_center)


def test_hangs_upside_down_from_the_top(window):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QGuiApplication
    w = window.window
    area = QGuiApplication.primaryScreen().availableGeometry()
    start = QPointF(area.center().x(), area.bottom() - 20)
    w.press(start)
    w.move(QPointF(area.center().x() + 100, area.top() + 30))
    w.release(QPointF(area.center().x() + 100, area.top() + 30))
    assert w.side == "top" and not w.look.falling          # it grabs the edge: no fall
    assert w.geometry().top() == area.top()
    assert w.x_center == pytest.approx(area.center().x() + 100, abs=2)
    window.clock.t += 2
    w._apply("speaking", "Sorry, I couldn't find that file.")
    window.clock.t += 3
    w.tick()
    assert w.frame_name.startswith("top_")
    assert not w.grab().isNull()                           # bubble and tear drawn below the head


def test_little_animations(window, monkeypatch):
    from PySide6.QtCore import QPointF
    from red.avatar import window as win
    monkeypatch.setattr(win, "hover_look", lambda rng, last=None: "smile")
    w = window.window
    w.enterEvent(None)
    assert "hop" in w.anims and w.timer.interval() == 33   # hover: a hop, drawn fast
    assert not w.grab().isNull()
    window.clock.t += 5
    w.tick()
    assert not w.animating(window.clock.t)
    w.press(QPointF(500, 500))
    w.move(QPointF(520, 300))
    assert "pop" in w.anims                                # picked up: a springy stretch
    assert not w.grab().isNull()
    window.clock.t += avatar.SLEEP_AFTER_SECONDS + 10
    w.release(QPointF(520, 300))
    for _ in range(300):
        window.clock.t += 1 / 30
        w.tick()
        if not w.look.falling:
            break
    assert w.anims["land"] == pytest.approx(window.clock.t, abs=0.1)     # landed: a squash
    w.look.state = "sleeping"
    w.enterEvent(None)
    assert "jolt" in w.anims                               # woken up: startled


def test_dropped_near_a_side_low_down_goes_into_the_corner(window):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QGuiApplication
    w = window.window
    area = QGuiApplication.primaryScreen().availableGeometry()
    start = QPointF(area.center().x(), area.bottom() - 20)
    w.press(start)
    w.move(QPointF(area.left() + 40, area.bottom() - 60))
    w.release(QPointF(area.left() + 40, area.bottom() - 60))
    for _ in range(300):
        window.clock.t += 1 / 30
        w.tick()
        if not w.look.falling:
            break
    assert w.side == "left" and w.side_y is None
    assert w.geometry().left() == area.left()
    assert w.geometry().bottom() == area.bottom()
    assert w.frame_name == "cornerL_notice"


@pytest.mark.parametrize("side", ["left", "right"])
def test_dropped_on_a_side_edge_it_stays_at_that_height(window, side):
    """B-2: anywhere on the left and right edges, not only the corners; the spot is saved."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QGuiApplication
    w = window.window
    area = QGuiApplication.primaryScreen().availableGeometry()
    x = area.left() + 40 if side == "left" else area.right() - 40
    w.press(QPointF(area.center().x(), area.bottom() - 20))
    drop = QPointF(x, area.top() + 260)
    w.move(drop)
    w.release(drop)
    assert not w.look.falling                                  # it holds the edge: no falling
    assert w.side == side and w.side_y == pytest.approx(drop.y())
    assert w.on_side_edge
    assert w.geometry().top() + 190 == pytest.approx(drop.y(), abs=1)      # BUBBLE_SPACE above the picture
    assert (w.geometry().left() == area.left()) if side == "left" else (w.geometry().right() == area.right())
    window.clock.t += 1
    w.tick()
    assert w.frame_name.startswith("cornerL_" if side == "left" else "cornerR_")
    w.grab()                                                   # draws with the faded bottom, no error
    saved = json.loads((w.state_file).read_text())
    assert saved["side"] == side and saved["y"] == pytest.approx(drop.y())


def test_the_side_spot_survives_a_restart_and_a_named_place_clears_it(window, tmp_path):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QGuiApplication
    from red.avatar import window as win
    w = window.window
    area = QGuiApplication.primaryScreen().availableGeometry()
    w.press(QPointF(area.center().x(), area.bottom() - 20))
    drop = QPointF(area.right() - 30, area.top() + 250)
    w.move(drop)
    w.release(drop)
    again = win.CompanionOverlay(load_sprites(tmp_path / "models" / "companion" / "red"),
                                 models_dir=tmp_path / "models", state_file=tmp_path / "spot.json",
                                 voice="af_heart", clock=window.clock, check_fullscreen=lambda: False)
    try:
        assert again.window.side == "right" and again.window.side_y == pytest.approx(drop.y())
        assert again.window.geometry().top() == w.geometry().top()
    finally:
        again.close()
    w.place("right")                                           # the menu's "bottom right corner"
    assert w.side_y is None and not w.on_side_edge
    assert w.geometry().bottom() == area.bottom()
    assert json.loads(w.state_file.read_text())["y"] is None


@pytest.mark.parametrize("side", ["edge", "left", "right", "top", "top-left", "top-right"])
def test_tuck_away_shrinks_to_a_thin_bar_on_its_edge(window, side):
    """B-3: a thin bar on the screen edge it sits at; nothing else of the window is left."""
    from PySide6.QtGui import QGuiApplication
    from red.avatar.window import TUCK_LENGTH, TUCK_THICK
    w = window.window
    area = QGuiApplication.primaryScreen().availableGeometry()
    w.place(side)
    w.tuck_away()
    g = w.geometry()
    assert w.tucked and sorted((g.width(), g.height())) == [TUCK_THICK, TUCK_LENGTH]
    assert g.height() == TUCK_THICK                              # along the bottom or top edge
    assert (g.top() == area.top()) if side.startswith("top") else (g.bottom() == area.bottom())
    if side in ("left", "top-left"):
        assert g.left() == area.left()
    if side in ("right", "top-right"):
        assert g.right() == area.right()
    w.grab()                                                     # draws the bar
    assert json.loads(w.state_file.read_text())["tucked"] is True


def test_tucked_on_a_side_edge_it_is_a_bar_down_the_edge(window):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QGuiApplication
    from red.avatar.window import TUCK_LENGTH, TUCK_THICK
    w = window.window
    area = QGuiApplication.primaryScreen().availableGeometry()
    w.press(QPointF(area.center().x(), area.bottom() - 20))
    drop = QPointF(area.right() - 30, area.top() + 250)
    w.move(drop)
    w.release(drop)
    w.tuck_away()
    g = w.geometry()
    assert (g.width(), g.height()) == (TUCK_THICK, TUCK_LENGTH)
    assert g.right() == area.right() and g.top() == round(drop.y())


def test_the_mouse_resting_on_the_bar_brings_it_back_but_passing_over_does_not(window):
    from red.avatar.window import TUCK_HOVER_SECONDS
    w = window.window
    w.tuck_away()
    w.enterEvent(None)
    window.clock.t += TUCK_HOVER_SECONDS / 3
    w.tick()
    assert w.tucked
    w.leaveEvent(None)                                           # just passing over
    window.clock.t += 1
    w.tick()
    assert w.tucked
    w.enterEvent(None)
    window.clock.t += TUCK_HOVER_SECONDS + 0.05
    w.tick()
    assert not w.tucked and "slide_in" in w.anims and "greeting" in w.until     # it slides out and waves
    assert w.geometry().height() > 100
    assert json.loads(w.state_file.read_text())["tucked"] is False


def test_a_click_its_name_the_hotkey_or_a_note_bring_it_back(window):
    w = window.window
    clicked = []
    w.on_click = lambda: clicked.append(1)
    from PySide6.QtCore import QPointF
    w.tuck_away()
    w.press(QPointF(5, 5))
    w.release(QPointF(5, 5))
    assert not w.tucked and clicked == []                        # the click brought it back, nothing else
    w.tuck_away()
    w._apply("listening", "")                                    # "Hey Milo" / its name: the wake check
    assert not w.tucked and "slide_in" in w.anims
    w.tuck_away()
    w.summon()                                                   # the summon hotkey
    assert not w.tucked and "slide_in" in w.anims
    w.tuck_away()
    w.show_note("Drink some water.")
    assert not w.tucked and w.bubble_text == "Drink some water."
    w.tuck_away()
    w._on_said("Hello there.")                                   # anything it says
    assert not w.tucked


def test_a_tucked_companion_is_not_picked_up_and_stays_tucked_over_a_restart(window, tmp_path):
    from PySide6.QtCore import QPointF
    from red.avatar import window as win
    w = window.window
    w.tuck_away()
    w.press(QPointF(5, 5))
    w.move(QPointF(300, 300))
    assert not w.look.dragging
    w.press_at = None
    again = win.CompanionOverlay(load_sprites(tmp_path / "models" / "companion" / "red"),
                                 models_dir=tmp_path / "models", state_file=tmp_path / "spot.json",
                                 voice="af_heart", clock=window.clock, check_fullscreen=lambda: False)
    try:
        assert again.window.tucked and again.window.geometry().height() == 10
    finally:
        again.close()


def test_the_menu_has_tuck_away(window):
    w = window.window
    menu = w.build_menu()
    names = [a.text() for a in menu.actions()]
    assert "Tuck away" in names and names.index("Tuck away") < names.index("Hide")
    next(a for a in menu.actions() if a.text() == "Tuck away").trigger()
    assert w.tucked


def test_a_cut_frame_is_replaced_by_a_whole_one(tmp_path):
    folder = flag_frames(make_sprites(tmp_path / "red"), {"peek_wave_2", "peek_stretch", "peek_wave_3"})
    sprites = load_sprites(folder)
    assert sprites.frames["peek_wave_2"].cut and not sprites.frames["peek_wave_1"].cut
    assert avatar.uncut(sprites, "peek_wave_1") == "peek_wave_1"
    assert avatar.uncut(sprites, "peek_wave_2") == "peek_wave_1"        # the same movement, a whole frame
    assert avatar.uncut(sprites, "peek_stretch") == "peek_idle"          # nothing like it: the idle frame
    assert avatar.uncut(sprites, "peek_nothing") == "peek_nothing"
    carried = load_sprites(flag_frames(make_sprites(tmp_path / "carried"), {"body_drag_fun"}))
    assert avatar.uncut(carried, "body_drag_fun") == "body_drag_1"        # a body has no idle frame: its first pose
    assert avatar.uncut(load_sprites(flag_frames(make_sprites(tmp_path / "all"), {"peek_idle", "peek_stretch"})),
                        "peek_stretch") == "peek_stretch"                  # nothing whole to put there: it is left


def test_the_window_never_shows_a_cut_frame_nor_starts_an_idle_action_that_needs_one(window, tmp_path, monkeypatch):
    from red.avatar import idle
    w = window.window
    for name in ("cornerR_wave_2", "cornerR_stretch"):
        object.__setattr__(w.sprites.frames[name], "cut", True)
    w.place("right")
    seen = set()
    w.look.state = "idle"
    w.until["greeting"] = window.clock.t + 3.0
    for i in range(24):                                        # a greeting: wave_1, 2, 3, 2 ...
        window.clock.t += 0.08
        w.tick()
        seen.add(w.frame_name)
    assert "cornerR_wave_2" not in seen and {"cornerR_wave_1", "cornerR_wave_3"} <= seen
    w.until.clear()
    w.script = None
    assert w.start_idle("stretch") is False and w.script is None        # its frame is cut: never started
    object.__setattr__(w.sprites.frames["cornerR_stretch"], "cut", False)
    window.clock.t += 100
    w.last_activity = window.clock.t
    assert w.start_idle("stretch") is True


def test_a_big_head_move_between_frames_is_blended_not_snapped(tmp_path, app, monkeypatch):
    from red.avatar import window as win
    monkeypatch.setattr(win, "play_clip", lambda p: None)
    folder = flag_frames(make_sprites(tmp_path / "models" / "companion" / "red"),
                         heads={"peek_sleep": [50, 70], "cornerR_sleep": [30, 70]})
    clock = Clock()
    overlay = win.CompanionOverlay(load_sprites(folder), models_dir=tmp_path / "models",
                                   state_file=tmp_path / "spot.json", voice="af_heart", clock=clock,
                                   check_fullscreen=lambda: False)
    try:
        w = overlay.window
        clock.t += 10
        w.tick()
        idle_name = w.frame_name
        w.look.state = "sleeping"
        w.tick()
        assert w.frame_name.endswith("_sleep") and w.blend == (idle_name, clock.t)
        clock.t += win.BLEND_SECONDS / 2
        w.grab()                                               # mid-blend: both pictures, no error
        assert w.blend is not None
        clock.t += win.BLEND_SECONDS
        w.grab()
        assert w.blend is None
        w.look.state = "idle"
        w.tick()                                               # waking up: the other way, blended too
        assert w.blend is not None
        w.blend = None
        w.look.state = "idle"
        w.tick()
        assert w.blend is None                                 # a frame that doesn't move the head isn't
    finally:
        overlay.close()


def test_the_audit_flags_a_cut_hand_but_not_a_cut_sleeve(tmp_path):
    from PIL import Image
    audit = _audit()
    skin = np.array([250.0, 225.0, 200.0])
    hand, sleeve = tmp_path / "hand.png", tmp_path / "sleeve.png"
    for path, colour in ((hand, (250, 225, 200, 255)), (sleeve, (30, 30, 35, 255))):
        im = Image.new("RGBA", (40, 40), (0, 0, 0, 0))
        im.paste(Image.new("RGBA", (6, 12), colour), (34, 10))     # runs off the right border
        im.save(path)
    assert audit.cut_hands(hand, {"bottom"}, skin) == {"right": 12}
    assert audit.cut_hands(sleeve, {"bottom"}, skin) == {}           # not skin: a sleeve running on
    assert audit.cut_hands(hand, {"bottom", "right"}, skin) == {}    # the screen's own edge
    assert audit.cut_hands(hand, {"bottom"}, None) == {"right": 12}   # no skin sample: any cut counts


def test_the_audit_writes_flags_and_reports_jumps(tmp_path):
    audit = _audit()
    from PIL import Image
    folder = make_sprites(tmp_path / "red")
    flag_frames(folder, heads={"peek_sleep": [50, 80]})
    for png in folder.glob("*.png"):                             # a small block inside clear padding: nothing runs off
        im = Image.new("RGBA", Image.open(png).size, (0, 0, 0, 0))
        im.paste(Image.new("RGBA", (10, 10), (200, 80, 80, 255)), (20, 20))
        im.save(png)
    report = audit.audit(folder, write=True)
    assert report["cut"] == {}
    assert any("idle -> sleep" in what for what, _ in report["jumps"])
    meta = json.loads((folder / "frames.json").read_text())
    assert not any(f.get("cut") for b in meta["sets"].values() for f in b["frames"])


def test_side_height_rules():
    from red.avatar import side_height
    assert side_height(400, 0, 1000, 300, 180) == 400
    assert side_height(100, 0, 1000, 300, 180) == 180          # not above the top corner's reach
    assert side_height(600, 0, 1000, 300, 180) is None         # 1001 - 300 - 180 = 521: low down, the corner


def test_no_pickup_sound_over_reds_voice(window):
    from PySide6.QtCore import QPointF
    w = window.window
    rate = 24_000
    window.meter.start(np.full(rate, 0.5, np.float32), rate)
    window.meter._start = window.clock.t
    window.meter._clock = window.clock
    w.press(QPointF(500, 500))
    w.move(QPointF(500, 300))
    assert window.played == []


def test_hides_for_full_screen_apps(window):
    w = window.window
    w.show()
    w.check_fullscreen = lambda: True
    w._check_fullscreen()
    assert not w.isVisible()
    w.check_fullscreen = lambda: False
    w._check_fullscreen()
    assert w.isVisible()


def test_switch_companion(window, tmp_path):
    make_sprites(tmp_path / "models" / "companion" / "remy")
    w = window.window
    w.switch("remy")
    assert w.companion == "remy"
    assert json.loads((tmp_path / "spot.json").read_text())["companion"] == "remy"
    assert "af_bella" in w.pickup_clips[0].name


def test_overlay_falls_back_to_the_glow_without_pictures(app, monkeypatch, tmp_path):
    from red import overlay as ov
    for name in ("RED_OVERLAY", "RED_COMPANION", "RED_COMPANION_SIZE"):
        monkeypatch.delenv(name, raising=False)
    settings = load_settings(tmp_path)
    _, shown = ov._start_qt(1.0, "companion", settings)
    try:
        assert isinstance(shown, ov.GlowOverlay)
    finally:
        shown.close()


def test_companion_overlay_from_settings(app, monkeypatch, tmp_path):
    from red import overlay as ov
    from red.avatar.window import CompanionOverlay
    for name in ("RED_OVERLAY", "RED_COMPANION", "RED_COMPANION_SIZE"):
        monkeypatch.delenv(name, raising=False)
    make_sprites(tmp_path / "models" / "companion" / "red")
    settings = load_settings(tmp_path)
    _, shown = ov._start_qt(1.0, "companion", settings)
    try:
        assert isinstance(shown, CompanionOverlay)
        assert shown.window.companion == "red"
    finally:
        shown.close()
