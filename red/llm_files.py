"""Where the model files are, the text-only tag, and fetching llama-server and GGUF files."""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
from pathlib import Path
from .config import Settings
from .downloads import download, safe_extract
from .llm_models import LLAMA_CPP_BUILD, LLAMA_SERVER_ASSETS, LLMError, _LLAMA_GH, _model_spec


log = logging.getLogger(__name__)


TEXT_SUFFIX = "-text"             # the text-only entry of a vision model: "qwen3.5:4b-q4_K_M-text"


PROJECTOR = "application/vnd.ollama.image.projector"


def manifest_path(models_dir: Path, tag: str) -> Path:
    """Where Ollama keeps a library model's manifest under OLLAMA_MODELS (models_dir)."""
    name, _, version = tag.partition(":")
    return models_dir / "manifests" / "registry.ollama.ai" / "library" / name / (version or "latest")


def text_only_tag(models_dir: Path, tag: str) -> str:
    """The same model without its vision projector, as a second Ollama entry; `tag` if there is none.

    Ollama loads a vision model's projector (`--mmproj`, 0.64 GB for qwen3.5:4b) with every load,
    though only describe_screen sends images. Measured on 2026-11-14 (scripts/footprint_probe.py,
    RTX 4050): without it the runner holds 0.85 GB less VRAM and commits 1.0 GB less, with the same
    0.07 s prompt re-read and 53 tokens/s. The entry is a manifest naming the same blobs minus the
    projector layer, written next to the original, so nothing is downloaded or copied.
    """
    src = manifest_path(models_dir, tag)
    try:
        manifest = json.loads(src.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return tag
    layers = manifest.get("layers") or []
    kept = [layer for layer in layers if layer.get("mediaType") != PROJECTOR]
    if len(kept) == len(layers):
        return tag
    text_tag = tag + TEXT_SUFFIX
    data = json.dumps(dict(manifest, layers=kept), separators=(",", ":"))
    dst = manifest_path(models_dir, text_tag)
    try:
        if not dst.is_file() or dst.read_text(encoding="utf-8") != data:
            tmp = dst.with_name(dst.name + ".part")
            tmp.write_text(data, encoding="utf-8")
            os.replace(tmp, dst)
    except OSError as e:
        log.warning("Couldn't write the text-only entry %s (%s); using %s", text_tag, e, tag)
        return tag
    return text_tag


# --- llama.cpp backend -------------------------------------------------------

def detect_gpu(preference: str = "auto") -> str:
    """Pick cuda, vulkan, or cpu for llama-server."""
    if preference != "auto":
        return preference
    smi = shutil.which("nvidia-smi")
    if smi:
        try:
            out = subprocess.run([smi, "-L"], capture_output=True, text=True, timeout=10)
            if out.returncode == 0 and "GPU" in out.stdout:
                return "cuda"
        except (OSError, subprocess.SubprocessError):
            pass
    if (Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "vulkan-1.dll").exists():
        return "vulkan"
    return "cpu"


def ensure_llama_server(settings: Settings, gpu: str) -> Path:
    target = settings.bin_dir / "llama.cpp" / f"{LLAMA_CPP_BUILD}-{gpu}"
    marker = target / ".installed"
    if not marker.exists():
        downloads = settings.cache_dir / "downloads"
        zips = [download(_LLAMA_GH + a.filename, downloads / a.filename, a.sha256)
                for a in LLAMA_SERVER_ASSETS[gpu]]
        if target.exists():
            shutil.rmtree(target)
        target.mkdir(parents=True)
        safe_extract(zips[0], target)
        exe = _find(target, "llama-server.exe")
        for extra in zips[1:]:  # CUDA runtime DLLs go next to the exe
            safe_extract(extra, exe.parent)
        marker.write_text(LLAMA_CPP_BUILD)
        for z in zips:
            z.unlink(missing_ok=True)
    return _find(target, "llama-server.exe")


def _find(target: Path, name: str) -> Path:
    found = next(target.rglob(name), None)
    if not found:
        raise LLMError(f"{name} not found under {target}")
    return found


def ensure_gguf(settings: Settings, name: str) -> Path:
    spec = _model_spec(name)
    llm_dir = settings.models_dir / "llm"
    return [download(spec.url(a.filename), llm_dir / a.filename, a.sha256) for a in spec.files][0]
