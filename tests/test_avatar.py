"""The companion: frame choice, the mouth meter, pickup clips and the window. Qt runs offscreen."""

import json
import os
import re
import wave

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from red import avatar  # noqa: E402
from red.avatar import (BLINK_EVERY, BLINK_LENGTH, Look, MouthMeter, MouthPlayer,  # noqa: E402
                        blinking, clip_paths, emotion_from_text, load_sprites, make_clips, mark_for,
                        meter_speaker, pick_frame)
from red.config import load_settings  # noqa: E402

PEEK = ["peek_idle", "peek_idle_blink", "peek_talk_1", "peek_talk_2", "peek_talk_3", "peek_notice",
        "peek_listen", "peek_listen_blink", "peek_think", "peek_think_blink", "peek_happy",
        "peek_happy_talk_1", "peek_happy_talk_2", "peek_laugh", "peek_laugh_2", "peek_sad", "peek_sad_talk",
        "peek_angry", "peek_angry_talk", "peek_surprised", "peek_shy", "peek_wave_1", "peek_wave_2",
        "peek_wave_3", "peek_sleep", "peek_look_left", "peek_look_right", "peek_look_up", "peek_yawn",
        "peek_stretch", "peek_sleepy", "peek_bored"]
BODY = ["body_drag_1", "body_drag_2", "body_drag_3", "body_drag_fun", "body_drop"]
CORNERS = [n.replace("peek_", "cornerR_") for n in PEEK] + [n.replace("peek_", "cornerL_") for n in PEEK]
TOP = [n.replace("peek_", "top_") for n in PEEK]
TOP_CORNERS = [n.replace("peek_", "topL_") for n in PEEK] + [n.replace("peek_", "topR_") for n in PEEK]


def make_sprites(folder, names=None):
    """A tiny sprite folder like finish.py writes: solid pictures, marks, frames.json."""
    from PIL import Image
    folder.mkdir(parents=True, exist_ok=True)
    names = names or PEEK + BODY + CORNERS + TOP + TOP_CORNERS
    sets = {}
    for set_name, size, head in (("peek", (100, 80), [50, 30]), ("cornerR", (70, 90), [30, 30]),
                                 ("cornerL", (70, 90), [40, 30]), ("top", (100, 80), [50, 50]),
                                 ("topL", (70, 90), [40, 60]), ("topR", (70, 90), [30, 60]),
                                 ("body", (80, 200), [40, 50])):
        frames = []
        for name in names:
            if not name.startswith(set_name + "_"):
                continue
            Image.new("RGBA", size, (200, 80, 80, 255)).save(folder / f"{name}.png")
            frames.append({"name": name, "state": None, "emotion": None, "marks": {"head": head}})
        sets[set_name] = {"size": list(size), "frames": frames}
    (folder / "frames.json").write_text(json.dumps({"model": "test", "pxPerMetre": 300, "sets": sets}))
    return folder


# --- frames on disk -------------------------------------------------------------------------------

def test_load_sprites(tmp_path):
    sprites = load_sprites(make_sprites(tmp_path / "red"))
    assert sprites.px_per_metre == 300
    assert sprites.sizes == {"peek": (100, 80), "cornerR": (70, 90), "cornerL": (70, 90), "top": (100, 80),
                             "topL": (70, 90), "topR": (70, 90), "body": (80, 200)}
    assert (sprites.name, sprites.voice) == ("Milo", None)       # Milo speaks with RED_VOICE
    assert sprites.frames["body_drop"].set == "body"
    assert sprites.frames["peek_idle"].marks["head"] == [50, 30]


def test_any_installed_model_is_a_companion(tmp_path):
    models = tmp_path / "models"
    make_sprites(models / "companion" / "red")
    bruno = make_sprites(models / "companion" / "bruno")
    meta = json.loads((bruno / "frames.json").read_text())
    meta.update(name="Bruno", voice="am_fenrir")
    (bruno / "frames.json").write_text(json.dumps(meta))
    (models / "companion" / "empty").mkdir()
    assert avatar.available_companions(models) == {"bruno": "Bruno", "red": "Milo"}
    assert load_sprites(bruno).voice == "am_fenrir"
    assert avatar.available_companions(tmp_path / "nothing") == {}


