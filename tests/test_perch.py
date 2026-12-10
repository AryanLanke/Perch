"""Perch is the only companion for now (2026-12-10); the others are on the shelf (shelf/companions)."""

import json
import os

import pytest

from red import companions, wakeword
from red.avatar import (COMPANIONS, Look, available_companions, companion_folder, load_sprites, pick_frame)
from red.voice_setup import save_profile


# --- the pack and the shelf ------------------------------------------------------------------

def test_perch_is_the_only_companion_offered(tmp_path):
    assert companions.DEFAULT_ID == "perch"
    assert companions.available(tmp_path) == ["perch"]
    perch = companions.load("perch", tmp_path)
    assert perch.name == "Perch" and perch.wake == ("hey perch",) and perch.avatar == "perch"
    assert perch.persona.startswith("# Perch") and not perch.songs
    assert perch.chattiness == "quiet" and not perch.idle["music"]


def test_the_shelved_packs_are_kept_whole():
    for cid in ("red", "remy", "asha", "bruno", "winston"):
        assert (companions.SHELF_DIR / cid / "companion.toml").is_file()
        assert (companions.SHELF_DIR / cid / "persona.md").is_file()
        assert companions.shelved(cid)
    assert not companions.shelved("perch")


def test_a_saved_shelved_companion_falls_back_to_perch(tmp_path):
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache" / "companion.json").write_text(json.dumps({"companion": "red", "side": "top"}))
    assert companions.active_id(tmp_path, environ={}) == "perch"
    assert companions.active_id(tmp_path, environ={"RED_COMPANION": "remy"}) == "perch"
    assert companions.active(tmp_path, environ={}).name == "Perch"


def test_switching_to_a_shelved_companion_is_refused(tmp_path):
    with pytest.raises(ValueError, match="shelf"):
        companions.set_active("asha", tmp_path)
    assert companions.switch_target("switch to Remy", tmp_path) is None


def test_your_edits_of_a_shelved_companion_wait_but_your_own_companions_stay(tmp_path):
    for cid, text in (("red", 'sounds = "jp-male-2"\n'), ("nova", 'name = "Nova"\n')):
        (tmp_path / "companions" / cid).mkdir(parents=True)
        (tmp_path / "companions" / cid / "companion.toml").write_text(text)
    assert companions.available(tmp_path) == ["perch", "nova"]


# --- "Hey Perch" -------------------------------------------------------------------------------

@pytest.mark.parametrize("heard, score", [
    ("Hey Perch", 1.0), ("Hey, Perch!", 1.0), ("Hay Perch.", 1.0), ("Heyperch", 0.9), ("Hey purch", 0.6),
    ("Hi Perch", 0.7), ("Perch.", 0.6),
])
def test_hey_perch_wakes_perch(heard, score):
    got, who, _ = wakeword.match_wake(heard)
    assert got == pytest.approx(score) and who == "perch"


@pytest.mark.parametrize("heard", ["Hey Milo", "Hey Remy", "Asha, what's up?", "Hey birch tree outside",
                                   "the bird sat on its perch", "Hey church"])
def test_the_shelved_names_and_talk_about_perches_do_not_wake(heard):
    assert wakeword.match_score(heard) < 0.5


def test_the_name_first_is_stripped_from_the_command():
    assert wakeword.strip_wake_phrase("Hey Perch, open YouTube.") == "open YouTube."
    assert wakeword.strip_wake_phrase("Perch, what's the time?") == "what's the time?"
    assert wakeword.WAKE_HOTWORDS == "Hey Perch"


def test_a_voice_profile_learned_for_hey_milo_is_not_used(tmp_path):
    old = {"phrases": ["headed", "here at"], "max_clip_seconds": 1.6}          # 1.0.0: no "phrase" in it
    assert wakeword.profile_phrases(old) == frozenset()
    path = save_profile(tmp_path, {"phrases": ["hey birch"]})
    learned = wakeword.load_profile(tmp_path)
    assert path.is_file() and learned["phrase"] == "Hey Perch"
    assert wakeword.profile_phrases(learned) == {"hey birch"}


# --- Perch's look --------------------------------------------------------------------------------

def test_perchs_pictures_ship_with_its_pack(tmp_path):
    models = tmp_path / "models"
    assert available_companions(models) == {"perch": "Perch"}
    folder = companion_folder(models, "perch")
    assert folder == companions.SHIPPED_DIR / "perch" / "look"
    sprites = load_sprites(folder)
    assert sprites.name == "Perch" and sprites.accent == COMPANIONS["perch"]["accent"]
    assert set(sprites.sizes) == {"peek"}                    # no drag or turned-over pictures now
    assert sprites.opacity == pytest.approx(0.6) and (folder / sprites.notch["pocket"]).is_file()
    for frame in sprites.frames.values():
        assert frame.path.is_file() and frame.marks["head"] and not frame.cut


