"""red/footprint.py: Red's process tree, roles, totals and the footprint targets (no real processes)."""

from __future__ import annotations

import json

from red import footprint
from red.footprint import GB, MB, Footprint, Proc, by_part, render, roots_from, tree


def _procs():
    return [
        Proc(1, 0, "explorer.exe", created=1),
        Proc(10, 1, "pythonw.exe", r"D:\RED\.venv\Scripts\pythonw.exe", created=10),
        Proc(11, 10, "pythonw.exe", r"C:\Python311\pythonw.exe", ram=500 * MB, commit=GB, created=11),
        Proc(12, 11, "ollama.exe", r"D:\RED\bin\ollama\ollama.exe", created=12),
        Proc(13, 12, "llama-server.exe", ram=3 * GB, commit=8 * GB, created=13, vram=4 * GB),
        Proc(14, 13, "conhost.exe", created=14),
        Proc(15, 12, "conhost.exe", created=14),
        Proc(16, 11, "python.exe", r"D:\RED\searxng\red-1\venv\Scripts\python.exe", created=16),
        Proc(17, 16, "python.exe", r"C:\Python311\python.exe", ram=70 * MB, created=17),
        Proc(20, 1, "pythonw.exe", r"C:\Python311\pythonw.exe", commit=500 * MB, created=20),
        Proc(30, 1, "chrome.exe", created=30),
        # a stranger whose parent id is Red's but who is older than Red: a reused id
        Proc(40, 11, "notepad.exe", created=5),
    ]


def _roles(out):
    return {p.pid: p.role for p in out}


def test_tree_finds_every_red_process_with_its_role():
    out = tree({10: "Red", 20: "hotkey helper"}, _procs())
    assert _roles(out) == {10: "Red (launcher)", 11: "Red", 12: "Ollama", 13: "model runner", 14: "model runner",
                           15: "Ollama", 16: "SearXNG (launcher)", 17: "SearXNG", 20: "hotkey helper"}


def test_a_reused_parent_id_does_not_pull_in_a_stranger():
    assert 40 not in _roles(tree({10: "Red"}, _procs()))
    assert 30 not in _roles(tree({10: "Red"}, _procs()))


def test_no_roots_no_processes():
    assert tree({}, _procs()) == []
    assert tree({999: "Red"}, _procs()) == []


def test_parts_fold_launchers_and_consoles():
    parts = by_part(tree({10: "Red", 20: "hotkey helper"}, _procs()))
    assert list(parts) == ["Red", "Ollama", "model runner", "SearXNG", "hotkey helper"]
    assert [p.pid for p in parts["model runner"]] == [13, 14]


def test_totals_and_targets_with_the_model_loaded():
    fp = Footprint("now", procs=tree({10: "Red", 20: "hotkey helper"}, _procs()), model="qwen3.5:4b-q4_K_M")
    assert fp.loaded
    assert fp.commit == GB + 8 * GB + 500 * MB
    assert fp.vram == 4 * GB
    assert [(w, m) for w, _, m in fp.targets()] == [("RAM in use, model loaded", False),
                                                    ("committed, model loaded", False)]


def test_targets_with_the_model_unloaded():
    procs = [p for p in _procs() if p.pid != 13]
    fp = Footprint("now", procs=tree({10: "Red"}, procs))
    assert not fp.loaded
    assert [(w, m) for w, _, m in fp.targets()] == [("RAM in use, model unloaded", True),
                                                    ("VRAM, model unloaded", True)]


def test_a_runner_process_means_loaded_even_without_an_answer_from_ollama():
    fp = Footprint("now", procs=tree({10: "Red"}, _procs()))
    assert fp.loaded and not fp.model


def test_render_shows_one_row_per_part_and_the_verdicts():
    fp = Footprint("2026-11-14 21:00:00", procs=tree({10: "Red", 20: "hotkey helper"}, _procs()),
                   plugged_in=True, model="qwen3.5:4b-q4_K_M", model_vram=3 * GB)
    text = render(fp)
    assert "plugged in" in text
    assert "model runner    13 +1" in text or "model runner" in text
    assert "All of Red" in text and "9.49 GB" in text
    assert "OVER  committed, model loaded" in text
    assert "qwen3.5:4b-q4_K_M loaded" in text


def test_render_says_when_red_is_not_running():
    fp = Footprint("now", notes=["no hidden Red is running (no red.pid)"])
    assert "no hidden Red" in render(fp)
    assert fp.targets() == []


def test_battery_is_called_out():
    fp = Footprint("now", procs=tree({10: "Red"}, _procs()), plugged_in=False)
    assert "ON BATTERY" in render(fp)


def test_to_dict_is_json_with_the_numbers_the_score_reads():
    fp = Footprint("now", procs=tree({10: "Red"}, _procs()), model="m")
    d = json.loads(json.dumps(fp.to_dict()))
    assert d["loaded"] is True and d["commit_gb"] == 9.0 and d["vram_gb"] == 4.0
    assert {t["what"] for t in d["targets"]} == {"RAM in use, model loaded", "committed, model loaded"}
    assert len(d["procs"]) == 8


def test_roots_come_from_the_pid_files(tmp_path):
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "red.pid").write_text("10", encoding="ascii")
    (tmp_path / "logs" / "red-hotkey.pid").write_text("junk", encoding="ascii")
    assert roots_from(tmp_path) == {10: "Red"}
    assert roots_from(tmp_path / "nowhere") == {}


def test_listening_port_reads_netstat():
    class R:
        stdout = ("  TCP    127.0.0.1:64385        0.0.0.0:0              LISTENING       12\n"
                  "  TCP    127.0.0.1:5000         0.0.0.0:0              LISTENING       99\n")
    assert footprint.listening_port({12}, runner=lambda *a, **k: R) == 64385
    assert footprint.listening_port({7}, runner=lambda *a, **k: R) is None
    assert footprint.listening_port(set(), runner=lambda *a, **k: R) is None


def test_the_real_snapshot_has_this_process():
    import os
    me = [p for p in footprint.snapshot() if p.pid == os.getpid()]
    assert me and me[0].exe.lower().startswith("python")
    filled = footprint.fill(me[0])
    assert filled.ram > 0 and filled.commit > 0 and filled.created > 0
