"""The companion's window: corners, the reply and mic, hover, carrying, the zip, switching."""

import json
import numpy as np
import os
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from red import avatar
from red.avatar import MouthMeter, load_sprites, mark_for
from avatar_support import (
    BODY, CORNERS, Clock, PEEK, TOP, app, as_peek, avatar_window, make_sprites, window
)  # noqa: F401


def test_window_never_takes_focus(window):
    from PySide6.QtCore import Qt
    w = window.window
    assert w.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
    assert w.windowFlags() & Qt.WindowType.Tool                      # no taskbar button
    assert w.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    assert w.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)


def test_starts_in_the_bottom_right_corner(window):
    from PySide6.QtGui import QGuiApplication
    w = window.window
    area = QGuiApplication.primaryScreen().availableGeometry()
    assert w.side == "right"
    assert w.geometry().bottom() == area.bottom()
    assert w.geometry().right() == area.right()            # flush with the side of the screen
    w.tick()
    assert w.frame_name.startswith("cornerR_")


def test_corners_and_the_edge(window, tmp_path):
    from PySide6.QtGui import QGuiApplication
    w = window.window
    area = QGuiApplication.primaryScreen().availableGeometry()
    w.place("left")
    assert w.geometry().left() == area.left() and w.geometry().bottom() == area.bottom()
    w.tick()
    assert w.frame_name.startswith("cornerL_")
    w.place("edge")
    w.tick()
    assert w.frame_name.startswith("peek_")
    assert area.left() <= w.x_center <= area.right()
    assert json.loads((tmp_path / "spot.json").read_text())["side"] == "edge"


def test_top_corners_hang_upside_down(window, tmp_path):
    from PySide6.QtGui import QGuiApplication
    w = window.window
    area = QGuiApplication.primaryScreen().availableGeometry()
    w.place("top-left")
    assert w.hanging and w.geometry().top() == area.top() and w.geometry().left() == area.left()
    w.tick()
    assert w.frame_name.startswith("topL_")
    assert w.sprite_left(70) == 0.0
    w.place("top-right")
    assert w.hanging and w.geometry().top() == area.top() and w.geometry().right() == area.right()
    w.tick()
    assert w.frame_name.startswith("topR_")
    assert w.sprite_left(70) == w.width() - 70
    w._on_heard("hello")
    w._on_said("Hi there.")
    window.clock.t += 2
    w.muted = True
    w.tick()
    assert not w.grab().isNull()                          # bubbles below the head, badge at the bottom
    assert json.loads((tmp_path / "spot.json").read_text())["side"] == "top-right"
    menu = w.build_menu()
    move = next(a for a in menu.actions() if a.text() == "Move").menu()
    checked = {a.text(): a.isChecked() for a in move.actions()}
    assert checked["Top-right corner (hanging)"] and not checked["Top-left corner (hanging)"]
    assert all(a.isEnabled() for a in move.actions())


def test_a_drop_near_a_top_corner_snaps_there(window):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QGuiApplication
    w = window.window
    area = QGuiApplication.primaryScreen().availableGeometry()
    start = QPointF(area.center().x(), area.bottom() - 20)
    w.press(start)
    spot = QPointF(area.right() - 40, area.top() + 30)
    w.move(spot)
    w.release(spot)
    assert w.side == "top-right" and not w.look.falling
    assert w.geometry().top() == area.top() and w.geometry().right() == area.right()


def test_a_model_without_top_corner_frames_hangs_from_the_top_edge(app, tmp_path, monkeypatch):
    from red.avatar import window as win
    monkeypatch.setattr(win, "play_clip", lambda p: None)
    names = [n for n in PEEK + BODY + CORNERS + TOP]
    sprites = load_sprites(make_sprites(tmp_path / "models" / "companion" / "red", names))
    overlay = win.CompanionOverlay(sprites, models_dir=tmp_path / "models", clock=Clock(),
                                   check_fullscreen=lambda: False)
    try:
        from PySide6.QtGui import QGuiApplication
        area = QGuiApplication.primaryScreen().availableGeometry()
        w = overlay.window
        w.place("top-left")
        w.tick()
        assert w.hanging and w.frame_name.startswith("top_")       # the top edge's frames, in the corner
        assert w.x_center == pytest.approx(area.left() + w.settle_size[0] / 2)
    finally:
        overlay.close()


