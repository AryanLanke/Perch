"""Light on the PC (docs/archive/plan-v1.md A2c step 2): the text-only entry, Perch's own Ollama options and runner settings."""

from __future__ import annotations

import json

import pytest

from red import llm
from red.config import load_settings

FULL = {"schemaVersion": 2, "config": {"digest": "sha256:cfg"},
        "layers": [{"mediaType": llm.PROJECTOR, "digest": "sha256:proj", "size": 675569120},
                   {"mediaType": "application/vnd.ollama.image.model", "digest": "sha256:weights", "size": 2648593216},
                   {"mediaType": "application/vnd.ollama.image.template", "digest": "sha256:tpl", "size": 13}],
        "runner": "llamacpp", "format": "gguf"}


def _write(models, tag, manifest):
    path = llm.manifest_path(models, tag)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return path


def test_manifest_path_follows_ollamas_layout(tmp_path):
    assert llm.manifest_path(tmp_path, "qwen3.5:4b-q4_K_M") == \
        tmp_path / "manifests" / "registry.ollama.ai" / "library" / "qwen3.5" / "4b-q4_K_M"
    assert llm.manifest_path(tmp_path, "phi").name == "latest"


def test_text_only_entry_is_the_same_blobs_without_the_projector(tmp_path):
    _write(tmp_path, "qwen3.5:4b-q4_K_M", FULL)
    assert llm.text_only_tag(tmp_path, "qwen3.5:4b-q4_K_M") == "qwen3.5:4b-q4_K_M-text"
    text = json.loads(llm.manifest_path(tmp_path, "qwen3.5:4b-q4_K_M-text").read_text(encoding="utf-8"))
    assert [layer["digest"] for layer in text["layers"]] == ["sha256:weights", "sha256:tpl"]
    assert text["config"] == FULL["config"] and text["runner"] == "llamacpp"
    original = json.loads(llm.manifest_path(tmp_path, "qwen3.5:4b-q4_K_M").read_text(encoding="utf-8"))
    assert original == FULL                                  # the original is never touched
    assert not list(tmp_path.rglob("*.part"))


def test_text_only_entry_is_rewritten_only_when_it_changed(tmp_path):
    _write(tmp_path, "qwen3.5:4b-q4_K_M", FULL)
    llm.text_only_tag(tmp_path, "qwen3.5:4b-q4_K_M")
    dst = llm.manifest_path(tmp_path, "qwen3.5:4b-q4_K_M-text")
    before = dst.stat().st_mtime_ns
    llm.text_only_tag(tmp_path, "qwen3.5:4b-q4_K_M")
    assert dst.stat().st_mtime_ns == before
    _write(tmp_path, "qwen3.5:4b-q4_K_M", dict(FULL, config={"digest": "sha256:new"}))   # a new pull
    llm.text_only_tag(tmp_path, "qwen3.5:4b-q4_K_M")
    assert json.loads(dst.read_text(encoding="utf-8"))["config"] == {"digest": "sha256:new"}


def test_no_projector_or_no_manifest_keeps_the_tag(tmp_path):
    _write(tmp_path, "qwen2.5:3b-instruct-q4_K_M", dict(FULL, layers=FULL["layers"][1:]))
    assert llm.text_only_tag(tmp_path, "qwen2.5:3b-instruct-q4_K_M") == "qwen2.5:3b-instruct-q4_K_M"
    assert llm.text_only_tag(tmp_path, "missing:tag") == "missing:tag"
    bad = llm.manifest_path(tmp_path, "broken:x")
    bad.parent.mkdir(parents=True)
    bad.write_text("{not json", encoding="utf-8")
    assert llm.text_only_tag(tmp_path, "broken:x") == "broken:x"


def test_only_a_request_with_images_uses_the_full_model():
    c = llm.OllamaClient("http://x", "qwen3.5:4b-q4_K_M-text", "15m", vision=True,
                         vision_model="qwen3.5:4b-q4_K_M", options={"num_ctx": 8192, "num_batch": 512})
    talk = c._body("s", "hi", {}, 0.0, None, None, stream=False)
    assert talk["model"] == "qwen3.5:4b-q4_K_M-text" and talk["keep_alive"] == "15m"
    assert talk["options"]["num_batch"] == 512 and talk["options"]["num_ctx"] == 8192
    look = c._body("s", "what's this?", {}, 0.0, None, ["aW1n"], stream=False)
    assert look["model"] == "qwen3.5:4b-q4_K_M" and look["messages"][-1]["images"] == ["aW1n"]
    assert look["keep_alive"] == llm.VISION_KEEP_ALIVE             # gone again soon after the look
    assert look["options"] == talk["options"]


