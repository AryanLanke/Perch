"""Finding the hidden Perch's Ollama and making a client for it. The sim never starts a second Ollama."""

from __future__ import annotations

import json
import re
import subprocess
import urllib.request

from ..llm import OWN_OLLAMA_OPTIONS, TEXT_SUFFIX, OllamaClient

DEFAULT_MODEL = "qwen3.5:4b-q4_K_M"
FALLBACK_CTX = 8192


def red_context() -> int:
    """The context size the voice loop would load the model with (red/understand.py context_size)."""
    try:
        from ..understand import context_size
        return context_size()
    except Exception:  # noqa: BLE001 - a broken plugin shouldn't stop the sim
        return FALLBACK_CTX


def find_port() -> int | None:
    """The port the running Ollama listens on (netstat + tasklist), or None."""
    try:
        tasks = subprocess.run(["tasklist", "/FI", "IMAGENAME eq ollama.exe", "/FO", "CSV", "/NH"],
                               capture_output=True, text=True, timeout=15).stdout
        pids = set(re.findall(r'"ollama\.exe","(\d+)"', tasks))
        net = subprocess.run(["netstat", "-ano", "-p", "tcp"], capture_output=True, text=True, timeout=15).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for line in net.splitlines():
        m = re.search(r"127\.0\.0\.1:(\d+)\s+0\.0\.0\.0:0\s+LISTENING\s+(\d+)\s*$", line.strip())
        if m and m.group(2) in pids:
            return int(m.group(1))
    return None


def loaded_context(port: int, model: str) -> int | None:
    """The context size the model is loaded with now (asking for another one forces a reload)."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ps", timeout=5) as r:
            data = json.load(r)
    except Exception:  # noqa: BLE001
        return None
    for m in data.get("models", []):
        if m.get("name") == model or m.get("model") == model:
            return int(m.get("context_length") or 0) or None
    return None


def listed(port: int) -> set[str]:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/tags", timeout=5) as r:
            return {m.get("name") for m in json.load(r).get("models", [])}
    except Exception:  # noqa: BLE001
        return set()


def client(port: int | None = None, model: str = DEFAULT_MODEL, num_ctx: int | None = None) -> OllamaClient:
    """A client that talks to the hidden Perch's model exactly as Perch does, so nothing reloads.

    Any other context size or batch makes Ollama load the model again (10 to 40 s on this GPU, for the
    user's Perch too), so everyone sends the size the model is loaded with now (else the one the voice
    loop would pick, `red_context`) and Perch's own options. A vision model is used through its
    text-only entry ("-text", red/llm.py text_only_tag) when Ollama lists it, as the hidden Perch does.
    """
    port = port or find_port()
    if port is None:
        raise RuntimeError("Perch's Ollama isn't running (the sim never starts a second one)")
    text = model + TEXT_SUFFIX
    vision = None
    if not model.endswith(TEXT_SUFFIX) and text in listed(port):
        model, vision = text, model
    ctx = num_ctx or loaded_context(port, model) or red_context()
    return OllamaClient(f"http://127.0.0.1:{port}", model, "5m", thinking=True, vision=vision is not None,
                        vision_model=vision, options={"num_ctx": ctx, **OWN_OLLAMA_OPTIONS})