def test_the_reply_waits_for_the_voice(app, window):
    """The "speaking" state comes before the audio: no text yet. A `said` shows its piece."""
    w = window.window
    w._apply("speaking", "Done. The build is green.\nred: main, 2 to push")
    assert w.bubble_text == "" and w.turn_emotion == "happy"       # the emotion is guessed, the text waits
    window.clock.t += 5
    w.tick()
    assert w.bubble_text == ""                                     # still no audio: still nothing shown
    w._on_said("Done.")
    assert w.bubble_text == "Done."
    window.clock.t += 0.2
    w.tick()
    w._on_said("The build is green.")                              # the next piece, when it starts
    assert w.bubble_text == "Done. The build is green."
    assert w._typed(window.clock.t) == len("Done. ")               # the old piece stays, the new types in
    assert w._typing(window.clock.t)
    window.clock.t += 3
    w.tick()
    assert not w._typing(window.clock.t)
    assert not w.grab().isNull()


def test_a_reply_without_said_events_shows_once_the_voice_sounds(window):
    from red.avatar import MouthMeter
    w = window.window
    w.meter = MouthMeter(clock=window.clock)
    w._apply("speaking", "Opened Downloads.")
    w.tick()
    assert w.bubble_text == ""                                     # nothing sounds yet
    w.meter.start(np.ones(24_000, np.float32), 24_000)              # one second of audio starts
    window.clock.t += 0.1
    w.tick()
    assert w.bubble_text == "Opened Downloads."
    w._on_said("Opened Downloads.")                                 # a late `said` replaces it, no doubling
    assert w.bubble_text == "Opened Downloads."


def test_what_the_user_said_shows_grey_and_stays_while_red_thinks(window):
    w = window.window
    w._apply("speaking", "Earlier reply.")
    w._on_said("Earlier reply.")
    w._apply("thinking", "")
    assert w.bubble_until <= window.clock.t                        # Milo's old words are gone
    w._on_heard("what's   up with you")
    assert w.heard_text == "what's up with you"
    assert w.bubble_text == "" and w.heard_until == float("inf")
    window.clock.t += 2
    w.tick()
    assert not w.grab().isNull()                                   # painted: "you: ..." above the bubble
    w._on_said("Not much. You?")
    assert w.bubble_text == "Not much. You?"
    assert w.heard_until == float("inf")                           # the user's line stays with the reply
    w._apply("idle", "")
    assert w.heard_until == window.clock.t + avatar_window().BUBBLE_HOLD
    w._apply("listening", "")                                      # the user talks again: both go
    assert w.heard_until <= window.clock.t and w.bubble_until <= window.clock.t


def test_a_long_reply_keeps_the_latest_pieces(window):
    w = window.window
    for i in range(30):
        window.clock.t += 0.5
        w._on_said(f"This is sentence number {i} of a long reply.")
    assert len(w.bubble_text) <= avatar_window().BUBBLE_TEXT
    assert w.bubble_text.endswith("number 29 of a long reply.")


def test_the_next_reply_starts_fresh(window):
    w = window.window
    w._on_said("First reply.")
    window.clock.t += 0.5
    w._on_said("Still the first.")
    assert w.bubble_text == "First reply. Still the first."
    w._apply("thinking", "")
    w._on_said("A new reply.")
    assert w.bubble_text == "A new reply."


def test_events_reach_the_window_through_queued_signals(app, window):
    """red.events handlers run on Milo's voice thread: the bubble gets them on the Qt thread."""
    import threading
    from red import events
    seen = []
    w = window.window
    original = w._on_said
    w._on_said = lambda text: (seen.append(threading.current_thread()), original(text))
    w.said_signal.disconnect()
    w.said_signal.connect(w._on_said, __import__("PySide6.QtCore", fromlist=["Qt"]).Qt.ConnectionType.QueuedConnection)
    t = threading.Thread(target=lambda: (events.emit("heard", text="hello there"),
                                         events.emit("said", text="Hey."),
                                         events.emit("mic", muted=True)))
    t.start()
    t.join()
    assert w.heard_text == "" and not seen                         # nothing ran on the other thread
    app.processEvents()
    assert w.heard_text == "hello there" and w.bubble_text == "Hey." and w.muted
    assert seen == [threading.main_thread()] or seen[0] is not t
    window.close()
    events.emit("heard", text="after close")                       # unsubscribed: no error, no change
    app.processEvents()
    assert w.heard_text == "hello there"


