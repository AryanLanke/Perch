"""The tier benchmark: how fast this PC really is, and which tier Perch runs (docs/archive/plan-v1.md 1, Tiers).

    python -m red bench                  # about 20 s once the models are on disk; prints the tier, saves it
    python -m red bench --hide-gpu       # the same as if this PC had no GPU (Lite)
    python -m red bench --apply          # also writes the tier's model and Whisper into config\\.env (first run)
    python -m red bench --lite-run       # the full Lite run: real talk lines, GPU hidden, 4 CPU threads

`red/hardware.py` reads the hardware (GPU memory, RAM) and gives a starting point. This module measures
what that hardware does with Perch's own models, because the label isn't enough: a 6 GB GPU that a game is
using, or a model that didn't fit and fell back to the CPU, is slow whatever the card says.

The quick benchmark (first run, Settings -> Models -> Re-test):
1. Kokoro speaks a user's sentence (a voice that isn't the companion's), timed: Kokoro's real-time factor
   and the time to a reply's first short sentence.
2. Whisper hears that clip, timed, on the device the tier would use.
3. The tier's model answers two fixed lines after Perch's real chat prompt (the second one from Ollama's
   prompt cache, as in use): tokens per second, and the time to a first sentence of about 14 tokens.
4. First word = hearing the clip + the model's first sentence + Kokoro's first sentence. The tier is the
   one the hardware allows, stepped down to Lite when the model isn't on the GPU or the first word is
   slower than Lite's target anyway.

The result goes to RED_HOME\\config\\tier.json (the app shows it; "override" in that file wins) and a copy to
RED_HOME\\cache\\bench\\. The Ollama Perch already runs is used when there is one; otherwise Perch's own starts
for the test and stops after it (never a second one next to it).

| Tier | PC | Model | Voice | First word |
|---|---|---|---|---|
| Lite | no GPU, 8 GB RAM | qwen2.5-3b on the CPU | Kokoro on the CPU + clip banks | <= 2.5 s |
| Standard | 4 GB GPU (RTX 3050) | qwen3.5-4b on the GPU | Kokoro on the CPU + clip banks | <= 1.0 s |
| Plus | 6 GB+ GPU | qwen3.5-4b (9b from 8 GB) | the live expressive engine, if the bake-off passed | <= 1.0 s |
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import time
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import hardware

LITE, STANDARD, PLUS = "lite", "standard", "plus"
TIERS = (LITE, STANDARD, PLUS)
TARGET = {LITE: 2.5, STANDARD: 1.0, PLUS: 1.0}        # first word, median seconds (docs/archive/plan-v1.md 2)
PLUS_MIN_GB = 5.5                                     # "6 GB" laptop cards report about 5.9-6.0
FIRST_SENTENCE_TOKENS = 14                            # "Sure, a black cat? Call her Pepper." is about 12
LITE_THREADS = 4                                      # the Lite run plays a 4-core laptop
LITE_MIN_FREE_RAM_GB = 2.5                            # the 3B model is 1.9 GB, plus its context
# The Day 2 voice bake-off (scripts/voice_bakeoff.py) picks the live expressive engine for Plus.
# None until one passes (<= 1.0 s to first audio next to the 4B model, under Smart App Control).
LIVE_ENGINE: str | None = None

USER_LINE = "Hey Perch, could you think of a good name for a black cat?"
USER_VOICE = "am_adam"                                # a listener's voice, not a companion's
REPLY_FIRST = "Sure, how about Pepper?"
REPLY_LONG = "Sure, how about Pepper? It's short, it's easy to call out, and it suits a black cat."
LLM_LINES = ("What's a good name for a black cat?", "Give me one idea for a quick dinner tonight.")


@dataclass
class Machine:
    gpu_gb: float | None = None
    gpu_free_gb: float | None = None
    gpu_name: str | None = None
    ram_gb: float | None = None
    ram_free_gb: float | None = None
    cores: int = 0
    gpu_hidden: bool = False

    @property
    def usable_gpu_gb(self) -> float:
        return 0.0 if self.gpu_hidden else (self.gpu_gb or 0.0)


@dataclass
class Timings:
    llm_model: str = ""
    llm_on_gpu: bool | None = None
    llm_load_s: float | None = None
    llm_prompt_tps: float | None = None
    llm_tps: float | None = None
    llm_first_sentence_s: float | None = None
    whisper_model: str = ""
    whisper_device: str = ""
    whisper_s: float | None = None
    whisper_rtf: float | None = None
    heard: str = ""
    kokoro_first_s: float | None = None
    kokoro_rtf: float | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def first_word(self) -> float | None:
        parts = (self.whisper_s, self.llm_first_sentence_s, self.kokoro_first_s)
        return None if any(p is None for p in parts) else round(sum(parts), 3)


@dataclass
class Tier:
    name: str
    model: str
    whisper_model: str
    whisper_device: str
    live_voice: bool
    why: str
    target: float = 0.0
    first_word: float | None = None

    @property
    def label(self) -> str:
        return self.name.capitalize()

    @property
    def meets_target(self) -> bool | None:
        return None if self.first_word is None else self.first_word <= self.target


# --- the hardware ---------------------------------------------------------------------------------

def machine(*, hide_gpu: bool = False, gpu: Callable = hardware.gpu_gb, gpu_free: Callable = hardware.gpu_free_gb,
            gpu_name: Callable = hardware.gpu_name, ram: Callable = hardware.ram_gb,
            ram_free: Callable = hardware.ram_free_gb) -> Machine:
    def safe(fn):
        try:
            return fn()
        except Exception:  # noqa: BLE001 - an unreadable value is "unknown", never a crash
            return None
    return Machine(gpu_gb=None if hide_gpu else safe(gpu), gpu_free_gb=None if hide_gpu else safe(gpu_free),
                   gpu_name=None if hide_gpu else safe(gpu_name), ram_gb=safe(ram), ram_free_gb=safe(ram_free),
                   cores=os.cpu_count() or 0, gpu_hidden=hide_gpu)


def hardware_tier(m: Machine) -> Tier:
    """The tier the hardware allows, before anything is measured."""
    choice = hardware.recommend(m.usable_gpu_gb or None, m.ram_gb)
    gpu = m.usable_gpu_gb
    if gpu < hardware.MIN_GPU_GB:
        why = "the GPU is hidden" if m.gpu_hidden else choice.why
        return Tier(LITE, hardware.CPU_MODEL, "base.en", "cpu", False, why, TARGET[LITE])
    name = PLUS if gpu >= PLUS_MIN_GB else STANDARD
    return Tier(name, choice.model, choice.whisper_model, choice.whisper_device,
                name == PLUS and LIVE_ENGINE is not None, choice.why, TARGET[name])


def pick(m: Machine, t: Timings | None) -> Tier:
    """The tier for this PC: what the hardware allows, stepped down to Lite when the measurements say so."""
    tier = hardware_tier(m)
    first = t.first_word if t else None
    tier.first_word = first
    if tier.name == LITE or t is None:
        return tier
    down = None
    if t.llm_on_gpu is False:
        down = f"{t.llm_model} didn't fit on the GPU (it ran on the CPU)"
    elif first is not None and first > TARGET[LITE]:
        down = f"the first word took {first:.1f} s on the GPU"
    if down:
        lite = Tier(LITE, hardware.CPU_MODEL, "base.en", "cpu", False, down, TARGET[LITE])
        lite.first_word = None              # measured with the other model: Re-test measures Lite's own
        return lite
    return tier


# --- measuring ------------------------------------------------------------------------------------

def _post(url: str, body: dict, timeout: float = 300.0) -> dict:
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def _get(url: str, timeout: float = 5.0) -> dict:
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.load(r)


def loaded(base_url: str, tag: str, get: Callable = _get) -> dict | None:
    """Ollama's /api/ps entry for a model, or None when it isn't loaded."""
    try:
        for m in get(f"{base_url}/api/ps").get("models", []):
            if tag in (m.get("name"), m.get("model")):
                return m
    except Exception:  # noqa: BLE001
        return None
    return None


def has_model(base_url: str, tag: str, get: Callable = _get) -> bool:
    try:
        return any(tag in (m.get("name"), m.get("model")) for m in get(f"{base_url}/api/tags").get("models", []))
    except Exception:  # noqa: BLE001
        return False


def chat_prompt() -> str:
    """Perch's real chat system prompt (its fixed part), so the prompt is as long as in use."""
    try:
        from .chat import CHAT_SYSTEM
        return CHAT_SYSTEM
    except Exception:  # noqa: BLE001
        return "You are Perch, a friendly companion who lives on this PC. Reply in one or two short sentences."


