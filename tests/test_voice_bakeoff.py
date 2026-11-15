"""scripts/voice_bakeoff.py: the pure parts (tags, the decision, the sheet). No model, network or sound."""

import importlib.util
from pathlib import Path

import numpy as np
import pytest

SPEC = importlib.util.spec_from_file_location(
    "voice_bakeoff", Path(__file__).resolve().parents[1] / "scripts" / "voice_bakeoff.py")
vb = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(vb)


def test_tags_are_stripped_for_engines_that_cant_render_them():
    assert vb.strip_tags("[laugh] Okay, okay, you got me there.") == "Okay, okay, you got me there."
    assert vb.strip_tags("Fine. [sigh] Again.") == "Fine. Again."


@pytest.mark.parametrize("tag, heard, aloud", [
    ("laugh", "Laugh. Okay, okay, you got me there.", True),
    ("laugh", "(laughs) Okay, okay, you got me there.", False),     # Whisper's note for a real laugh
    ("laugh", "[LAUGHTER] Okay, you got me.", False),
    ("chuckle", "Chuckle, fair enough.", True),
    ("chuckle", "Fair enough, I'll give you that one.", False),
    ("sigh", "Sigh. Alright, let's try it one more time.", True),
])
def test_a_tag_read_aloud(tag, heard, aloud):
    assert vb.read_aloud(tag, heard) is aloud


def test_numbers_whisper_writes_as_digits_are_the_same_words():
    assert vb.number_words(168) == "one hundred and sixty eight" and vb.number_words(24) == "twenty four"
    assert vb.wer("Twenty-four times seven is one hundred and sixty-eight.", "24 times 7 is 168.") == 0.0
    assert vb.wer("Okay, the timer is set for ten minutes.", "Okay, the timer is set for 10 minutes.") == 0.0
    assert vb.wer("Your code is saved in Documents.", "Your code is saved in documents and the.") > 0


def test_pitch_of_a_tone():
    t = np.arange(int(0.5 * vb.SR)) / vb.SR
    assert vb.median_f0((0.3 * np.sin(2 * np.pi * 150 * t)).astype(np.float32)) == pytest.approx(150, abs=3)


def result(engine, first=0.8, wer=0.05, aloud=0, sound=3):
    return {"engine": engine, "first_audio_median": first, "wer_mean": wer, "tags_read_aloud": aloud,
            "tags_with_sound": sound, "pitch_gap_min": 20.0,
            "companions": {"red": {"voice": "am_michael", "first_audio_s": first, "rtf": 0.3, "wer": wer,
                                   "pitch_hz": 110.0, "clone_s": 1.0}}}


CANDS = [{"id": "kokoro", "repo": "k", "runnable": True, "licence": "apache-2.0", "licence_ok": True},
         {"id": "chatterbox-turbo", "repo": "c", "runnable": True, "licence": "mit", "licence_ok": True},
         {"id": "dia", "repo": "d", "runnable": False, "licence": "apache-2.0", "licence_ok": True,
          "sac": "blocked: WinError 4551"}]


def test_a_fast_clear_engine_is_the_live_one():
    d = vb.decide([result("kokoro", 0.5, 0.02, 0, 0), result("chatterbox-turbo")], CANDS)
    assert d["live_engine"] == "chatterbox-turbo" and d["clip_engine"] == "chatterbox-turbo"
    assert any("dia: not run (blocked" in w for w in d["why"])


def test_a_slow_engine_still_makes_the_clip_banks():
    d = vb.decide([result("kokoro", 0.5, 0.02, 0, 0), result("chatterbox-turbo", first=2.4, wer=0.12)], CANDS)
    assert d["live_engine"] is None and d["clip_engine"] == "chatterbox-turbo"
    assert "chatterbox-turbo: first audio 2.40 s > 1.0 s; word errors 12% > 10%" in d["why"]


def test_an_engine_that_reads_tags_aloud_is_never_live():
    d = vb.decide([result("chatterbox-turbo", aloud=1)], CANDS)
    assert d["live_engine"] is None


def test_kokoro_is_never_the_expressive_engine():
    assert vb.decide([result("kokoro")], CANDS) == {"live_engine": None, "clip_engine": None,
                                                    "why": ["dia: not run (blocked: WinError 4551)"]}


def test_the_report_and_sheet(tmp_path):
    data = {"when": "2026-11-14T20:00", "cpu": "Test CPU", "threads": 4, "candidates": CANDS,
            "results": [result("kokoro"), result("chatterbox-turbo")]}
    data["decision"] = vb.decide(data["results"], CANDS)
    report = vb.render_report(data)
    assert "**Live engine for Plus:** chatterbox-turbo" in report and "| chatterbox-turbo | 0.80 s | 5% |" in report
    sheet = vb.render_sheet(data)
    assert sheet.startswith("<!doctype html>") and 'src="clips/chatterbox-turbo-asha-laugh.wav"' in sheet
    assert "prefers-color-scheme: dark" in sheet


def test_the_pinned_files():
    files = vb.cbt_files()
    assert "tokenizer.json" in files and "onnx/language_model_q4.onnx_data" in files
    assert "onnx/conditional_decoder.onnx" in files and len(vb.CBT_REV) == 40