def test_microphone_off_from_the_menu(window):
    w = window.window
    calls = []
    window.on_mic = calls.append
    w.toggle_mic()
    assert calls == [True] and w.muted
    w.tick()
    assert not w.grab().isNull()                                   # the crossed-out mic is drawn
    w.toggle_mic()
    assert calls == [True, False] and not w.muted


def test_microphone_stays_as_it_was_if_the_listener_cant_mute(window):
    w = window.window

    def fail(muted):
        raise RuntimeError("no listener")
    window.on_mic = fail
    w.toggle_mic()
    assert not w.muted
    window.on_mic = None
    w.toggle_mic()
    assert not w.muted


def test_mic_control_uses_mute_or_pauses_the_wake_word():
    from red import events
    from red.avatar import mic_control

    class WithMute:
        def __init__(self):
            self.calls = []

        def mute(self, on):
            self.calls.append(on)

    class OldListener:
        def __init__(self):
            self.calls = []

        def pause(self):
            self.calls.append("pause")

        def resume(self):
            self.calls.append("resume")

    got = []
    off = events.on("mic", lambda muted: got.append(muted))
    try:
        new = WithMute()
        mic_control(lambda: new)(True)
        assert new.calls == [True] and got == []                   # Listener.mute announces itself
        old = OldListener()
        control = mic_control(lambda: old)
        control(True)
        control(True)                                              # never paused twice
        control(False)
        control(False)
        assert old.calls == ["pause", "resume"] and got == [True, True, False, False]
        with pytest.raises(RuntimeError):
            mic_control(lambda: None)(True)
    finally:
        off()


def test_greeting_waves(window):
    w = window.window
    w._apply("speaking", "Hey! Good to see you.")
    frames = set()
    for _ in range(12):
        window.clock.t += 0.1
        w.tick()
        frames.add(as_peek(w.frame_name))
    assert {"peek_wave_1", "peek_wave_2", "peek_wave_3"} <= frames


def test_set_state_from_another_thread(app, window):
    import threading
    t = threading.Thread(target=window.set_state, args=("listening", ""))
    t.start()
    t.join()
    app.processEvents()
    assert window.window.look.state == "listening"
    with pytest.raises(ValueError):
        window.set_state("dancing")


def test_falls_asleep_and_wakes(window):
    w = window.window
    window.clock.t += avatar.SLEEP_AFTER_SECONDS + 1
    w.tick()
    assert as_peek(w.frame_name) == "peek_sleep"
    w._apply("listening", "")
    assert as_peek(w.frame_name) == "peek_notice"


@pytest.mark.parametrize("look, frame", [("wave", "peek_wave_1"), ("smile", "peek_happy"),
                                         ("curious", "peek_think"), ("shy", "peek_shy")])
def test_hover_is_a_silent_wave_or_look(window, monkeypatch, tmp_path, look, frame):
    from red import sounds
    from red.avatar import window as win
    played = []
    monkeypatch.setattr(sounds, "play", played.append)
    monkeypatch.setattr(win, "hover_look", lambda rng, last=None: look)
    w = window.window
    w.state_file = tmp_path / "cache" / "companion.json"
    w.enterEvent(None)
    assert as_peek(w.frame_name) == frame
    assert mark_for(w.shown) is None                        # no sweat drop or "?" for a hello
    window.clock.t += avatar.SLEEP_AFTER_SECONDS + 5
    w.tick()
    w.enterEvent(None)                                      # woken by the mouse: startled, silently
    assert played == [] and window.played == []


