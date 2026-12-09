"""red.bench, the tier benchmark: the tier pick, the measurements with fakes, the saved file. No model,
GPU, voice or network is used."""

import json
import subprocess

import numpy as np
import pytest

from red import bench
from red import hardware as h


def m(gpu=None, ram=16.0, hidden=False, free_ram=8.0):
    return bench.Machine(gpu_gb=gpu, ram_gb=ram, ram_free_gb=free_ram, gpu_hidden=hidden)


@pytest.mark.parametrize("gpu, hidden, tier, model", [
    (None, False, "lite", h.CPU_MODEL),
    (0.5, False, "lite", h.CPU_MODEL),           # integrated graphics
    (4.0, False, "standard", "qwen3.5-4b"),      # RTX 3050 laptop
    (6.0, False, "plus", "qwen3.5-4b"),          # this PC's RTX 4050
    (12.0, False, "plus", "qwen3.5-9b"),
    (6.0, True, "lite", h.CPU_MODEL),            # --hide-gpu
])
def test_the_hardware_tier(gpu, hidden, tier, model):
    t = bench.hardware_tier(m(gpu, hidden=hidden))
    assert (t.name, t.model) == (tier, model)
    assert t.target == bench.TARGET[tier]
    assert t.live_voice is False                 # no live engine has passed the bake-off


def test_the_live_voice_only_on_plus_once_an_engine_passed(monkeypatch):
    monkeypatch.setattr(bench, "LIVE_ENGINE", "some-engine")
    assert bench.hardware_tier(m(6.0)).live_voice is True
    assert bench.hardware_tier(m(4.0)).live_voice is False


def timings(whisper=0.3, model=0.5, voice=0.2, on_gpu=True):
    return bench.Timings(llm_model="qwen3.5:4b-q4_K_M", llm_on_gpu=on_gpu, whisper_s=whisper,
                         llm_first_sentence_s=model, kokoro_first_s=voice)


def test_first_word_is_hearing_plus_model_plus_voice():
    assert timings().first_word == pytest.approx(1.0)
    assert bench.Timings(whisper_s=0.3).first_word is None


def test_pick_keeps_the_hardware_tier_when_it_is_fast_enough():
    tier = bench.pick(m(6.0), timings())
    assert tier.name == "plus" and tier.first_word == pytest.approx(1.0) and tier.meets_target


def test_pick_steps_down_to_lite_when_the_model_fell_off_the_gpu():
    tier = bench.pick(m(4.0), timings(on_gpu=False))
    assert tier.name == "lite" and "didn't fit on the GPU" in tier.why
    assert tier.model == h.CPU_MODEL and tier.first_word is None


def test_pick_steps_down_when_the_gpu_is_slower_than_lite_anyway():
    tier = bench.pick(m(4.0), timings(model=3.0))
    assert tier.name == "lite" and "3.5 s on the GPU" in tier.why


def test_a_slow_gpu_under_lite_target_stays_on_the_gpu():
    tier = bench.pick(m(6.0), timings(model=1.5))
    assert tier.name == "plus" and tier.meets_target is False


class FakeOllama:
    def __init__(self, tags=("qwen3.5:4b-q4_K_M",), ps=None):
        self.tags, self.ps, self.posts = tags, ps or [], []

    def get(self, url, timeout=5.0):
        if url.endswith("/api/tags"):
            return {"models": [{"name": t} for t in self.tags]}
        return {"models": self.ps}

    def post(self, url, body, timeout=300.0):
        self.posts.append(body)
        if len(self.posts) == 1:
            return {"load_duration": 2_000_000_000}
        return {"eval_count": 40, "eval_duration": 1_000_000_000, "prompt_eval_count": 50,
                "prompt_eval_duration": 100_000_000, "total_duration": 1_200_000_000}