def test_corners():
    have = {"peek_idle", "cornerR_idle", "cornerL_idle", "peek_talk_1"}.__contains__
    assert avatar.frame_for_side("peek_idle", "right", have) == "cornerR_idle"
    assert avatar.frame_for_side("peek_idle", "left", have) == "cornerL_idle"
    assert avatar.frame_for_side("peek_idle", "edge", have) == "peek_idle"
    assert avatar.frame_for_side("peek_talk_1", "right", have) == "peek_talk_1"   # no corner frame: the edge one
    assert avatar.frame_for_side("body_drag_1", "right", have) == "body_drag_1"
    assert avatar.side_for(1900, 0, 1919, 180) == "right"
    assert avatar.side_for(100, 0, 1919, 180) == "left"
    assert avatar.side_for(900, 0, 1919, 180) == "edge"
    assert avatar.side_for(900, 0, 1919, 180, y=60, top=0) == "top"
    assert avatar.side_for(1900, 0, 1919, 180, y=60, top=0) == "top-right"   # near the top and a side
    assert avatar.side_for(100, 0, 1919, 180, y=60, top=0) == "top-left"
    assert avatar.side_for(1900, 0, 1919, 180, y=600, top=0) == "right"      # near a side, lower down
    assert avatar.side_for(900, 0, 1919, 180, y=600, top=0) == "edge"
    assert avatar.frame_for_side("peek_sad", "top-left") == "topL_sad"
    assert avatar.frame_for_side("peek_sad", "top-right") == "topR_sad"
    assert avatar.frame_for_side("peek_sad", "top") == "top_sad"