def test_hover_looks_take_turns():
    import random
    rng = random.Random(1)
    last = None
    for _ in range(50):
        look = avatar.hover_look(rng, last)
        assert look in avatar.HOVER_LOOKS and look != last
        last = look


def test_hover_frames_exist_for_every_placement():
    names = set(PEEK)
    for look, action in avatar.HOVER_LOOKS.items():
        assert (f"peek_{action}" if action else "peek_wave_1") in names


def test_a_carried_body_is_never_cut(window):
    """The whole body, swung as far as it goes either way and stretched by the pickup, stays inside the
    window: no opaque pixel on any border (hands and feet never cut, B3)."""
    import numpy as np
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QImage
    w = window.window
    start = QPointF(500, 600)
    for swing in (0, 2500.0, -2500.0):
        window.clock.t += 5
        w.press(start)
        w.move(start + QPointF(0, -200))                     # the pop is at its biggest right now
        for _ in range(40 if swing else 0):
            w.swing_speed = swing
            w.grab()
        image = w.grab().toImage().convertToFormat(QImage.Format.Format_RGBA8888)
        raw = np.frombuffer(image.constBits(), np.uint8, count=image.sizeInBytes())
        alpha = raw.reshape(image.height(), image.bytesPerLine())[:, : image.width() * 4][:, 3::4]
        assert alpha.any()
        for border in (alpha[0], alpha[-1], alpha[:, 0], alpha[:, -1]):
            assert not (border > 40).any()
        w.release(start + QPointF(0, -200))
        for _ in range(300):
            window.clock.t += 1 / 30
            w.tick()
            if not w.look.falling:
                break


def test_carry_box_holds_every_swing():
    from red.avatar import window as win
    left, top, right, bottom = win.carry_box(100.0, 300.0, 50.0, 40.0)
    assert left < -50 and right > 50                         # wider than the picture: it swings
    assert top <= -40 * 1.16 + 1e-6 and bottom >= 260 * 1.16 - 1e-6   # the stretch both ways


def test_the_same_scale_on_the_edge_and_carried(window):
    w = window.window
    peek = w.sprites.sizes["peek"][0] * w.scale
    body = w.sprites.sizes["body"][0] * w.scale
    assert w.set_size["peek"][0] == pytest.approx(peek, abs=1) and w.set_size["body"][0] == pytest.approx(body, abs=1)
    assert avatar.SIZES["medium"] == round(300 * 0.85)        # 85% of the first medium


def test_the_mic_button_sits_against_the_body(window):
    w = window.window
    for side in ("edge", "right", "left", "top"):
        w.place(side)
        w.tick()
        w.grab()
        r = w.mic_rect.width() / 2.3
        sprite_left = w.sprite_left(w.settle_size[0])
        body_left, body_right = sprite_left, sprite_left + w.settle_size[0]     # the test pictures are solid
        c = w.mic_rect.center()
        if side == "left":
            assert c.x() == pytest.approx(body_right + 0.75 * r, abs=1.5)
        else:
            assert c.x() == pytest.approx(max(body_left - 0.75 * r, r + 2), abs=1.5)


def test_a_zipped_mouth_is_drawn_on_the_mouth(window):
    w = window.window
    w.tick()
    plain = w.grab().toImage()
    w._on_conv("zipped", True)
    zipped = w.grab().toImage()
    assert plain != zipped


@pytest.mark.parametrize("side", ["edge", "top"])
def test_the_zip_squashes_and_moves_with_the_picture(window, side):
    """B-1: the zip is drawn on the picture's own transform (scale from the edge), not only moved by the hop."""
    import math
    from PySide6.QtCore import QPointF
    w = window.window
    spots = []
    w._paint_zip = lambda p, c, unit, sx=1.0: spots.append((QPointF(c), sx))
    w._on_conv("zipped", True)
    window.clock.t += 10
    w.anims.clear()
    w.place(side)
    w.anims.clear()
    w.grab()
    rest, _ = spots[-1]
    w.animate("land")
    window.clock.t += 0.05
    w.grab()
    squashed, sx = spots[-1]
    squash = 0.14 * math.exp(-0.05 * 9) * math.cos(0.05 * 22)
    edge_y = 0.0 if w.hanging else w.height()
    # the zip's distance from the edge shrinks by the picture's own factor (1 - squash), and it widens by sx
    assert abs(squashed.y() - edge_y) / abs(rest.y() - edge_y) == pytest.approx(1 - squash, abs=0.002)
    assert (squashed.y() > rest.y()) == (not w.hanging)
    assert sx == pytest.approx(1 + squash * 0.6, abs=1e-6)
    assert squashed.x() == pytest.approx(rest.x(), abs=0.5)