def test_without_a_text_entry_images_go_to_the_one_model():
    c = llm.OllamaClient("http://x", "qwen3.5:4b-q4_K_M", "15m", vision=True)
    look = c._body("s", "u", {}, 0.0, None, ["aW1n"], stream=False)
    assert look["model"] == "qwen3.5:4b-q4_K_M" and look["keep_alive"] == "15m"
    blind = llm.OllamaClient("http://x", "m", vision=False, vision_model="v")
    assert blind._body("s", "u", {}, 0.0, None, ["aW1n"], stream=False)["model"] == "m"


@pytest.fixture
def settings(monkeypatch, tmp_path):
    for name in ("RED_LLM_URL", "RED_LLM_BACKEND", "RED_LLM_MODEL", "RED_LLM_TAG"):
        monkeypatch.delenv(name, raising=False)
    return load_settings(tmp_path)


def _fake_ollama(monkeypatch, listed):
    monkeypatch.setattr(llm.OllamaClient, "has_model", lambda self: self.model in listed)
    monkeypatch.setattr(llm.OllamaClient, "pull", lambda self: pytest.fail("no pull"))


def test_connect_chats_on_the_text_entry_of_reds_own_ollama(monkeypatch, settings):
    _write(settings.models_dir / "ollama", "qwen3.5:4b-q4_K_M", FULL)
    _fake_ollama(monkeypatch, {"qwen3.5:4b-q4_K_M", "qwen3.5:4b-q4_K_M-text"})
    monkeypatch.setattr(llm, "start_ollama", lambda s: ("http://127.0.0.1:5", object()))
    client, _ = llm.connect(settings)
    assert client.model == "qwen3.5:4b-q4_K_M-text" and client.vision_model == "qwen3.5:4b-q4_K_M"
    assert client.options == llm.OWN_OLLAMA_OPTIONS


def test_connect_falls_back_when_ollama_does_not_list_the_text_entry(monkeypatch, settings):
    _write(settings.models_dir / "ollama", "qwen3.5:4b-q4_K_M", FULL)
    _fake_ollama(monkeypatch, {"qwen3.5:4b-q4_K_M"})
    monkeypatch.setattr(llm, "start_ollama", lambda s: ("http://127.0.0.1:5", object()))
    client, _ = llm.connect(settings)
    assert client.model == "qwen3.5:4b-q4_K_M" and client.vision_model is None


def test_a_local_tag_chats_and_the_model_still_takes_the_screenshots(monkeypatch, tmp_path, settings):
    monkeypatch.setenv("RED_LLM_TAG", "red-qwen3.5-4b-lora")
    settings = load_settings(tmp_path)
    assert settings.llm_tag == "red-qwen3.5-4b-lora" and settings.llm_model == "qwen3.5-4b"
    _write(settings.models_dir / "ollama", "qwen3.5:4b-q4_K_M", FULL)
    _fake_ollama(monkeypatch, {"qwen3.5:4b-q4_K_M", "qwen3.5:4b-q4_K_M-text", "red-qwen3.5-4b-lora:latest"})
    monkeypatch.setattr(llm, "start_ollama", lambda s: ("http://127.0.0.1:5", object()))
    client, _ = llm.connect(settings)
    assert client.model == "red-qwen3.5-4b-lora:latest" and client.vision_model == "qwen3.5:4b-q4_K_M"
    assert client.thinking and client.options == llm.OWN_OLLAMA_OPTIONS


def test_a_local_tag_ollama_does_not_list_is_never_pulled(monkeypatch, tmp_path, settings):
    monkeypatch.setenv("RED_LLM_TAG", "gone-lora")
    settings = load_settings(tmp_path)
    _write(settings.models_dir / "ollama", "qwen3.5:4b-q4_K_M", FULL)
    _fake_ollama(monkeypatch, {"qwen3.5:4b-q4_K_M", "qwen3.5:4b-q4_K_M-text"})
    monkeypatch.setattr(llm, "start_ollama", lambda s: ("http://127.0.0.1:5", object()))
    client, _ = llm.connect(settings)
    assert client.model == "qwen3.5:4b-q4_K_M-text" and client.vision_model == "qwen3.5:4b-q4_K_M"


def test_someone_elses_ollama_is_used_as_it_is(monkeypatch, settings):
    _write(settings.models_dir / "ollama", "qwen3.5:4b-q4_K_M", FULL)
    _fake_ollama(monkeypatch, {"qwen3.5:4b-q4_K_M"})
    monkeypatch.setattr(llm, "start_ollama", lambda s: ("http://127.0.0.1:11434", None))
    client, server = llm.connect(settings)
    assert server is None and client.model == "qwen3.5:4b-q4_K_M" and client.vision_model is None
    assert client.options == {}                  # their Ollama, their batch size
    assert not llm.manifest_path(settings.models_dir / "ollama", "qwen3.5:4b-q4_K_M-text").exists()