def measure_llm(base_url: str, tag: str, t: Timings, *, options: dict | None = None,
                post: Callable = _post, get: Callable = _get, unload: bool = False) -> None:
    """Two fixed lines after the chat prompt; the second one (prompt cache warm) is the one that counts."""
    t.llm_model = tag
    if not has_model(base_url, tag, get):
        t.notes.append(f"{tag} isn't downloaded yet, so the model wasn't measured")
        return
    opts = {"temperature": 0.0, **(options or {})}
    if "num_ctx" not in opts:
        now = loaded(base_url, tag, get)
        opts["num_ctx"] = int((now or {}).get("context_length") or 4096)   # never reload the user's model
    system = chat_prompt()
    began = time.perf_counter()
    first = post(f"{base_url}/api/generate", {"model": tag, "system": system, "prompt": LLM_LINES[0],
                                               "stream": False, "options": {**opts, "num_predict": 4}})
    t.llm_load_s = round((first.get("load_duration") or 0) / 1e9 or time.perf_counter() - began, 2)
    body = {"model": tag, "system": system, "prompt": LLM_LINES[1], "stream": False,
            "options": {**opts, "num_predict": 48}}
    if unload:
        body["keep_alive"] = 0              # a probe of another model: give the memory back after it
    ps = loaded(base_url, tag, get)
    if ps is not None:
        t.llm_on_gpu = bool(ps.get("size_vram"))
    wall = time.perf_counter()
    r = post(f"{base_url}/api/generate", body)
    wall = time.perf_counter() - wall
    n, gen = r.get("eval_count") or 0, (r.get("eval_duration") or 0) / 1e9
    pn, pe = r.get("prompt_eval_count") or 0, (r.get("prompt_eval_duration") or 0) / 1e9
    t.llm_tps = round(n / gen, 1) if n and gen else None
    t.llm_prompt_tps = round(pn / pe, 1) if pn and pe else None
    overhead = max(0.0, wall - (r.get("total_duration") or 0) / 1e9)
    if t.llm_tps:
        t.llm_first_sentence_s = round(pe + overhead + FIRST_SENTENCE_TOKENS / t.llm_tps, 3)


