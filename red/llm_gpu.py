"""Which graphics library Ollama uses on this PC, and the environment its runner gets."""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path


GPU_LIBRARY_FILE = "ollama-gpu-library.txt"


def ollama_gpu_env(library_file: Path | None = None, libs_dir: Path | None = None,
                   which=shutil.which, environ=os.environ) -> dict[str, str]:
    """Settings that make Ollama's start faster on this PC (docs/archive/plan-v1.md task 2.1).

    Ollama 0.40 probes every GPU library it ships before it answers: Vulkan, cuda_v12 and
    cuda_v13. Measured on an RTX 4050 laptop with 15 GB of RAM, mostly in use:
    - The Vulkan probe of the AMD integrated GPU took 5-25 s, only for Ollama to drop it
      ("dropping integrated GPU"). With NVIDIA's driver present, CUDA runs the model, so
      Vulkan is turned off. A PC whose only GPU is AMD or Intel keeps Vulkan.
    - Probing both CUDA builds (2 GB of DLLs) took about 20 s on every start; pinned to the
      one this GPU uses (OLLAMA_LLM_LIBRARY=cuda_v13) Ollama answered in 4.6 s. Which one
      fits depends on the driver, so it is learned from Ollama's own choice on an unpinned
      start (`learn_gpu_library`) and pinned from then on.
    A user's own OLLAMA_VULKAN or OLLAMA_LLM_LIBRARY wins.
    """
    env: dict[str, str] = {}
    if "OLLAMA_VULKAN" not in environ and which("nvidia-smi"):
        env["OLLAMA_VULKAN"] = "0"
    if "OLLAMA_LLM_LIBRARY" not in environ and library_file is not None:
        try:
            library = library_file.read_text(encoding="utf-8").strip()
        except OSError:
            library = ""
        if re.fullmatch(r"[a-z0-9_]+", library) and (libs_dir is None or (libs_dir / library).is_dir()):
            env["OLLAMA_LLM_LIBRARY"] = library
    return env


def gpu_library_from_log(text: str) -> tuple[str, str] | None:
    """(library, folder) from the last 'inference compute' line Ollama wrote, e.g.
    ('CUDA', 'cuda_v13'), or ('cpu', '') when it found no GPU. None if there is no such line."""
    lines = [l for l in text.splitlines() if 'msg="inference compute"' in l]
    if not lines:
        return None
    line = lines[-1]
    library = re.search(r"\blibrary=(\S+)", line)
    dirs = re.search(r"\blibdirs=(\S+)", line)
    folders = [d for d in (dirs.group(1).split(",") if dirs else []) if d and d != "ollama"]
    return (library.group(1) if library else "cpu", folders[0] if folders else "")


def learn_gpu_library(library_file: Path, log_text: str, pinned: bool) -> bool:
    """Remember the GPU library Ollama chose, for the next start. Returns False when a pinned
    library found no GPU (the driver changed): the pin is dropped and Ollama must start again."""
    found = gpu_library_from_log(log_text)
    on_gpu = found is not None and found[0].lower() != "cpu" and found[1]
    if on_gpu:
        try:
            library_file.parent.mkdir(parents=True, exist_ok=True)
            library_file.write_text(found[1], encoding="utf-8")
        except OSError:
            pass
        return True
    if pinned:
        library_file.unlink(missing_ok=True)
        return False
    return True


RUNNER_ENV = {
    # llama-server's RAM prompt cache. It is what makes coming back to the conversation after another
    # prompt (the memory learner, a tool) cost 0.07 s instead of 2.0 s, but at its default of 8 GiB it
    # grew the runner from 6.4 to 8-9 GB committed over a day: about 0.35 GB per prompt kept.
    "LLAMA_ARG_CACHE_RAM": "1024",
    # Context checkpoints per slot (default 32): 4 is enough for the one call's append-only turns
    # and keeps 0.25 GB less in RAM (footprint_probe.py, 2026-11-14).
    "LLAMA_ARG_CTX_CHECKPOINTS": "4",
}


def runner_env(environ: dict | None = None) -> dict[str, str]:
    """llama.cpp settings Ollama's runner reads from its environment; the user's own values win."""
    environ = os.environ if environ is None else environ
    return {k: v for k, v in RUNNER_ENV.items() if k not in environ}
