"""The models and binaries Red knows: pinned downloads, and each model's Ollama tag and options."""

from __future__ import annotations

from dataclasses import dataclass


class LLMError(RuntimeError):
    pass


@dataclass(frozen=True)
class Asset:
    filename: str
    sha256: str


# --- Pinned assets -----------------------------------------------------------

OLLAMA_VERSION = "v0.40.11"


OLLAMA_ZIP = Asset("ollama-windows-amd64.zip",
                   "bda4a493ba8a7c24d57263cd843cd68cee84f44aed4299eeed532acad7eda12a")


LLAMA_CPP_BUILD = "b12040"


_LLAMA_GH = f"https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA_CPP_BUILD}/"


LLAMA_SERVER_ASSETS: dict[str, list[Asset]] = {
    "cuda": [
        Asset(f"llama-{LLAMA_CPP_BUILD}-bin-win-cuda-12.4-x64.zip",
              "71472d2206a8e1618e3902f598dec77fe7aee74c5b75159e3d46cbb749361a62"),
        Asset("cudart-llama-bin-win-cuda-12.4-x64.zip",
              "8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6"),
    ],
    "vulkan": [
        Asset(f"llama-{LLAMA_CPP_BUILD}-bin-win-vulkan-x64.zip",
              "1198da0b60ab53e9a92940e00d12b9d1baebdcf9b42e31ef3298d6dc590b6bc8"),
    ],
    "cpu": [
        Asset(f"llama-{LLAMA_CPP_BUILD}-bin-win-cpu-x64.zip",
              "e21d19fe2a8160a26ca5a6f0c9cf573d0202e233c735fe22439813c2776d0706"),
    ],
}


@dataclass(frozen=True)
class ModelSpec:
    ollama_tag: str
    repo: str                 # Hugging Face GGUF, for llama-server
    revision: str
    files: tuple[Asset, ...]  # split GGUFs: first file is the one to load
    # Qwen3.5 thinks before answering unless told not to. Perch needs speed, so
    # it always turns thinking off (Ollama "think": false; llama-server
    # enable_thinking false).
    thinking: bool = False
    vision: bool = False      # Ollama can send it a screenshot (describe_screen)
    best_for: str = ""        # one line for setup and the settings app

    def url(self, filename: str) -> str:
        return f"https://huggingface.co/{self.repo}/resolve/{self.revision}/{filename}"


# Qwen publishes no GGUF repo of its own for Qwen3.5; Unsloth's is the usual
# one. Ollama's tags are its own builds (with the vision part), pulled by tag.
MODELS: dict[str, ModelSpec] = {
    "qwen3.5-4b": ModelSpec(
        ollama_tag="qwen3.5:4b-q4_K_M",
        repo="unsloth/Qwen3.5-4B-GGUF",
        revision="e87f176479d0855a907a41277aca2f8ee7a09523",
        files=(
            Asset("Qwen3.5-4B-Q4_K_M.gguf",
                  "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4"),
        ),
        thinking=True, vision=True,
        best_for="fast and smart: 4 to 6 GB GPUs, or no GPU with 16 GB of RAM",
    ),
    "qwen3.5-9b": ModelSpec(
        ollama_tag="qwen3.5:9b-q4_K_M",
        repo="unsloth/Qwen3.5-9B-GGUF",
        revision="3885219b6810b007914f3a7950a8d1b469d598a5",
        files=(
            Asset("Qwen3.5-9B-Q4_K_M.gguf",
                  "03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8"),
        ),
        thinking=True, vision=True,
        best_for="smartest: GPUs with 8 GB or more",
    ),
    "qwen3.5-2b": ModelSpec(
        ollama_tag="qwen3.5:2b-q4_K_M",
        repo="unsloth/Qwen3.5-2B-GGUF",
        revision="f6d5376be1edb4d416d56da11e5397a961aca8ae",
        files=(
            Asset("Qwen3.5-2B-Q4_K_M.gguf",
                  "aaf42c8b7c3cab2bf3d69c355048d4a0ee9973d48f16c731c0520ee914699223"),
        ),
        thinking=True, vision=True,
        best_for="lightest Qwen3.5, but slow on a CPU with Ollama 0.40 (3.3 s a command)",
    ),
    "qwen2.5-7b-instruct-q4_k_m": ModelSpec(
        ollama_tag="qwen2.5:7b-instruct-q4_K_M",
        repo="Qwen/Qwen2.5-7B-Instruct-GGUF",
        revision="bb5d59e06d9551d752d08b292a50eb208b07ab1f",
        files=(
            Asset("qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf",
                  "dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db"),
            Asset("qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf",
                  "539cf93f78e887edea1c04e2d7d8cdaca9d01dae9c9025bcb8accbe29df3d72a"),
        ),
        best_for="the previous default (2024), 6 GB GPUs",
    ),
    "qwen2.5-3b-instruct-q4_k_m": ModelSpec(
        ollama_tag="qwen2.5:3b-instruct-q4_K_M",
        repo="Qwen/Qwen2.5-3B-Instruct-GGUF",
        revision="7dabda4d13d513e3e842b20f0d435c732f172cbe",
        files=(
            Asset("qwen2.5-3b-instruct-q4_k_m.gguf",
                  "626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d"),
        ),
        best_for="fastest with no GPU: 1.4 s a command on a laptop CPU (2024)",
    ),
}


def _model_spec(name: str) -> ModelSpec:
    spec = MODELS.get(name)
    if spec is None:
        raise LLMError(f"Unknown model {name!r}. Options: {', '.join(MODELS)}")
    return spec