def test_runner_env_caps_the_prompt_cache_unless_the_user_set_it():
    assert llm.runner_env({}) == {"LLAMA_ARG_CACHE_RAM": "1024", "LLAMA_ARG_CTX_CHECKPOINTS": "4"}
    assert llm.runner_env({"LLAMA_ARG_CACHE_RAM": "0"}) == {"LLAMA_ARG_CTX_CHECKPOINTS": "4"}


def test_start_ollama_hands_the_runner_settings_to_ollama(monkeypatch, settings):
    seen = {}

    class Server:
        def __init__(self, name, cmd, url, log, env):
            seen["env"] = env

        def start(self, timeout):
            pass

    monkeypatch.delenv("LLAMA_ARG_CACHE_RAM", raising=False)
    monkeypatch.setattr(llm, "http_ok", lambda url: False)
    monkeypatch.setattr(llm, "ensure_ollama", lambda s: settings.bin_dir / "ollama" / "ollama.exe")
    monkeypatch.setattr(llm, "ManagedServer", Server)
    monkeypatch.setattr(llm, "learn_gpu_library", lambda *a: True)
    llm.start_ollama(settings)
    assert seen["env"]["LLAMA_ARG_CACHE_RAM"] == "1024" and seen["env"]["LLAMA_ARG_CTX_CHECKPOINTS"] == "4"


def test_the_sim_client_talks_to_the_model_as_red_does(monkeypatch):
    from red.sim import ollama
    monkeypatch.setattr(ollama, "listed", lambda port: {"qwen3.5:4b-q4_K_M", "qwen3.5:4b-q4_K_M-text"})
    asked = []
    monkeypatch.setattr(ollama, "loaded_context", lambda port, model: asked.append(model) or 8192)
    c = ollama.client(5)
    assert c.model == "qwen3.5:4b-q4_K_M-text" and c.vision_model == "qwen3.5:4b-q4_K_M"
    assert c.options == {"num_ctx": 8192, **llm.OWN_OLLAMA_OPTIONS}     # the size it's loaded with now
    assert asked == ["qwen3.5:4b-q4_K_M-text"]
    monkeypatch.setattr(ollama, "loaded_context", lambda port, model: None)
    monkeypatch.setattr(ollama, "red_context", lambda: 6144)
    assert ollama.client(5).options["num_ctx"] == 6144                  # not loaded: the voice loop's size
    monkeypatch.setattr(ollama, "listed", lambda port: {"qwen3.5:4b-q4_K_M"})
    c = ollama.client(5)
    assert c.model == "qwen3.5:4b-q4_K_M" and c.vision_model is None


_IMPORT_PROBE = """
import os, sys
import red, numpy
print(os.environ.get("OPENBLAS_NUM_THREADS"))
if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes
    class PMC(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
            (n, ctypes.c_size_t) for n in "abcdefghi"]
    pmc = PMC(); pmc.cb = ctypes.sizeof(PMC)
    ctypes.windll.psapi.GetProcessMemoryInfo(wintypes.HANDLE(-1), ctypes.byref(pmc), pmc.cb)
    print(pmc.i)   # PrivateUsage
"""


def _probe(env_value: str | None):
    import os
    import subprocess
    import sys
    env = {k: v for k, v in os.environ.items() if k != "OPENBLAS_NUM_THREADS"}
    if env_value is not None:
        env["OPENBLAS_NUM_THREADS"] = env_value
    out = subprocess.run([sys.executable, "-c", _IMPORT_PROBE], env=env,
                         capture_output=True, text=True, timeout=60, check=True).stdout.split()
    return out


def test_importing_red_keeps_numpy_to_one_blas_thread():
    # 16 OpenBLAS threads commit 0.49 GB on import (Ryzen 7, 2026-11-15); one commits about 9 MB.
    out = _probe(None)
    assert out[0] == "1"
    if len(out) > 1:
        assert int(out[1]) < 200 * 2**20


def test_the_users_own_blas_threads_win():
    assert _probe("3")[0] == "3"


def test_the_hotkey_watcher_loads_no_numpy_or_audio():
    # It runs all day next to Milo; with numpy it committed 0.5 GB (docs/archive/plan-v1.md A2c step 5).
    import subprocess
    import sys
    code = ("import sys, red.__main__, red.background, red.hotkeys; "
            "print(sorted(m for m in ('numpy', 'sounddevice', 'onnxruntime', 'faster_whisper') if m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, check=True)
    assert out.stdout.strip() == "[]"


def test_the_listener_still_offers_normalize_hotkey():
    from red import hotkeys, listener
    assert listener.normalize_hotkey is hotkeys.normalize_hotkey
    assert hotkeys.normalize_hotkey("Ctrl+Alt+R") == "<ctrl>+<alt>+r"
