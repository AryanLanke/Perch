"""'Your microphone is quiet' (red/mic_level.py, A2e2): numbers only, at most once a week."""

import json

import numpy as np

from red import mic_level
from red.mic_level import ADVICE, MicLevel, peak


class Clock:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


def said(level, seconds=1.0):
    t = np.arange(int(seconds * 16_000)) / 16_000
    return (np.sin(2 * np.pi * 220 * t) * level).astype(np.float32)


def test_peak_ignores_a_click():
    audio = said(0.06)
    audio[100] = 0.9
    assert abs(peak(audio) - 0.06) < 0.005
    assert abs(peak((said(0.5) * 32767).astype(np.int16)) - 0.5) < 0.01
    assert peak(np.zeros(0, np.float32)) == 0.0


def test_quiet_commands_get_the_advice_once_a_week(tmp_path):
    clock = Clock()
    m = MicLevel(tmp_path / "mic-level.json", clock)
    for _ in range(mic_level.RECENT - 1):
        m.heard(said(0.06))
    assert m.advice() is None                       # not enough commands yet
    m.heard(said(0.06))
    assert m.advice() == ADVICE
    assert m.advice() is None                       # said once
    clock.t += mic_level.TELL_EVERY + 1
    assert m.advice() == ADVICE


def test_a_good_level_gets_nothing(tmp_path):
    m = MicLevel(tmp_path / "mic-level.json", Clock())
    for _ in range(mic_level.RECENT):
        m.heard(said(0.3))
    assert m.advice() is None and m.level > mic_level.QUIET_PEAK


def test_only_numbers_are_kept_and_they_survive_a_restart(tmp_path):
    path = tmp_path / "cache" / "mic-level.json"
    clock = Clock()
    m = MicLevel(path, clock)
    for _ in range(mic_level.RECENT + 3):
        m.heard(said(0.05))
    assert m.advice() == ADVICE
    data = json.loads(path.read_text(encoding="utf-8"))
    assert set(data) == {"peaks", "told"} and len(data["peaks"]) == mic_level.RECENT
    again = MicLevel(path, clock)
    assert abs(again.level - m.level) < 1e-3 and again.advice() is None     # told already this week


def test_a_broken_file_or_none_is_fine(tmp_path):
    path = tmp_path / "mic-level.json"
    path.write_text("{not json", encoding="utf-8")
    assert MicLevel(path).peaks == []
    m = MicLevel(None)
    for _ in range(mic_level.RECENT):
        m.heard(said(0.02))
    assert m.advice() == ADVICE
