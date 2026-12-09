"""scripts/heavy.py: one heavy session at a time (docs/archive/plan-v1.md "How a session works")."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_spec = importlib.util.spec_from_file_location("heavy", Path(__file__).parent.parent / "scripts" / "heavy.py")
heavy = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(heavy)


def test_one_track_at_a_time_and_the_same_track_may_take_it_again(tmp_path):
    lock = tmp_path / "heavy.lock"
    assert heavy.take("A", "sim run", path=lock, now=1000) == (True, None)
    ok, other = heavy.take("B", "renders", path=lock, now=1010)
    assert not ok and other["track"] == "A" and other["what"] == "sim run"
    assert heavy.take("A", "score", path=lock, now=1020)[0]
    assert not heavy.release("B", path=lock)              # not B's to give back
    assert heavy.release("A", path=lock)
    assert heavy.take("B", "renders", path=lock, now=1030)[0]


def test_a_stale_lock_or_one_whose_process_is_gone_is_free(tmp_path):
    lock = tmp_path / "heavy.lock"
    heavy.take("A", "training", path=lock, now=1000)
    assert heavy.holder(lock, now=1000 + heavy.STALE_SECONDS + 1) is None
    heavy.take("A", "sim run", pid=4242, path=lock, now=1000)
    assert heavy.holder(lock, now=1001, alive=lambda pid: True)["pid"] == 4242
    assert heavy.holder(lock, now=1001, alive=lambda pid: False) is None
    assert heavy.take("B", "renders", path=lock, now=1001, alive=lambda pid: False)[0]


def test_a_missing_or_broken_lock_is_free(tmp_path):
    lock = tmp_path / "heavy.lock"
    assert heavy.holder(lock) is None
    lock.write_text("not json", encoding="utf-8")
    assert heavy.holder(lock) is None and heavy.take("A", "x", path=lock)[0]