def kokoro_engine(settings, threads: int = 0):
    from .tts_kokoro import MODEL_FILE, VOICES_FILE, KokoroEngine
    import onnxruntime as rt

    def session(path):
        opts = rt.SessionOptions()
        if threads:
            opts.intra_op_num_threads, opts.inter_op_num_threads = threads, 1
        return rt.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
    folder = settings.models_dir / "kokoro"
    return KokoroEngine(folder / MODEL_FILE, folder / VOICES_FILE, session_factory=session)


def to_16k(audio, rate: int = 24000):
    import numpy as np
    audio = np.asarray(audio, dtype=np.float32)
    if rate == 16000 or audio.size == 0:
        return audio
    n = int(round(audio.size * 16000 / rate))
    return np.interp(np.linspace(0, audio.size - 1, n), np.arange(audio.size), audio).astype(np.float32)


def timed(fn, *args):
    began = time.perf_counter()
    out = fn(*args)
    return out, time.perf_counter() - began


def measure_voice(settings, t: Timings, *, whisper_model: str, whisper_device: str, threads: int = 0,
                  engine=None, transcriber=None) -> None:
    """Kokoro's first sentence and real-time factor; Whisper on the user's line."""
    try:
        engine = engine or kokoro_engine(settings, threads)
        engine.create(REPLY_FIRST, USER_VOICE)                                    # warm
        _, t_first = timed(engine.create, REPLY_FIRST, USER_VOICE)
        long_audio, t_long = timed(engine.create, REPLY_LONG, USER_VOICE)
        t.kokoro_first_s = round(t_first, 3)
        t.kokoro_rtf = round(t_long / max(long_audio.size / 24000, 1e-6), 3)
        clip = to_16k(engine.create(USER_LINE, USER_VOICE))
    except Exception as e:  # noqa: BLE001
        t.notes.append(f"Kokoro couldn't be measured: {type(e).__name__}: {e}")
        return
    try:
        if transcriber is None:
            from .stt import Transcriber
            transcriber = Transcriber(settings.models_dir / "whisper", whisper_model, whisper_device,
                                      beam_size=1, cpu_threads=threads)
        transcriber.load()
        transcriber.transcribe(clip)                                              # warm
        heard, took = timed(transcriber.transcribe, clip)
        t.whisper_model, t.whisper_device = whisper_model, getattr(transcriber, "device", None) or whisper_device
        t.whisper_s = round(took, 3)
        t.whisper_rtf = round(took / (clip.size / 16000), 3)
        t.heard = heard
    except Exception as e:  # noqa: BLE001
        t.notes.append(f"Whisper couldn't be measured: {type(e).__name__}: {e}")