def test_measure_llm_reads_ollamas_numbers_and_never_reloads_the_users_model():
    o = FakeOllama(ps=[{"name": "qwen3.5:4b-q4_K_M", "size_vram": 3_000_000_000, "context_length": 6144}])
    t = bench.Timings()
    bench.measure_llm("http://x", "qwen3.5:4b-q4_K_M", t, post=o.post, get=o.get)
    assert t.llm_load_s == 2.0 and t.llm_tps == 40.0 and t.llm_prompt_tps == 500.0
    assert t.llm_on_gpu is True
    # prompt 0.1 s + 14 tokens at 40/s (the wall-clock overhead is tiny with a fake)
    assert t.llm_first_sentence_s == pytest.approx(0.1 + 14 / 40, abs=0.05)
    assert all(p["options"]["num_ctx"] == 6144 for p in o.posts)       # the loaded context
    assert all(p["system"] == bench.chat_prompt() for p in o.posts)
    assert "keep_alive" not in o.posts[1]


def test_a_probe_gives_the_memory_back_and_runs_on_the_cpu():
    o = FakeOllama(tags=("qwen2.5:3b-instruct-q4_K_M",),
                   ps=[{"name": "qwen2.5:3b-instruct-q4_K_M", "size_vram": 0}])
    t = bench.Timings()
    bench.measure_llm("http://x", "qwen2.5:3b-instruct-q4_K_M", t, options=bench.lite_options(),
                      post=o.post, get=o.get, unload=True)
    assert o.posts[1]["keep_alive"] == 0
    assert o.posts[1]["options"]["num_gpu"] == 0 and o.posts[1]["options"]["num_thread"] == 4
    assert t.llm_on_gpu is False


def test_a_model_that_isnt_downloaded_is_a_note_not_a_crash():
    o = FakeOllama(tags=())
    t = bench.Timings()
    bench.measure_llm("http://x", "qwen3.5:4b-q4_K_M", t, post=o.post, get=o.get)
    assert not o.posts and t.llm_tps is None and "isn't downloaded" in t.notes[0]


