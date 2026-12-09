"""Shared by the avatar tests: the sprite fixtures, the window fixtures and the fakes."""

import json
import numpy as np
import os
import pytest
import re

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


def avatar_window():
    from red.avatar import window as win
    return win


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


def _audit():
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parents[1] / "scripts" / "avatar_render" / "audit.py"
    spec = importlib.util.spec_from_file_location("avatar_audit", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def idle_window(window):
    import random
    w = window.window
    w.rng = random.Random(7)
    w.idle_switches = {}
    w.idle_next = float("inf")                               # only what a test starts
    w.until.clear()
    return w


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


def tile_window(window, tmp_path):
    w = window.window
    w.on_click = lambda: None
    w.actions = FakeActions(tmp_path).real
    w.on_settings = lambda: None
    w.on_conversation = lambda: True
    return w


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


def _sprite_rows(w):
    """The rows of the window's picture that have any opaque pixel (what's out from behind the edge)."""
    image = w.grab().toImage()
    rows = 0
    for y in range(0, image.height(), 2):
        if any(image.pixelColor(x, y).alpha() > 40 for x in range(0, image.width(), 3)):
            rows += 1
    return rows