def hide_gpu() -> None:
    """For this process: no CUDA for Whisper (ctranslate2) or anything else that asks."""
    os.environ["CUDA_VISIBLE_DEVICES"] = "-1"


class OllamaUse:
    """The Ollama Perch already runs, or Perch's own for the length of the test (never a second one)."""

    def __init__(self, settings, port: int | None = None):
        self.settings, self.port, self.server = settings, port, None

    def __enter__(self) -> str:
        port = self.port
        if port is None:
            from .sim.ollama import find_port
            port = find_port()
        if port is not None:
            return f"http://127.0.0.1:{port}"
        from .llm import start_ollama
        url, self.server = start_ollama(self.settings)
        return url

    def __exit__(self, *exc):
        if self.server is not None:
            self.server.stop()


def lite_options(threads: int = LITE_THREADS) -> dict:
    return {"num_gpu": 0, "num_thread": threads}


def run(settings, *, hide: bool = False, port: int | None = None, say=print, m: Machine | None = None) -> dict:
    """The quick benchmark. Returns the saved result (machine, timings, tier)."""
    from .llm import MODELS
    if hide:
        hide_gpu()
    began = time.perf_counter()
    m = m or machine(hide_gpu=hide)
    start = hardware_tier(m)
    say(f"This PC: {m.gpu_name or 'no GPU'}{' (hidden)' if hide else ''}, "
        f"{(m.gpu_gb or 0):.1f} GB GPU, {(m.ram_gb or 0):.0f} GB RAM; the hardware allows {start.label}.")
    t = Timings()
    threads = LITE_THREADS if start.name == LITE else 0
    say("Voice: Kokoro and Whisper...")
    measure_voice(settings, t, whisper_model=start.whisper_model, whisper_device=start.whisper_device,
                  threads=threads)
    tag = MODELS[start.model].ollama_tag if start.model in MODELS else start.model
    say(f"Model: {tag}...")
    try:
        with OllamaUse(settings, port) as url:
            # A model Perch doesn't use now (the Lite one on a PC with a GPU) gives its memory back after.
            probe = start.model != getattr(settings, "llm_model", start.model)
            if probe and m.ram_free_gb is not None and m.ram_free_gb < LITE_MIN_FREE_RAM_GB:
                raise RuntimeError(f"only {m.ram_free_gb:.1f} GB of RAM is free, so {tag} wasn't loaded "
                                   "next to Perch's own model")
            # Perch's own entry and options, as the hidden Perch sends them: anything else reloads its model.
            from .llm import OWN_OLLAMA_OPTIONS, TEXT_SUFFIX
            if has_model(url, tag + TEXT_SUFFIX):
                tag = tag + TEXT_SUFFIX
            measure_llm(url, tag, t, options=lite_options() if start.name == LITE else dict(OWN_OLLAMA_OPTIONS),
                        unload=probe)
    except Exception as e:  # noqa: BLE001
        t.notes.append(f"The model couldn't be measured: {type(e).__name__}: {e}")
    tier = pick(m, t)
    result = {"when": datetime.now().isoformat(timespec="seconds"), "seconds": round(time.perf_counter() - began, 1),
              "machine": asdict(m), "timings": asdict(t) | {"first_word": t.first_word}, "tier": asdict(tier)}
    say(describe(result))
    return result


