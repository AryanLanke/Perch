"""What the model picker shows (W5 step 1): this PC in one line, then one card per model with its size, how
well it fits this PC, how fast it is here, and an explicit choice: Download, Use, Remove.

The data is plain (`catalog()` returns `Card`s from injected facts), so the page that draws it
(`red/app/model_picker.py`) and the tests need no GPU, no Ollama and no disk. Nothing is decided silently:
the card in use says so, a model that isn't here is only downloaded when its button is pressed, and one that
is here is only removed when the user asks (twice).

Sizes are what the download takes, rounded ("about"): the language models are Ollama's q4_K_M builds with
the vision part, the speech models are the pinned CTranslate2 folders. Speeds are measured on this PC by the
tier benchmark (`red/bench.py`) for the model in use; the others are only compared with it in words.
"""

from __future__ import annotations

import json
import shutil
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from red import hardware as _hardware
from red.config import Settings
from red.llm import MODELS
from red.stt import WHISPER_MODELS

BRAIN, EARS = "brain", "ears"
IN_USE, INSTALLED, MISSING = "in_use", "installed", "missing"
BEST, GOOD, SLOW, NO = "best", "good", "slow", "no"      # fit

# Language models offered. need_gpu: room on the graphics card (GB); need_ram: for the processor (GB).
# `vs` says how it compares with the 4B in words, since only the one in use is measured here.
BRAINS = (
    {"id": "qwen3.5-4b", "label": "Standard", "name": "Qwen3.5 4B", "size_gb": 3.4, "need_gpu": 3.2, "need_ram": 8,
     "adds": "Understands what you mean, writes code and picks the right tool. The brain Perch is built and tested for.",
     "vs": "The speed Perch is tuned for."},
    {"id": "qwen3.5-9b", "label": "Large", "name": "Qwen3.5 9B", "size_gb": 6.6, "need_gpu": 6.5, "need_ram": 14,
     "adds": "Thinks harder, keeps long conversations straight and writes better code. Slower, and needs a big graphics card.",
     "vs": "Roughly twice as slow to answer as the 4B."},
    {"id": "qwen2.5-3b-instruct-q4_k_m", "label": "Light", "name": "Qwen2.5 3B", "size_gb": 2.1, "need_gpu": 2.4,
     "need_ram": 6,
     "adds": "For a PC with no graphics card: quick on the processor, with simpler answers.",
     "vs": "Quickest on a processor, a little behind the 4B in answers."},
)
# Speech recognition (how well Perch hears you). device: where it runs.
EARS_MODELS = (
    {"id": "small.en", "label": "Standard", "name": "Whisper small.en", "size_gb": 0.5, "need_gpu": 0.0,
     "need_ram": 4, "device": "cpu",
     "adds": "Hears English well on the processor, in about half a second a sentence, using no graphics memory.",
     "vs": "About half a second a sentence on the processor."},
    {"id": "large-v3-turbo", "label": "Best", "name": "Whisper large-v3-turbo", "size_gb": 1.6, "need_gpu": 5.5,
     "need_ram": 8, "device": "cuda",
     "adds": "Hears you most accurately, including names and short answers. Needs a 6 GB graphics card, and gives its memory back when Perch is idle.",
     "vs": "About a quarter of a second a sentence on a 6 GB card."},
)


@dataclass(frozen=True)
class PcFacts:
    gpu_name: str | None
    gpu_gb: float | None
    ram_gb: float | None

    def line(self) -> str:
        """"This PC: NVIDIA GeForce RTX 4050 Laptop GPU (6 GB), 15 GB of RAM"."""
        gpu = f"{self.gpu_name} ({self.gpu_gb:.0f} GB)" if self.gpu_name and self.gpu_gb else (
            self.gpu_name or "no graphics card Perch can use")
        ram = f"{self.ram_gb:.0f} GB of RAM" if self.ram_gb else "RAM unknown"
        return f"This PC: {gpu}, {ram}"


def read_pc() -> PcFacts:
    """This PC, from the hardware module (nothing is changed)."""
    return PcFacts(_hardware.gpu_name(), _hardware.gpu_gb(), _hardware.ram_gb())


@dataclass(frozen=True)
class Card:
    key: str                  # "brain:qwen3.5-4b"
    kind: str                 # BRAIN or EARS
    value: str                # the setting's value (RED_LLM_MODEL or RED_WHISPER_MODEL)
    label: str                # "Standard"
    name: str                 # "Qwen3.5 4B"
    size_gb: float
    adds: str                 # what it adds, in plain words
    fit: str                  # BEST, GOOD, SLOW or NO
    fit_text: str
    speed_text: str
    state: str                # IN_USE, INSTALLED or MISSING
    device: str | None = None  # EARS: "cpu" or "cuda"
    extra: dict = field(default_factory=dict)

    @property
    def size_text(self) -> str:
        return f"about {self.size_gb:.1f} GB" if self.size_gb >= 1 else f"about {round(self.size_gb * 1000, -1):.0f} MB"


