"""The companion's pictures: loading sprites, frames for each state, the mouth meter.

The tests of the old effects (placements, marks, pickup clips) are on the shelf: shelf/tests/."""

import json
import numpy as np
import os
import pytest
import wave

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from red import avatar
from red.avatar import BLINK_EVERY, BLINK_LENGTH, Look, MouthMeter, MouthPlayer, blinking, emotion_from_text, load_sprites, meter_speaker, pick_frame
from red.config import load_settings
from avatar_support import AWAKE, Clock, FakeSpeaker, make_sprites  # noqa: F401

# Written for several companions with Milo on duty: run in that world (tests/conftest.py with_shelf).
pytestmark = pytest.mark.usefixtures("with_shelf")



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


def test_load_sprites_needs_peek_idle(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_sprites(tmp_path / "missing")
    with pytest.raises(FileNotFoundError):
        load_sprites(make_sprites(tmp_path / "x", names=["peek_talk_1"]))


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


# --- a wav for the voice sample ------------------------------------------------------------------

def test_write_wav(tmp_path):
    path = tmp_path / "sounds" / "sample.wav"
    avatar.write_wav(path, np.full(2400, 2.0, np.float32), 24_000)       # loud: clipped, not wrapped
    with wave.open(str(path)) as w:
        assert (w.getframerate(), w.getnchannels(), w.getnframes()) == (24_000, 1, 2400)
        assert int.from_bytes(w.readframes(1), "little", signed=True) == 32767
    assert not path.with_suffix(".part").exists()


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
