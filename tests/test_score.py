"""The Perch Score (red/score.py, docs/archive/plan-v1.md 2): points per measure, the report, and a run with fakes."""

import json

import pytest

from red import replay, score
from test_replay import RouteLLM

# Written for several companions with Milo on duty: run in that world (tests/conftest.py with_shelf).
pytestmark = pytest.mark.usefixtures("with_shelf")



def test_the_table_has_every_measure_of_the_plan():
    keys = [m.key for m in score.measures()]
    assert len(keys) == 26 == len(set(keys))


@pytest.mark.parametrize("kind, goal, value, points", [
    ("max", 1.0, 0.8, 1.0), ("max", 1.0, 2.0, 0.5), ("min", 90, 95, 1.0), ("min", 90, 45, 0.5),
    ("zero", 0, 0, 1.0), ("zero", 0, 4, 0.2), ("max", 1.0, None, 0.0),
])
def test_points(kind, goal, value, points):
    m = score.Measure("k", "label", "t", kind, goal, value=value)
    assert m.points == pytest.approx(points)
    assert m.met == (points == 1.0)


def test_unmeasured_counts_zero_but_the_measured_score_is_shown():
    s = score.Score(score.measures())
    assert s.total == 0 and s.of_measured is None
    s.get("dropped").value = 0
    s.get("requests_correct").value = 45
    assert s.total == pytest.approx(round(10 * 1.5 / 26, 1))
    assert s.of_measured == 7.5
    text = score.render(s)
    assert "| Requests dropped silently | 0 | 0 | met |" in text
    assert "comes with A4" in text and "not measured" in text


def test_fill_from_footprint_loaded_and_unloaded():
    s = score.Score(score.measures())
    score.fill_from_footprint(s, {"procs": [{}], "loaded": True, "model": "qwen3.5:4b-q4_K_M", "plugged_in": True,
                                  "ram_gb": 1.8, "commit_gb": 6.4, "vram_gb": 2.95, "free_ram_gb": 3.1})
    assert s.get("idle_loaded_ram").met and s.get("idle_loaded_ram").note.startswith("qwen3.5")
    assert s.get("idle_loaded_commit").value == 6.4 and not s.get("idle_loaded_commit").met
    assert not s.get("idle_unloaded_ram").measured
    s = score.Score(score.measures())
    score.fill_from_footprint(s, {"procs": [{}], "loaded": False, "ram_gb": 0.5, "commit_gb": 1.4, "vram_gb": 0.0})
    assert s.get("idle_unloaded_ram").met
    s = score.Score(score.measures())
    score.fill_from_footprint(s, {"procs": [{}], "loaded": False, "ram_gb": 0.5, "commit_gb": 1.4, "vram_gb": 0.3})
    assert not s.get("idle_unloaded_ram").met                  # VRAM still held counts against it
    s = score.Score(score.measures())
    score.fill_from_footprint(s, {"procs": [], "loaded": False})   # no hidden Milo: nothing measured
    score.fill_from_footprint(s, None)
    assert not any(s.get(k).measured for k in ("idle_loaded_ram", "idle_loaded_commit", "idle_unloaded_ram"))


def test_fill_from_replay():
    s = score.Score(score.measures())
    score.fill_from_replay(s, {"dropped_silently": 1, "asked_for_me": 3, "offline_lines": 173},
                           {"requests": 4, "requests_correct": 3, "stock_lines": 2, "model_lines": 10,
                            "talk_lines": 5, "talk_first_word_median": 1.5, "model_dropped": 1})
    assert s.get("dropped").value == 2
    assert s.get("requests_correct").value == 75
    assert s.get("stock").value == 2
    assert s.get("first_word").value == 1.5