class FakeEngine:
    def create(self, text, voice, speed=1.0):
        return np.zeros(24000 * max(1, len(text) // 20), np.float32)


class FakeEar:
    device = "cpu"

    def load(self):
        pass

    def transcribe(self, audio):
        assert audio.dtype == np.float32
        return "Hey Milo, could you think of a good name for a black cat?"


def test_measure_voice_with_fakes(tmp_path):
    t = bench.Timings()
    bench.measure_voice(None, t, whisper_model="base.en", whisper_device="cpu", engine=FakeEngine(),
                        transcriber=FakeEar())
    assert t.kokoro_first_s is not None and t.kokoro_rtf is not None
    assert t.whisper_s is not None and t.whisper_device == "cpu" and "black cat" in t.heard


def test_a_broken_voice_is_a_note():
    class Broken:
        def create(self, *a, **k):
            raise RuntimeError("no model")
    t = bench.Timings()
    bench.measure_voice(None, t, whisper_model="base.en", whisper_device="cpu", engine=Broken(),
                        transcriber=FakeEar())
    assert t.kokoro_first_s is None and "Kokoro couldn't be measured" in t.notes[0]


def test_resampling_to_16k():
    out = bench.to_16k(np.ones(24000, np.float32))
    assert out.size == 16000 and out.dtype == np.float32


def result(name="plus"):
    tier = bench.Tier(name, "qwen3.5-4b", "base.en", "cpu", False, "a 6 GB GPU", 1.0, 0.9)
    return {"when": "now", "machine": {}, "timings": {"first_word": 0.9, "whisper_s": 0.3,
                                                      "llm_first_sentence_s": 0.4, "llm_tps": 40,
                                                      "kokoro_first_s": 0.2, "notes": []},
            "tier": bench.asdict(tier)}


def test_save_and_load_keep_the_users_override(tmp_path):
    assert bench.current_tier(tmp_path) is None
    bench.save(result(), tmp_path)
    assert bench.current_tier(tmp_path) == "plus"
    data = json.loads(bench.tier_path(tmp_path).read_text())
    data["override"] = "lite"
    bench.tier_path(tmp_path).write_text(json.dumps(data))
    bench.save(result("standard"), tmp_path)
    assert bench.current_tier(tmp_path) == "lite"
    assert len(list((tmp_path / "cache" / "bench").glob("*.json"))) == 2


def test_describe_and_env_values():
    text = bench.describe(result())
    assert text.startswith("Tier: Plus (a 6 GB GPU)") and "First word about 0.90 s" in text
    assert bench.env_values(result()["tier"]) == {"RED_LLM_MODEL": "qwen3.5-4b", "RED_WHISPER_MODEL": "base.en",
                                                  "RED_WHISPER_DEVICE": "cpu"}


def test_a_hidden_gpu_run_never_becomes_this_pcs_tier(tmp_path, monkeypatch):
    class S:
        home = tmp_path
    monkeypatch.setattr(bench, "run", lambda settings, hide, port: result("lite"))
    assert bench.main(["--hide-gpu"], settings=S()) == 0
    assert not bench.tier_path(tmp_path).exists()
    assert list((tmp_path / "cache" / "bench").glob("hidden-gpu-*.json"))
    assert bench.main([], settings=S()) == 0
    assert bench.current_tier(tmp_path) == "lite"


def test_the_lite_summary_and_report(tmp_path):
    rows = [{"said": "hi", "heard": "Hi.", "via": "talk", "tool": "none", "hear_s": 0.2, "model_s": 1.0,
             "voice_s": 0.4, "first_word": 1.6, "reply": "Hey.", "problems": []},
            {"said": "a | b", "heard": "a b", "via": "router", "tool": "none", "hear_s": 0.3, "model_s": 4.0,
             "voice_s": 0.5, "first_word": 4.8, "reply": "Done.", "problems": ["x"]},
            {"said": "yo", "heard": "Yo.", "via": "talk", "tool": "none", "hear_s": 0.2, "model_s": 1.5,
             "voice_s": 0.4, "first_word": 2.1, "reply": "Yo.", "problems": []}]
    r = bench.summarize_lite(rows, m(hidden=True), 4, "qwen2.5:3b-instruct-q4_K_M")
    assert r["first_word_median"] == 2.1 and r["met"] and r["problems"] == 1
    text = bench.render_lite(r)
    assert "**First word 2.1 s median** over 3 talk lines" in text and "a / b" in text
    out = tmp_path / "cache" / "bench" / "lite-2026-11-14-1900"
    out.mkdir(parents=True)
    (out / "lite.json").write_text(json.dumps(r))
    assert bench.latest_lite(tmp_path)["first_word_median"] == 2.1
    assert bench.summarize_lite([], m(), 4, "x")["met"] is False


def test_the_lite_run_refuses_without_free_ram(monkeypatch, tmp_path):
    monkeypatch.setattr(bench, "machine", lambda hide_gpu: m(free_ram=1.0, hidden=True))
    monkeypatch.setattr(bench, "hide_gpu", lambda: None)

    class S:
        home = tmp_path
    with pytest.raises(RuntimeError, match="RAM is free"):
        bench.lite_run(S())


def test_gpu_free_memory_from_nvidia_smi():
    def run(argv, **kw):
        assert argv[1] == "--query-gpu=memory.total,memory.free"
        return subprocess.CompletedProcess(argv, 0, stdout="6141, 2014\n2048, 2000\n", stderr="")
    assert h.gpu_free_gb(run=run, which=lambda n: "nvidia-smi") == pytest.approx(1.967, 0.01)
    assert h.gpu_free_gb(run=None, which=lambda n: None) is None


def test_the_app_shows_the_tier(tmp_path):
    from red.app import status
    assert "Not tested yet" in status.tier_text(tmp_path)
    bench.save(result(), tmp_path)
    assert status.tier_text(tmp_path) == "Plus (a 6 GB GPU), first word about 0.9 s"
    data = json.loads(bench.tier_path(tmp_path).read_text())
    bench.tier_path(tmp_path).write_text(json.dumps(data | {"override": "lite"}))
    assert status.tier_text(tmp_path) == "Lite (your choice)"


def test_the_cli_hands_bench_its_own_options(monkeypatch):
    from red import __main__ as cli
    seen = []
    monkeypatch.setattr(bench, "main", lambda argv: seen.append(argv) or 0)
    assert cli.main(["bench", "--hide-gpu"]) == 0
    assert seen == [["--hide-gpu"]]
