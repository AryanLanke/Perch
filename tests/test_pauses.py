"""Learning the user's mid-sentence pauses (red/pauses.py, A2g): numbers only, a wait per person."""

import json

from red import pauses
from red.pauses import Pauses


def test_no_wait_until_enough_pauses(tmp_path):
    p = Pauses(tmp_path / "pauses.json")
    for _ in range(pauses.MIN_SAMPLES - 1):
        p.learn(1.0)
    assert p.wait is None                          # not enough samples: the settings default is used
    p.learn(1.0)
    assert p.wait is not None


def test_the_wait_is_the_median_pause_plus_half_a_second(tmp_path):
    p = Pauses(tmp_path / "pauses.json")
    for length in (1.6, 1.8, 1.8, 2.0, 2.2):       # median 1.8
        p.learn(length)
    assert abs(p.wait - 2.3) < 1e-6                # 1.8 + 0.5, inside the 2-3 s range


def test_the_wait_is_clamped_between_two_and_three_seconds(tmp_path):
    quick = Pauses(tmp_path / "q.json")
    for _ in range(pauses.MIN_SAMPLES):
        quick.learn(0.3)                           # median 0.3 + 0.5 = 0.8 -> floor 2.0
    assert quick.wait == pauses.MIN_WAIT
    slow = Pauses(tmp_path / "s.json")
    for _ in range(pauses.MIN_SAMPLES):
        slow.learn(4.0)                            # median 4.0 + 0.5 = 4.5 -> ceiling 3.0
    assert slow.wait == pauses.MAX_WAIT
    mid = Pauses(tmp_path / "m.json")
    for _ in range(pauses.MIN_SAMPLES):
        mid.learn(2.0)                             # 2.0 + 0.5 = 2.5, inside the range
    assert abs(mid.wait - 2.5) < 1e-6


def test_a_breath_between_words_is_not_a_pause(tmp_path):
    p = Pauses(tmp_path / "pauses.json")
    for _ in range(pauses.MIN_SAMPLES + 2):
        p.learn(0.05)                              # under MIN_PAUSE: ignored
    assert p.pauses == [] and p.wait is None


def test_only_numbers_are_kept_and_they_survive_a_restart(tmp_path):
    path = tmp_path / "cache" / "pauses.json"
    p = Pauses(path)
    for _ in range(pauses.RECENT + 4):
        p.learn(1.5)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert set(data) == {"pauses"} and len(data["pauses"]) == pauses.RECENT
    again = Pauses(path)
    assert again.wait == p.wait


def test_learning_can_be_turned_off(tmp_path):
    p = Pauses(tmp_path / "pauses.json", enabled=False)
    for _ in range(pauses.MIN_SAMPLES + 2):
        p.learn(1.5)
    assert p.pauses == [] and p.wait is None


def test_a_broken_file_or_none_is_fine(tmp_path):
    path = tmp_path / "pauses.json"
    path.write_text("{not json", encoding="utf-8")
    assert Pauses(path).pauses == []
    p = Pauses(None)
    for _ in range(pauses.MIN_SAMPLES):
        p.learn(2.0)
    assert abs(p.wait - 2.5) < 1e-6