def test_fill_from_lite_reads_the_newest_lite_run(tmp_path):
    s = score.Score(score.measures())
    score.fill_from_lite(s, tmp_path)                       # no Lite run yet: not measured
    assert not s.get("first_word_lite").measured
    for name, median in (("lite-2026-11-14-1932", 3.89), ("lite-2026-11-15-0900", 2.1)):
        (tmp_path / "cache" / "bench" / name).mkdir(parents=True)
        (tmp_path / "cache" / "bench" / name / "lite.json").write_text(json.dumps(
            {"first_word_median": median, "lines": 10, "model": "qwen2.5:3b", "when": name[5:],
             "rows": [{"via": "one"}]}), encoding="utf-8")
    score.fill_from_lite(s, tmp_path)
    m = s.get("first_word_lite")
    assert m.value == 2.1 and m.met and "path one" in m.note


@pytest.fixture
def few_lines(monkeypatch):
    lines = [replay.Line(said="Can you open my downloads folder please", want=["open_folder"], source="t"),
             replay.Line(said="You're crazy.", want=["talk"], source="t"),
             replay.Line(said="Hope.", want=["noise"], source="t")]
    monkeypatch.setattr(replay, "load", lambda folder=None: lines)
    return lines


def test_offline_run_writes_the_report(tmp_path, few_lines):
    out = []
    s = score.run(offline_only=True, home=tmp_path, out_root=tmp_path / "score", say=out.append)
    folder = next((tmp_path / "score").iterdir())
    data = json.loads((folder / "score.json").read_text(encoding="utf-8"))
    assert data["measured"] == 1 and s.get("dropped").value == 0
    assert (folder / "score.md").read_text(encoding="utf-8").startswith("# Perch Score")
    assert any("Replay without a model" in line for line in out)


def test_model_run_is_capped_while_the_user_is_here(tmp_path, few_lines, monkeypatch):
    from red.sim import ollama
    seen = {}

    def fake_client(port=None):
        seen["port"] = port
        llm = RouteLLM()
        llm.base_url = "http://127.0.0.1:1"
        return llm
    monkeypatch.setattr(ollama, "client", fake_client)
    picked = {}
    real_sample = replay.sample
    monkeypatch.setattr(replay, "sample", lambda lines, n, seed=0: picked.setdefault("n", n) and real_sample(lines, n))
    s = score.run(home=tmp_path, out_root=tmp_path / "score", idle=5.0, limit=50, say=lambda *_: None)
    assert picked["n"] == score.BUSY_LINES                   # asked for 50, the user is at the PC
    assert s.get("requests_correct").value == 100
    assert s.get("stock").value == 0 and s.get("first_word").measured


def test_model_option_scores_another_tag(tmp_path, few_lines, monkeypatch):
    from red.sim import ollama
    seen = {}

    def fake_client(port=None, model=None):
        seen["client"] = model
        llm = RouteLLM()
        llm.base_url, llm.model = "http://127.0.0.1:1", model
        return llm

    def fake_persona(port, limit, out_dir, model=None):
        seen["persona"] = model
        return 90.0, "fake"
    monkeypatch.setattr(ollama, "client", fake_client)
    monkeypatch.setattr(score, "_persona_blind", fake_persona)
    s = score.run(home=tmp_path, out_root=tmp_path / "score", idle=5.0, persona=True, say=lambda *_: None,
                  tag="red-qwen3.5-4b-lora")
    assert seen == {"client": "red-qwen3.5-4b-lora", "persona": "red-qwen3.5-4b-lora"}
    assert s.details["model_tag"] == "red-qwen3.5-4b-lora" and s.get("persona_blind").value == 90.0


def test_no_model_means_not_measured(tmp_path, few_lines, monkeypatch):
    from red.sim import ollama

    def no_model(port=None):
        raise RuntimeError("Perch's Ollama isn't running")
    monkeypatch.setattr(ollama, "client", no_model)
    s = score.run(home=tmp_path, out_root=tmp_path / "score", idle=0.0, say=lambda *_: None)
    assert not s.get("requests_correct").measured and s.get("dropped").measured


def test_red_score_is_a_command(monkeypatch):
    from red import __main__ as cli
    got = {}
    monkeypatch.setattr(score, "main", lambda argv: got.setdefault("argv", argv) and 0 or 0)
    assert cli.main(["score", "--offline"]) == 0
    assert got["argv"] == ["--offline"]