# --- the result ------------------------------------------------------------------------------------

def describe(result: dict) -> str:
    tier, t = result["tier"], result["timings"]
    fw = t.get("first_word")
    lines = [f"Tier: {tier['name'].capitalize()} ({tier['why']}). Model {tier['model']}, Whisper "
             f"{tier['whisper_model']} on the {tier['whisper_device'].upper()}, "
             f"{'the live expressive voice' if tier['live_voice'] else 'Kokoro and clip banks'}."]
    if fw is not None:
        lines.append(f"First word about {fw:.2f} s (target {tier['target']:.1f} s): hearing {t['whisper_s']:.2f} s, "
                     f"model {t['llm_first_sentence_s']:.2f} s ({t['llm_tps']} tokens/s), voice {t['kokoro_first_s']:.2f} s.")
    lines += [f"Note: {n}" for n in t.get("notes", [])]
    return "\n".join(lines)


def tier_path(home: Path) -> Path:
    return Path(home) / "config" / "tier.json"


def save(result: dict, home: Path) -> Path:
    """config\\tier.json (keeping the user's "override") and a copy in cache\\bench."""
    path = tier_path(home)
    old = load(home) or {}
    if old.get("override") in TIERS:
        result = {**result, "override": old["override"]}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=1), encoding="utf-8")
    save_copy(result, home)
    return path


def save_copy(result: dict, home: Path, prefix: str = "") -> Path:
    folder = Path(home) / "cache" / "bench"
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"{prefix}{datetime.now():%Y-%m-%d-%H%M%S}"
    copy, n = folder / f"{stem}.json", 1
    while copy.exists():
        n += 1
        copy = folder / f"{stem}-{n}.json"
    copy.write_text(json.dumps(result, indent=1), encoding="utf-8")
    return copy