def test_a_look_rendered_on_this_pc_wins_over_the_shipped_one(tmp_path):
    mine = tmp_path / "companion" / "perch"
    mine.mkdir(parents=True)
    (mine / "frames.json").write_text("{}")
    assert companion_folder(tmp_path, "perch") == mine


@pytest.mark.parametrize("state, emotion, mouth", [
    ("idle", None, 0.0), ("listening", None, 0.0), ("thinking", None, 0.0), ("confirm", None, 0.0),
    ("speaking", None, 0.3), ("speaking", None, 0.9), ("speaking", "happy", 0.3), ("speaking", "happy", 0.9),
    ("speaking", "sad", 0.9), ("speaking", "angry", 0.9), ("speaking", "laugh", 0.9), ("notice", None, 0.0),
    ("sleeping", None, 0.0), ("error", None, 0.0), ("idle", "surprised", 0.0), ("idle", "shy", 0.0),
])
def test_every_look_has_its_own_picture_not_a_fallback(tmp_path, state, emotion, mouth):
    sprites = load_sprites(companion_folder(tmp_path, "perch"))
    for now in (0.0, 1.0, 2.5):
        wanted = pick_frame(Look(state=state, emotion=emotion, mouth=mouth), now)
        assert sprites.has(wanted), wanted


def test_the_notch_pocket_is_upright_with_its_corners_at_the_top():
    from PIL import Image
    from red.avatar.notch import NOTCH_TOP
    meta = json.loads((companions.SHIPPED_DIR / "perch" / "look" / "frames.json").read_text())
    assert meta["notch"]["top"] == NOTCH_TOP                   # the eyes' headroom is measured from there
    img = Image.open(companions.SHIPPED_DIR / "perch" / "look" / meta["notch"]["pocket"]).convert("RGBA")
    assert list(img.size) == meta["notch"]["size"]
    alpha = img.getchannel("A")
    w = img.width
    assert alpha.getpixel((40, 0)) == 255 and alpha.getpixel((w - 40, 0)) == 255   # the corners touch the top
    assert alpha.getpixel((w // 2, 0)) == 0                                        # the eyes' room between them
    assert alpha.getpixel((w // 2, img.height - 10)) == 255                         # the pocket below
    assert alpha.getpixel((0, 0)) == 0 or alpha.getpixel((2, img.height - 1)) == 0  # no white square


def test_perch_is_pale_see_through_and_has_no_white_square():
    from PIL import Image
    meta = json.loads((companions.SHIPPED_DIR / "perch" / "look" / "frames.json").read_text())
    assert meta["opacity"] == pytest.approx(0.6)
    img = Image.open(companions.SHIPPED_DIR / "perch" / "look" / "peek_idle.png").convert("RGBA")
    alpha = img.getchannel("A")
    assert alpha.getpixel((0, 0)) == 0 and alpha.getpixel((img.width // 2, 5)) == 0     # no background
    assert max(alpha.getdata()) <= round(255 * 0.6) + 1                                  # nothing fully solid


# --- Perch's voice: Bella, or Echo from Settings (2026-12-11) -----------------------------------------

def test_perch_speaks_with_bella_and_settings_offer_echo(tmp_path, monkeypatch):
    from red.config import load_settings
    from red.tts_kokoro import DEFAULT_VOICE, PERCH_VOICES, companion_voice
    for var in ("RED_VOICE", "RED_VOICE_SPEED", "RED_COMPANION"):
        monkeypatch.delenv(var, raising=False)
    perch = companions.load("perch", tmp_path)
    assert perch.voice_id == DEFAULT_VOICE == "af_bella" and perch.voices == ("af_bella", "am_echo")
    assert list(PERCH_VOICES) == ["af_bella", "am_echo"]
    settings = load_settings(tmp_path)
    assert settings.voice == "af_bella" and companion_voice(settings) == ("af_bella", 1.0)
    monkeypatch.setenv("RED_VOICE", "am_echo")                      # picked in Settings
    assert companion_voice(load_settings(tmp_path))[0] == "am_echo"


def test_the_example_settings_ship_bella():
    from red.app.env_file import EXAMPLE_ENV
    assert "RED_VOICE=af_bella" in EXAMPLE_ENV.read_text(encoding="utf-8").splitlines()


def test_the_companions_page_offers_no_place_only_a_size(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QFormLayout
    app = QApplication.instance() or QApplication(["test"])  # noqa: F841
    from red.app.companions_page import CompanionsPage
    from red.config import load_settings
    for key in [k for k in os.environ if k.startswith("RED_")]:
        monkeypatch.delenv(key)
    page = CompanionsPage(load_settings(tmp_path))
    layouts = [lay for lay in page.findChildren(QFormLayout) if lay.indexOf(page.placement) >= 0]
    assert layouts and not layouts[0].isRowVisible(page.placement)
    assert layouts[0].isRowVisible(page.size)
    assert "top of the screen" in page.screen_hint.text()