def test_load_sprites_needs_peek_idle(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_sprites(tmp_path / "missing")
    with pytest.raises(FileNotFoundError):
        load_sprites(make_sprites(tmp_path / "x", names=["peek_talk_1"]))


# --- which frame ---------------------------------------------------------------------------------

AWAKE = 0.5    # a moment that isn't a blink (checked below)


def test_blinks_are_short_and_regular():
    assert not blinking(AWAKE)
    steps = np.arange(0, 120, 0.01)
    share = sum(blinking(t) for t in steps) / len(steps)
    assert share == pytest.approx(BLINK_LENGTH / BLINK_EVERY, rel=0.25)


def test_idle_and_blink():
    blink_at = next(t for t in np.arange(0, 10, 0.01) if blinking(t))
    assert pick_frame(Look(), AWAKE) == "peek_idle"
    assert pick_frame(Look(), blink_at) == "peek_idle_blink"
    assert pick_frame(Look(state="listening"), blink_at) == "peek_listen_blink"
    assert pick_frame(Look(state="thinking"), AWAKE) == "peek_think"
    assert pick_frame(Look(state="confirm"), AWAKE) == "peek_think"


@pytest.mark.parametrize("emotion, closed, half, open_", [
    (None, "peek_idle", "peek_talk_1", "peek_talk_2"),
    ("happy", "peek_happy", "peek_happy_talk_1", "peek_happy_talk_2"),
    ("sad", "peek_sad", "peek_sad_talk", "peek_sad_talk"),
    ("angry", "peek_angry", "peek_angry_talk", "peek_angry_talk"),
])
def test_mouth_follows_the_voice(emotion, closed, half, open_):
    def at(mouth, now=0.3):         # 0.3 s: not one of the moments an "oh" replaces the "ah"
        return pick_frame(Look(state="speaking", emotion=emotion, mouth=mouth), now)
    assert at(0.0) == closed
    assert at(0.3) == half
    assert at(0.9) == open_
    if emotion is None:
        assert at(0.9, now=0.0) == "peek_talk_3"


def test_emotions_when_quiet():
    for emotion, frame in (("happy", "peek_happy"), ("sad", "peek_sad"), ("angry", "peek_angry"),
                           ("surprised", "peek_surprised"), ("shy", "peek_shy")):
        assert pick_frame(Look(emotion=emotion), AWAKE) == frame


def test_sleep_greeting_and_error():
    assert pick_frame(Look(state="sleeping"), 0.0) == "peek_sleep"
    assert pick_frame(Look(state="error"), 0.0) == "peek_shy"
    waves = {pick_frame(Look(state="greeting", since=0.0), t) for t in np.arange(0, 1, 0.05)}
    assert waves == {"peek_wave_1", "peek_wave_2", "peek_wave_3"}


def test_carried_and_dropped():
    frames = {pick_frame(Look(dragging=True), t) for t in np.arange(0, 1, 0.05)}
    assert frames == {"body_drag_1", "body_drag_2", "body_drag_3"}
    assert pick_frame(Look(dragging=True, emotion="happy"), 0.0) == "body_drag_fun"
    assert pick_frame(Look(falling=True), 0.0) == "body_drop"


def test_missing_frames_fall_back():
    have = {"peek_idle", "peek_listen"}
    assert pick_frame(Look(state="speaking", mouth=1.0), 0.0, have.__contains__) == "peek_idle"
    blink_at = next(t for t in np.arange(0, 10, 0.01) if blinking(t))
    assert pick_frame(Look(state="listening"), blink_at, have.__contains__) == "peek_listen"


def test_marks_over_the_head():
    assert mark_for(Look(state="sleeping")) == "zzz"
    assert mark_for(Look(state="thinking")) == "dots"
    assert mark_for(Look(emotion="sad")) == "tear"
    assert mark_for(Look(emotion="angry")) == "anger"
    assert mark_for(Look()) is None
    assert mark_for(Look(dragging=True, emotion="sad")) is None


@pytest.mark.parametrize("text, feeling", [
    ("Hey! Good to see you.", "greeting"),
    ("Good morning. Coffee first?", "greeting"),
    ("Haha, fair enough.", "laugh"),
    ("Sorry, I couldn't find that folder.", "sad"),
    ("Whoa, that's a big file.", "surprised"),
    ("Oops, my bad.", "shy"),
    ("Done. The build is green.", "happy"),
    ("Opening Downloads.", None),
    ("", None),
])
def test_emotion_from_text(text, feeling):
    assert emotion_from_text(text) == feeling


# --- the mouth meter -------------------------------------------------------------------------------

class Clock:
    def __init__(self, t=100.0):
        self.t = t

    def __call__(self):
        return self.t


def test_mouth_meter_follows_loudness():
    clock = Clock()
    meter = MouthMeter(clock)
    rate = 24_000
    loud = 0.5 * np.sin(np.arange(rate) * 2 * np.pi * 220 / rate)
    audio = np.concatenate([loud, np.zeros(rate)]).astype(np.float32)
    meter.start(audio, rate)
    clock.t += 0.5
    assert meter.level() > 0.8
    clock.t += 1.0
    assert meter.level() == 0.0           # the silent second
    clock.t += 5.0
    assert meter.level() == 0.0           # finished
    meter.start(audio, rate)
    meter.stop()
    assert meter.level() == 0.0


class FakePlayer:
    def __init__(self):
        self.calls = []

    def play(self, audio, rate):
        self.calls.append(("play", len(audio), rate))

    def wait(self):
        self.calls.append(("wait",))

    def stop(self):
        self.calls.append(("stop",))


class FakeSpeaker:
    def __init__(self):
        self.player = FakePlayer()
        self.fallback = type("Fallback", (), {})()
        self.fallback.player = self.player


def test_meter_wraps_the_speakers_player_once():
    speaker = FakeSpeaker()
    inner = speaker.player
    meter = MouthMeter(Clock())
    meter_speaker(speaker, meter)
    assert isinstance(speaker.player, MouthPlayer)
    assert speaker.fallback.player is speaker.player
    meter_speaker(speaker, meter)
    assert speaker.player.inner is inner          # not wrapped twice
    speaker.player.play(np.ones(2400, np.float32) * 0.3, 24_000)
    speaker.player.wait()
    speaker.player.stop()
    assert [c[0] for c in inner.calls] == ["play", "wait", "stop"]


# --- pickup clips ----------------------------------------------------------------------------------

def test_make_clips_once(tmp_path):
    said = []

    def synthesize(text, voice):
        said.append((text, voice))
        return np.full(2400, 0.2, np.float32), 24_000

    made = make_clips(tmp_path, "af_bella", synthesize)
    assert made == len(avatar.PICKUP_LINES) + len(avatar.DROP_LINES)
    assert {v for _, v in said} == {"af_bella"}
    path = clip_paths(tmp_path, "af_bella", "pickup")[0]
    with wave.open(str(path)) as w:
        assert (w.getframerate(), w.getnchannels(), w.getnframes()) == (24_000, 1, 2400)
    assert make_clips(tmp_path, "af_bella", synthesize) == 0     # already there


# --- settings --------------------------------------------------------------------------------------

def test_companion_settings(monkeypatch, tmp_path):
    for name in ("RED_OVERLAY", "RED_COMPANION", "RED_COMPANION_SIZE"):
        monkeypatch.delenv(name, raising=False)
    s = load_settings(tmp_path)
    assert (s.overlay, s.companion, s.companion_size) == ("companion", None, "medium")
    monkeypatch.setenv("RED_COMPANION", "Remy")
    monkeypatch.setenv("RED_COMPANION_SIZE", "large")
    s = load_settings(tmp_path)
    assert (s.companion, s.companion_size) == ("remy", "large")
    monkeypatch.setenv("RED_COMPANION", "bruno")              # any installed model
    assert load_settings(tmp_path).companion == "bruno"
    monkeypatch.setenv("RED_COMPANION", "not a name!")
    with pytest.raises(ValueError):
        load_settings(tmp_path)


# --- the window ------------------------------------------------------------------------------------

def as_peek(name):
    """A frame name with the corner taken out: cornerR_happy -> peek_happy."""
    return re.sub(r"^corner[LR]_", "peek_", name)


@pytest.fixture
def app():
    from PySide6 import QtWidgets
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication(["test"])


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    from red.avatar import window as win
    played = []
    monkeypatch.setattr(win, "play_clip", played.append)
    clock = Clock()
    sprites = load_sprites(make_sprites(tmp_path / "models" / "companion" / "red"))
    overlay = win.CompanionOverlay(sprites, models_dir=tmp_path / "models", state_file=tmp_path / "spot.json",
                                   voice="af_heart", clock=clock, check_fullscreen=lambda: False)
    for path in overlay.window.pickup_clips + overlay.window.drop_clips:
        avatar.write_wav(path, np.zeros(10, np.float32), 24_000)
    overlay.played, overlay.clock = played, clock
    yield overlay
    overlay.close()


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
        assert w.x_center == pytest.approx(area.left() + w.perch_size[0] / 2)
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


def avatar_window():
    from red.avatar import window as win
    return win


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
        sprite_left = w.sprite_left(w.perch_size[0])
        body_left, body_right = sprite_left, sprite_left + w.perch_size[0]     # the test pictures are solid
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


def flag_frames(folder, names=(), heads=None):
    """Mark frames of a test sprite folder as cut (audit.py's flag), and/or move their head marks."""
    meta = json.loads((folder / "frames.json").read_text())
    for block in meta["sets"].values():
        for f in block["frames"]:
            if f["name"] in names:
                f["cut"] = True
            if heads and f["name"] in heads:
                f["marks"]["head"] = heads[f["name"]]
    (folder / "frames.json").write_text(json.dumps(meta))
    return folder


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


def _audit():
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parents[1] / "scripts" / "avatar_render" / "audit.py"
    spec = importlib.util.spec_from_file_location("avatar_audit", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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


# --- idle life -------------------------------------------------------------------------------------

def test_idle_scripts_and_choices():
    import random
    from red.avatar import idle
    script = idle.script_for("look_around", 10.0)
    assert script.at(10.5) == (False, "look_left")
    assert script.at(10 + 1.3 + 0.1) == (False, None)
    assert script.at(10 + script.length - 0.1) == (False, "look_up")
    assert script.at(10 + script.length + 0.1) == (True, None)
    assert idle.script_for("doze", 0).then == "sleep"
    assert idle.script_for("nonsense", 0) is None
    rng = random.Random(3)
    everything = lambda action: True  # noqa: E731
    fresh = {idle.choose(0, rng, everything, "edge") for _ in range(300)}
    assert "bored" not in fresh and "doze" not in fresh and {"look_around", "yawn", "wander"} <= fresh
    long = {idle.choose(400, rng, everything, "edge") for _ in range(300)}
    assert {"bored", "doze"} <= long
    corner = {idle.choose(0, rng, everything, "right") for _ in range(300)}
    assert "wander" not in corner and "corner" in corner            # a corner can't walk, it can move
    sleepless = {idle.choose(400, rng, lambda a: idle.SWITCH[a] != "sleep", "edge") for _ in range(300)}
    assert "doze" not in sleepless
    assert idle.choose(0, rng, lambda a: False, "edge") == ""


def test_walk_path_hops_and_stays_on_screen():
    import random
    from red.avatar import idle
    walk = idle.Walk(100, 400, 0.0)
    assert walk.seconds == pytest.approx(2.0) and walk.direction == "look_right"
    assert walk.x_at(0) == 100 and walk.x_at(2.0) == 400 and 100 < walk.x_at(1.0) < 400
    assert walk.hop_at(0.0) == pytest.approx(0, abs=1e-6) and walk.hop_at(idle.HOP_SECONDS / 2) == pytest.approx(1)
    assert not walk.done(1.9) and walk.done(2.0)
    rng = random.Random(1)
    for _ in range(50):
        x = idle.walk_target(500, 0, 1919, 200, rng)
        assert 212 <= x <= 1919 - 212 and abs(x - 500) >= 140
    assert idle.walk_target(500, 0, 300, 200, rng) is None             # the edge is too short


def test_idle_frames_exist_for_every_placement_in_the_picker():
    look = Look(state="idle", action="yawn")
    assert pick_frame(look, 1.0) == "peek_yawn"
    assert pick_frame(Look(state="idle", action="look_left"), 1.0) == "peek_look_left"
    assert pick_frame(Look(state="idle", action="yawn", emotion="happy"), 1.0) == "peek_happy"   # a feeling wins
    assert pick_frame(Look(state="sleeping", action="yawn"), 1.0) == "peek_sleep"
    assert pick_frame(Look(state="idle", action="yawn"), 1.0, lambda n: n == "peek_idle") == "peek_idle"
    assert avatar.frame_for_side("peek_look_up", "top-left", lambda n: True) == "topL_look_up"


def idle_window(window):
    import random
    w = window.window
    w.rng = random.Random(7)
    w.idle_switches = {}
    w.idle_next = float("inf")                               # only what a test starts
    w.until.clear()
    return w


def test_it_looks_around_and_goes_back_to_idle(window):
    w = idle_window(window)
    assert w.start_idle("look_around")
    seen = []
    for _ in range(60):
        window.clock.t += 0.1
        w.tick()
        seen.append(as_peek(w.frame_name))
    assert {"peek_look_left", "peek_look_right", "peek_look_up"} <= set(seen)
    assert w.script is None and as_peek(w.frame_name) in ("peek_idle", "peek_idle_blink")
    assert not w.start_idle("nonsense")


def test_idle_actions_wait_for_a_calm_moment_and_stop_for_activity(window):
    w = idle_window(window)
    w._apply("speaking", "Hello.")
    assert not w.start_idle("yawn")                          # busy
    w._apply("idle", "")
    w.until.clear()
    w.turn_emotion = None
    w.bubble_until = 0
    assert w.start_idle("yawn")
    w.tick()
    assert as_peek(w.frame_name) in ("peek_sleepy", "peek_yawn")
    w._apply("listening", "")                                # someone talks: the yawn is over
    assert w.script is None and w.idle_frame is None
    w.until.clear()
    w.tick()
    assert as_peek(w.frame_name) == "peek_listen"


def test_a_companion_can_switch_idle_actions_off(window):
    w = idle_window(window)
    w.idle_switches = {"look_around": False, "sleep": False, "wander": True}
    assert not w.start_idle("look_around") and not w.start_idle("yawn") and not w.start_idle("doze")
    assert w.start_idle("wander") or w.walk is None          # (a short screen may have no room to walk)


def test_dozing_ends_asleep_and_a_touch_wakes_it(window):
    w = idle_window(window)
    assert w.start_idle("doze")
    for _ in range(100):
        window.clock.t += 0.1
        w.tick()
    assert w.look.state == "sleeping" and as_peek(w.frame_name) == "peek_sleep"
    w.enterEvent(None)
    assert w.look.state == "idle"


def test_it_hop_walks_along_the_edge_and_remembers_where(window, tmp_path):
    from PySide6.QtGui import QGuiApplication
    w = idle_window(window)
    w.place("edge")
    w.until.clear()
    start = w.x_center
    assert w.start_idle("wander") and w.walk is not None
    target = w.walk.x1
    moved = []
    for _ in range(400):
        window.clock.t += 1 / 30
        w.tick()
        moved.append(w.x_center)
        assert as_peek(w.frame_name) in ("peek_look_left", "peek_look_right", "peek_idle", "peek_idle_blink")
        if w.walk is None:
            break
    assert w.walk is None and w.x_center == pytest.approx(target, abs=1)
    assert len({round(x) for x in moved}) > 5                # it really moved, step by step
    assert abs(w.x_center - start) >= 100
    area = QGuiApplication.primaryScreen().availableGeometry()
    assert w.geometry().bottom() == area.bottom()
    assert json.loads((tmp_path / "spot.json").read_text())["x"] == pytest.approx(w.x_center)
    w.grab()


def test_in_a_corner_wander_moves_to_another_place(window):
    w = idle_window(window)
    first = w.side
    assert w.start_idle("wander")
    assert w.side != first and w.walk is None


def test_idle_action_events_come_through_a_queued_signal(app, window):
    import threading
    from red import events
    w = idle_window(window)
    t = threading.Thread(target=lambda: events.emit("idle_action", name="stretch"))
    t.start()
    t.join()
    assert w.script is None
    app.processEvents()
    assert w.script is not None and w.idle_events_until > window.clock.t
    window.clock.t += 0.1
    w.tick()
    assert as_peek(w.frame_name) == "peek_stretch"


def test_with_no_events_it_starts_things_by_itself(window):
    w = idle_window(window)
    w.idle_next = window.clock.t + 5
    started = False
    for _ in range(600):
        window.clock.t += 0.5
        w.tick()
        if w.script is not None or w.walk is not None or w.until or w.side != "right":
            started = True
            break
    assert started
    w2 = idle_window(window)
    w2.cancel_idle()
    w2.idle_events_until = window.clock.t + 900              # lane 2 is choosing: no timer of its own
    w2.idle_next = window.clock.t
    window.clock.t += 1
    w2.tick()
    assert w2.script is None and w2.walk is None


def test_idle_life_is_cheap_when_nothing_happens(window):
    w = idle_window(window)
    w.look.state = "idle"
    w.until.clear()
    w.bubble_until = 0
    w.tick()
    assert w.timer.interval() == 100                         # 10 ticks a second, not the animation rate


# --- the right-click menu and its dialogs -----------------------------------------------------------

class FakeActions:
    def __init__(self, tmp_path, talk=True, music=True):
        from datetime import datetime
        from red.avatar.actions import MenuActions
        self.added = []

        class Sched:
            def add(inner, when, text):
                self.added.append((when, text))
        self.real = MenuActions(tmp_path, scheduler=lambda: Sched(), now=lambda: datetime(2026, 11, 13, 10, 0),
                                talk=(lambda: self.talked.append(True)) if talk else None,
                                music=(lambda: "Putting on a song.") if music else None)
        self.talked = []


def menu_labels(menu):
    return [a.text() for a in menu.actions() if not a.isSeparator()]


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


def tile_window(window, tmp_path):
    w = window.window
    w.on_click = lambda: None
    w.actions = FakeActions(tmp_path).real
    w.on_settings = lambda: None
    w.on_conversation = lambda: True
    return w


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


def press_on(card, global_point, button):
    """A mouse press as Qt hands it to an open Popup: every press in Red's windows goes to the popup,
    at the popup's own coordinates, even one on the companion."""
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    local = QPointF(card.mapFromGlobal(global_point))
    event = QMouseEvent(QEvent.Type.MouseButtonPress, local, QPointF(global_point), button, button,
                        Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(card, event)


@pytest.fixture
def at_once(monkeypatch):
    """The card answers a right-click outside after the press (QTimer.singleShot(0, ...)); run that at
    once instead of spinning the event loop. Offscreen, after the other tests in this file, Qt closes
    any open popup as soon as the loop runs, so a test that spins it can't tell anything."""
    from PySide6.QtCore import QTimer
    monkeypatch.setattr(QTimer, "singleShot", staticmethod(lambda msec, call: call()))


def live_menus(w):
    return [d for d in w.live_dialogs() if type(d).__name__ == "MenuCard"]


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


# --- the summon / hide hotkey ------------------------------------------------------------------------

def test_summon_hides_it_and_then_brings_it_back_waving(window):
    w = window.window
    assert w.isVisible()
    w.summon()
    assert not w.isVisible()
    window.clock.t += 5
    w.look.state = "sleeping"
    w.summon()
    assert w.isVisible() and w.look.state == "idle"
    seen = set()
    for _ in range(12):
        window.clock.t += 0.1
        w.tick()
        seen.add(as_peek(w.frame_name))
    assert {"peek_wave_1", "peek_wave_2", "peek_wave_3"} <= seen          # it waves
    assert not w.grab().isNull()


def _sprite_rows(w):
    """The rows of the window's picture that have any opaque pixel (what's out from behind the edge)."""
    image = w.grab().toImage()
    rows = 0
    for y in range(0, image.height(), 2):
        if any(image.pixelColor(x, y).alpha() > 40 for x in range(0, image.width(), 3)):
            rows += 1
    return rows


def test_called_while_hidden_it_slides_out_from_its_edge_and_waves(window):
    """B4: "Hey Milo" with the companion hidden. The listening state comes; it's on screen at once
    and all the way out in SLIDE_IN_SECONDS (<= 1 s), waving."""
    from red.avatar import window as win
    w = window.window
    w.hide()
    window.clock.t += 5
    w._apply("listening", "Listening...")
    assert w.isVisible()
    h = w.pixmaps[w.frame_name].height() / w.pixmaps[w.frame_name].devicePixelRatio()
    assert w.slide_offset(window.clock.t, h) == pytest.approx(h)     # still behind the edge
    start = window.clock.t
    offsets, seen = [], set()
    while window.clock.t < start + 1.0:
        window.clock.t += 0.05
        w.tick()
        offsets.append(w.slide_offset(window.clock.t, h))
        seen.add(as_peek(w.frame_name))
    assert offsets == sorted(offsets, reverse=True)                  # only ever comes out
    assert w.slide_offset(start + win.SLIDE_IN_SECONDS, h) == pytest.approx(0.0, abs=1e-6)
    assert w.out_at() - start <= 1.0 and win.SLIDE_IN_SECONDS <= 0.5
    assert {"peek_wave_1", "peek_wave_2"} & seen                     # it waves
    assert window.played == []                                       # silently: the chime is enough


def test_the_slide_is_drawn_from_behind_the_edge(window):
    w = window.window
    w.hide()
    window.clock.t += 5
    w.come_out()
    window.clock.t += 0.05
    w.tick()
    early = _sprite_rows(w)
    window.clock.t += 1.0
    w.tick()
    assert 0 < early < _sprite_rows(w)                               # more of it shows as it comes out


def test_an_already_visible_companion_doesnt_slide_again(window):
    w = window.window
    window.clock.t += 5
    w._apply("listening", "Listening...")
    assert w.out_at() is None                                        # it was on screen: no slide


def test_naming_another_companion_hands_over_with_a_slide(window, tmp_path):
    """"Hey Remy" while Milo is on screen: Milo waves and slides off, then Remy slides in waving."""
    from red.avatar import window as win
    make_sprites(tmp_path / "models" / "companion" / "remy")
    make_sprites(tmp_path / "models" / "companion" / "asha")
    w = window.window
    start = window.clock.t
    w._on_companion("remy")
    assert w.companion == "red" and w.handover is not None           # red is on its way off
    window.clock.t += 0.1
    w._on_companion("asha")                                          # named again: the newest wins
    window.clock.t = start + win.SLIDE_OUT_SECONDS
    w.tick()
    assert w.companion == "asha" and w.handover is None
    h = w.pixmaps[w.frame_name].height() / w.pixmaps[w.frame_name].devicePixelRatio()
    assert w.slide_offset(window.clock.t, h) == pytest.approx(h)     # asha starts behind the edge
    assert w.out_at() - start <= 1.0                                 # and is all the way out within 1 s
    window.clock.t += 0.1
    w.tick()
    assert as_peek(w.frame_name).startswith("peek_wave")


def test_hidden_or_carried_the_look_just_changes(window, tmp_path):
    make_sprites(tmp_path / "models" / "companion" / "remy")
    w = window.window
    w.hide()
    w._on_companion("remy")
    assert w.companion == "remy" and w.handover is None
    w.show()
    w.look.dragging = True
    w._on_companion("red")
    assert w.companion == "red" and w.handover is None


def test_summon_does_nothing_over_a_full_screen_app(window):
    w = window.window
    w.hide()
    w.check_fullscreen = lambda: True
    w.summon()
    assert not w.isVisible()


def test_summon_from_the_hotkey_thread_goes_through_the_queued_signal(app, window):
    import threading
    w = window.window
    t = threading.Thread(target=w.summon_signal.emit)
    t.start()
    t.join()
    assert w.isVisible()                                      # nothing ran on the other thread
    app.processEvents()
    assert not w.isVisible()


def test_the_summon_hotkey_setting(tmp_path, monkeypatch):
    for key in [k for k in os.environ if k.startswith("RED_")]:
        monkeypatch.delenv(key)
    assert load_settings(tmp_path).summon_hotkey == "<ctrl>+<alt>+h"
    monkeypatch.setenv("RED_SUMMON_HOTKEY", "<ctrl>+<alt>+j")
    assert load_settings(tmp_path).summon_hotkey == "<ctrl>+<alt>+j"
    monkeypatch.setenv("RED_SUMMON_HOTKEY", "off")
    assert load_settings(tmp_path).summon_hotkey is None


# --- following the Perch app's changes -----------------------------------------------------------------

def test_the_window_follows_size_place_and_companion_written_by_the_app(app, window, tmp_path):
    import os
    w = window.window
    make_sprites(tmp_path / "models" / "companion" / "remy")
    state = tmp_path / "spot.json"
    w._save()
    w._check_external()                                      # nothing new: nothing happens
    assert (w.size_name, w.side, w.companion) == ("medium", "right", "red")
    saved = json.loads(state.read_text())
    saved.update(size="large", side="top-left", companion="remy")
    state.write_text(json.dumps(saved))
    os.utime(state, ns=(w._state_seen + 5_000_000_000, w._state_seen + 5_000_000_000))   # a newer write
    w._check_external()
    assert (w.size_name, w.side, w.companion) == ("large", "top-left", "remy")
    assert json.loads(state.read_text())["companion"] == "remy"
    w._check_external()                                      # our own save is not news again
    assert w.side == "top-left"


def test_the_window_reloads_the_idle_switches_the_app_wrote(app, window, tmp_path):
    w = window.window
    spot = tmp_path / "cache"
    spot.mkdir()
    w.state_file = spot / "companion.json"                   # home = tmp_path
    w._pack_seen = w._pack_stamp()
    pack = tmp_path / "companions" / "red"
    pack.mkdir(parents=True)
    (pack / "companion.toml").write_text("[idle]\nsleep = false\n", encoding="utf-8")
    w._check_external()
    assert w.idle_switches["sleep"] is False and w.idle_switches["wander"] is True


def test_the_mic_button_starts_and_zips_and_shows_each_state(window):
    w = window.window
    clicks = []
    window.on_conversation = lambda: clicks.append(1) or True
    w.tick()
    w.grab()                                                       # paints the button, so it has a place
    assert not w.mic_rect.isEmpty()
    center = w.mic_rect.center()
    w.press(w.mapToGlobal(center.toPoint()).toPointF() if hasattr(w.mapToGlobal(center.toPoint()), "toPointF")
            else center)
    from PySide6.QtCore import QPointF
    g = QPointF(w.mapToGlobal(center.toPoint()))
    w.press(g)
    w.release(g)
    assert clicks == [1]
    for kind, on in (("conversation", True), ("zipped", True), ("paused", True), ("not_for_me", True)):
        w._on_conv(kind, on)
        assert not w.grab().isNull()
    assert w.convo is True and w.zipped is True and w.paused is True
    w._on_conv("conversation", False)
    assert w.convo is False


def test_not_for_me_sits_above_the_head_never_on_the_face(window):
    w = window.window
    for side in ("right", "top"):
        w.place(side)
        w.tick()
        w.heard_text, w.heard_until = "an older line", 1e12          # the tag wins over an older "you: ..."
        w._on_conv("not_for_me", True)
        w.not_for_me_at = None
        w.grab()
        rect, head = w.not_for_me_at
        assert not rect.isEmpty()
        gap = 0.2 * avatar.SIZES[w.size_name]                         # well clear of the head mark
        if w.hanging:
            assert rect.top() >= head.y() + gap
        else:
            assert rect.bottom() <= head.y() - gap
        w.not_for_me_until = 0.0


def test_render_mic_states_for_eyes(window, tmp_path):
    import os
    out = os.environ.get("RED_MIC_RENDER")
    if not out:
        return
    w = window.window
    for name, flags in (("idle", {}), ("listening", {"convo": True}), ("zipped", {"zipped": True}),
                        ("paused", {"paused": True}), ("muted", {"muted": True}),
                        ("notforme", {"not_for_me_until": 1e12})):
        w.convo = w.zipped = w.paused = w.muted = False
        w.not_for_me_until = 0.0
        for k, v in flags.items():
            setattr(w, k, v)
        w.tick()
        w.grab().save(os.path.join(out, f"mic-{name}.png"))