def load(home: Path) -> dict | None:
    try:
        return json.loads(tier_path(home).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def current_tier(home: Path) -> str | None:
    """The tier in use: the user's override, else the measured one, else None (not tested yet)."""
    data = load(home) or {}
    if data.get("override") in TIERS:
        return data["override"]
    name = (data.get("tier") or {}).get("name")
    return name if name in TIERS else None


def env_values(tier: dict) -> dict[str, str]:
    return {"RED_LLM_MODEL": tier["model"], "RED_WHISPER_MODEL": tier["whisper_model"],
            "RED_WHISPER_DEVICE": tier["whisper_device"]}


# --- the full Lite run -----------------------------------------------------------------------------

def lite_run(settings, *, limit: int | None = 10, port: int | None = None, threads: int = LITE_THREADS,
             say=print, out_root: Path | None = None) -> dict:
    """Real talk lines on the Lite tier with the GPU hidden: a Kokoro voice says the user's line, Whisper
    (base.en, CPU) hears it, the 3B model on the CPU answers through Perch's real turn loop, and Kokoro makes
    the first sentence. First word = hearing + the turn loop's first sentence + Kokoro's first sentence."""
    from . import replay
    from .llm import MODELS, OllamaClient
    from .speech import sentences
    from .stt import Transcriber
    hide_gpu()
    m = machine(hide_gpu=True)
    if m.ram_free_gb is not None and m.ram_free_gb < LITE_MIN_FREE_RAM_GB:
        raise RuntimeError(f"only {m.ram_free_gb:.1f} GB of RAM is free; the Lite model needs "
                           f"{LITE_MIN_FREE_RAM_GB} GB (close something and try again)")
    tag = MODELS[hardware.CPU_MODEL].ollama_tag
    talk = [ln for ln in replay.load() if ln.kind == "talk" and not ln.after]
    import random
    rng = random.Random(0)                       # the same lines every run
    warm_line, rest = talk[0], talk[1:]
    picked = rest if limit is None or limit >= len(rest) else rng.sample(rest, limit)
    say(f"Lite run: {len(picked)} talk lines, {tag} on the CPU ({threads} threads), Whisper base.en on the CPU, "
        "GPU hidden.")
    engine = kokoro_engine(settings, threads)
    ear = Transcriber(settings.models_dir / "whisper", "base.en", "cpu", beam_size=1, cpu_threads=threads)
    ear.load()
    engine.create(REPLY_FIRST, USER_VOICE)
    ear.transcribe(to_16k(engine.create(USER_LINE, USER_VOICE)))
    from .tts_kokoro import companion_voice
    voice, speed = companion_voice(settings)
    rows = []
    with OllamaUse(settings, port) as url:
        if not has_model(url, tag):
            raise RuntimeError(f"{tag} isn't in Perch's Ollama (python -m red setup with the Lite model)")
        llm = OllamaClient(url, tag, "2m", thinking=False, options=lite_options(threads))
        llm.warm()
        # One line first, not counted: Perch keeps its chat prompt warm, so a cold prompt isn't a first word.
        replay.run_model([warm_line], llm, real_home=settings.home)
        try:
            for line in picked:
                clip = to_16k(engine.create(line.said, USER_VOICE))
                heard, hear_s = timed(ear.transcribe, clip)
                res = replay.run_model([line], llm, real_home=settings.home)[0]
                # The voice starts on what the turn handed it first: a clause ("Hm, maybe,") or a sentence.
                first = res.first_piece or (next(iter(sentences([res.reply])), res.reply) if res.reply else "")
                _, voice_s = timed(engine.create, first, voice, speed) if first else (None, 0.0)
                total = hear_s + res.first_word + voice_s
                rows.append({"said": line.said, "heard": heard, "via": res.via, "tool": res.tool,
                             "hear_s": round(hear_s, 3),
                             "model_s": round(res.first_word, 3), "voice_s": round(voice_s, 3),
                             "first_word": round(total, 3), "reply": res.reply, "problems": res.problems})
                say(f"  {total:5.2f} s  (hear {hear_s:.2f} + model {res.first_word:.2f} + voice {voice_s:.2f}, "
                    f"{res.via}/{res.tool})  {line.said[:50]!r}")
        finally:
            try:
                _post(f"{url}/api/generate", {"model": tag, "keep_alive": 0}, timeout=30)   # free the RAM
            except Exception:  # noqa: BLE001
                pass
    result = summarize_lite(rows, m, threads, tag)
    out = Path(out_root or settings.home / "cache" / "bench") / f"lite-{datetime.now():%Y-%m-%d-%H%M}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "lite.json").write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    (out / "lite.md").write_text(render_lite(result), encoding="utf-8")
    result["out_dir"] = str(out)
    say(render_lite(result))
    return result


def summarize_lite(rows: list[dict], m: Machine, threads: int, tag: str) -> dict:
    med = (lambda k: round(statistics.median(r[k] for r in rows), 3)) if rows else (lambda k: None)
    return {"when": datetime.now().isoformat(timespec="seconds"), "model": tag, "threads": threads,
            "machine": asdict(m), "lines": len(rows), "first_word_median": med("first_word"),
            "hear_median": med("hear_s"), "model_median": med("model_s"), "voice_median": med("voice_s"),
            "target": TARGET[LITE], "met": bool(rows) and med("first_word") <= TARGET[LITE],
            "problems": sum(1 for r in rows if r["problems"]), "rows": rows}


def render_lite(r: dict) -> str:
    fw = r["first_word_median"]
    lines = [f"# Lite run {r['when']}", "",
             f"**First word {fw if fw is not None else '-'} s median** over {r['lines']} talk lines "
             f"(target {r['target']} s: {'met' if r['met'] else 'not met'}). {r['model']} on the CPU with "
             f"{r['threads']} threads, Whisper base.en on the CPU, Kokoro on the CPU, GPU hidden.",
             f"Medians: hearing {r['hear_median']} s, model to first sentence {r['model_median']} s, "
             f"voice {r['voice_median']} s. Lines with problems: {r['problems']}.", "",
             "| First word | Hear | Model | Voice | Path | Said | Heard | Reply |", "|---|---|---|---|---|---|---|---|"]
    for x in r["rows"]:
        cell = lambda s: str(s).replace("|", "/").replace("\n", " ")[:90]
        path = f"{x.get('via', '')}/{x.get('tool', '')}"
        lines.append(f"| {x['first_word']:.2f} | {x['hear_s']:.2f} | {x['model_s']:.2f} | {x['voice_s']:.2f} | "
                     f"{cell(path)} | {cell(x['said'])} | {cell(x['heard'])} | {cell(x['reply'])} |")
    return "\n".join(lines) + "\n"


def latest_lite(home: Path) -> dict | None:
    """The newest Lite run's summary (for the Perch Score's "First word, Lite tier")."""
    runs = sorted((Path(home) / "cache" / "bench").glob("lite-*/lite.json"))
    for path in reversed(runs):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return None


# --- the command -----------------------------------------------------------------------------------

def main(argv: list[str] | None = None, settings=None) -> int:
    import argparse
    p = argparse.ArgumentParser(prog="python -m red bench", description="How fast this PC is, and Perch's tier.")
    p.add_argument("--hide-gpu", action="store_true", help="measure as if there were no GPU (Lite)")
    p.add_argument("--apply", action="store_true", help="write the tier's model and Whisper into config\\.env")
    p.add_argument("--lite-run", action="store_true", help="the full Lite run on real talk lines")
    p.add_argument("--limit", type=int, default=10, help="Lite run: at most this many lines (0: all)")
    p.add_argument("--threads", type=int, default=LITE_THREADS, help="Lite run: CPU threads")
    p.add_argument("--port", type=int, default=None, help="Perch's Ollama port (found automatically)")
    args = p.parse_args(argv)
    if settings is None:
        from .config import load_settings
        settings = load_settings()
    if args.lite_run:
        try:
            lite_run(settings, limit=args.limit or None, port=args.port, threads=args.threads)
        except RuntimeError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        return 0
    result = run(settings, hide=args.hide_gpu, port=args.port)
    if args.hide_gpu:                      # a what-if: it never becomes this PC's tier
        print(f"Saved in {save_copy(result, settings.home, 'hidden-gpu-')} (config\\tier.json is unchanged)")
        return 0
    path = save(result, settings.home)
    print(f"Saved in {path}")
    if args.apply:
        from .app.env_file import save_values
        save_values(settings, env_values(result["tier"]))
        print("The tier's model and Whisper are in config\\.env now.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