def test_the_zip_has_the_companions_accent_and_hides_where_the_mouth_is_covered(window):
    from red.avatar import mouth_offset
    w = window.window
    assert w.sprites.accent == "#e5484d"                      # Milo's colour
    assert mouth_offset("peek", "peek_idle") == (-0.003, 0.021)
    assert mouth_offset("cornerR", "cornerR_idle") == (-0.055, 0.005)   # the mark is behind the ear
    assert mouth_offset("cornerL", "cornerL_idle") == (0.063, 0.004)
    assert mouth_offset("top", "top_idle") == (0.0, -0.03)              # hanging: the mouth is above it
    assert mouth_offset("topL", "topL_idle") == (0.071, -0.034)
    assert mouth_offset("topR", "topR_idle") == (-0.055, -0.036)
    assert mouth_offset("peek", "peek_sleep") is None          # the head is down
    assert mouth_offset("peek", "peek_laugh") is None          # hands over the mouth
    left = mouth_offset("peek", "peek_look_left")
    assert left[0] < -0.02                                     # the head turned: the mouth went with it
    top_left = mouth_offset("top", "top_look_left")
    assert top_left[0] > 0.02 and top_left[1] < 0              # turned over: the turn and the nod run the other way
    drawn = []
    real = type(w)._paint_zip

    def record(self, p, c, unit, sx=1.0):
        drawn.append(self.sprites.accent)
        return real(self, p, c, unit, sx)
    type(w)._paint_zip = record
    try:
        w._on_conv("zipped", True)
        w.grab()
    finally:
        type(w)._paint_zip = real
    assert drawn and drawn[-1] == "#e5484d"


def test_a_companion_can_bring_its_own_accent(tmp_path):
    folder = make_sprites(tmp_path / "bruno")
    meta = json.loads((folder / "frames.json").read_text())
    meta.update(name="Bruno", accent="#33aa55")
    (folder / "frames.json").write_text(json.dumps(meta))
    assert load_sprites(folder).accent == "#33aa55"
    assert load_sprites(make_sprites(tmp_path / "zed")).accent == avatar.DEFAULT_ACCENT   # unknown id: Milo's
    assert load_sprites(make_sprites(tmp_path / "asha")).accent == avatar.COMPANIONS["asha"]["accent"]
    assert len({c["accent"] for c in avatar.COMPANIONS.values()}) == len(avatar.COMPANIONS)   # each its own


def test_switching_companions_is_quick_and_uses_the_cache(app, tmp_path, monkeypatch):
    import time
    from red.avatar import window as win
    monkeypatch.setattr(win, "play_clip", lambda path: None)
    models = tmp_path / "models"
    make_sprites(models / "companion" / "red")
    make_sprites(models / "companion" / "remy")
    overlay = win.CompanionOverlay(load_sprites(models / "companion" / "red"), models_dir=models,
                                   state_file=tmp_path / "spot.json", voice="af_heart", clock=Clock(),
                                   check_fullscreen=lambda: False)
    try:
        w = overlay.window
        assert any("remy" in str(f.sprites.folder) for f, _ in w.warm_queue)   # the next one is preloaded
        while w.warm_queue:
            w._warm()
        remy = load_sprites(models / "companion" / "remy")
        frames = win.Frames(remy, w.scale, w.pixmaps.dpr)
        assert frames.loaded(f"{w.prefix}_idle") and frames.loaded("body_drag_1")
        t0 = time.perf_counter()
        w.switch("remy")
        w.tick()
        w.grab()
        assert time.perf_counter() - t0 < 1.0 and w.companion == "remy"
    finally:
        overlay.close()
