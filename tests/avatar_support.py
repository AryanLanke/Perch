"""Shared by the avatar tests: the sprite fixtures, Perch's notch window and the fakes.

The old window's helpers (placements, idle, motion, menu tiles) are on the shelf: shelf/tests/avatar_support.py."""

import json
import os
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from red import avatar
from red.avatar import load_sprites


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


# --- which frame ---------------------------------------------------------------------------------

AWAKE = 0.5    # a moment that isn't a blink (checked below)


# --- the mouth meter -------------------------------------------------------------------------------

class Clock:
    def __init__(self, t=100.0):
        self.t = t

    def __call__(self):
        return self.t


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


# --- the window ------------------------------------------------------------------------------------

@pytest.fixture
def app():
    from PySide6 import QtWidgets
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication(["test"])


@pytest.fixture
def window(app, tmp_path):
    """Perch's notch window on test pictures, with a clock the test moves."""
    from red.avatar import window as win
    clock = Clock()
    sprites = load_sprites(make_sprites(tmp_path / "models" / "companion" / "perch"))
    overlay = win.CompanionOverlay(sprites, models_dir=tmp_path / "models", state_file=tmp_path / "spot.json",
                                   clock=clock, check_fullscreen=lambda: False)
    overlay.clock = clock
    yield overlay
    overlay.close()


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