def _fit(spec: dict, pc: PcFacts, best_id: str) -> tuple[str, str]:
    gpu, ram = pc.gpu_gb or 0.0, pc.ram_gb or 0.0
    on_card = spec["need_gpu"] > 0 and gpu >= spec["need_gpu"]
    if spec["id"] == best_id:
        return BEST, "Best for this PC"
    if spec.get("device") == "cuda" and not on_card:
        return NO, "Needs a graphics card with more memory than this PC has"
    if on_card or (spec["need_gpu"] == 0 and ram >= spec["need_ram"]):
        return GOOD, "Fits this PC"
    if ram >= spec["need_ram"]:
        return SLOW, "May run slowly on this PC"
    return NO, "Needs more memory than this PC has"


def catalog(settings: Settings, pc: PcFacts, *, brain_installed: Callable[[str], bool],
            ears_installed: Callable[[str], bool], first_word: float | None = None) -> list[Card]:
    """Every model card: the language models, then the speech models. `first_word` is the tier
    benchmark's measured first word on this PC (seconds), for the model in use."""
    choice = _hardware.recommend(pc.gpu_gb, pc.ram_gb)
    cards: list[Card] = []
    for spec in BRAINS:
        fit, fit_text = _fit(spec, pc, choice.model)
        in_use = settings.llm_model == spec["id"]
        speed = (f"{first_word:.1f} s to the first word on this PC (measured)" if in_use and first_word
                 else spec["vs"] + (" Not measured on this PC yet." if in_use else ""))
        cards.append(Card(f"{BRAIN}:{spec['id']}", BRAIN, spec["id"], spec["label"], spec["name"], spec["size_gb"],
                          spec["adds"], fit, fit_text, speed,
                          IN_USE if in_use else INSTALLED if brain_installed(spec["id"]) else MISSING))
    for spec in EARS_MODELS:
        fit, fit_text = _fit(spec, pc, choice.whisper_model)
        in_use = settings.whisper_model == spec["id"]
        cards.append(Card(f"{EARS}:{spec['id']}", EARS, spec["id"], spec["label"], spec["name"], spec["size_gb"],
                          spec["adds"], fit, fit_text, spec["vs"],
                          IN_USE if in_use else INSTALLED if ears_installed(spec["id"]) else MISSING,
                          device=spec["device"]))
    return cards


# --- what is on this PC (reads only) --------------------------------------------------------

def brain_installed(settings: Settings, tags: Callable[[], list[str]]) -> Callable[[str], bool]:
    """Whether Ollama has a language model; asks it once. No answer: nothing counts as here."""
    try:
        have = set(tags())
    except Exception:  # noqa: BLE001 - Ollama isn't running: the cards say Download
        have = set()
    return lambda model_id: bool(MODELS.get(model_id) and MODELS[model_id].ollama_tag in have)


def ears_installed(settings: Settings) -> Callable[[str], bool]:
    def present(name: str) -> bool:
        pinned = WHISPER_MODELS.get(name)
        folder = settings.models_dir / "whisper" / name
        return bool(pinned.present(folder)) if pinned else any(folder.glob("*.bin"))
    return present


def measured_first_word(home: Path | None) -> float | None:
    try:
        from red import bench
        data = bench.load(home) if home else None
        value = ((data or {}).get("timings") or {}).get("first_word")
        return float(value) if value else None
    except Exception:  # noqa: BLE001 - no benchmark yet
        return None


def default_catalog(settings: Settings, *, pc: Callable[[], PcFacts] = read_pc,
                    tags: Callable[[], list[str]] | None = None) -> tuple[PcFacts, list[Card]]:
    """The real PC and what's installed, for the app. The tests pass fakes to `catalog` instead."""
    from . import status
    facts = pc()
    return facts, catalog(settings, facts, brain_installed=brain_installed(settings, tags or status.ollama_tags),
                          ears_installed=ears_installed(settings),
                          first_word=measured_first_word(settings.home))


# --- the actions ---------------------------------------------------------------------------

def download_env(card: Card) -> dict[str, str]:
    """The settings that make `python -m red setup` fetch exactly this model (for that run only)."""
    if card.kind == BRAIN:
        return {"RED_LLM_MODEL": card.value}
    return {"RED_WHISPER_MODEL": card.value, "RED_WHISPER_DEVICE": card.device or "cpu"}


def setting_values(card: Card) -> dict[str, str]:
    """What choosing this card writes to config\\.env (on Save)."""
    return download_env(card)


def ollama_delete(tag: str, url: str = "http://127.0.0.1:11434", timeout: float = 20.0) -> None:
    """Ask Ollama to delete one model (its blobs go when no other model shares them)."""
    req = urllib.request.Request(f"{url}/api/delete", data=json.dumps({"model": tag}).encode(), method="DELETE",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout):
        pass


def remove_model(settings: Settings, card: Card, *, delete_tag: Callable[[str], None] = ollama_delete,
                 rmtree: Callable[[Path], None] = shutil.rmtree) -> str:
    """Remove a model that is here and not in use. Returns a line for the page. Never the model in use."""
    if card.state == IN_USE:
        raise ValueError("That model is in use; pick another one first.")
    if card.kind == BRAIN:
        spec = MODELS.get(card.value)
        if spec is None:
            raise ValueError(f"I don't know the model {card.value}.")
        delete_tag(spec.ollama_tag)
    else:
        root = (settings.models_dir / "whisper").resolve()
        folder = (root / card.value).resolve()
        if folder.parent != root:                         # only a model's own folder, never anything else
            raise ValueError("That isn't one of Perch's speech models.")
        if folder.is_dir():
            rmtree(folder)
    return f"Removed {card.name}. Download it again whenever you want it back."
