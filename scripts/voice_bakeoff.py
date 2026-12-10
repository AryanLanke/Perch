"""The Day 2 voice bake-off (docs/archive/plan-v1.md 1e): Kokoro against the expressive open voice models.

    python scripts/voice_bakeoff.py check                 licence, size and "runs under Smart App Control" for each
    python scripts/voice_bakeoff.py fetch chatterbox-turbo  download a runnable candidate (pinned, SHA-256 checked)
    python scripts/voice_bakeoff.py run [--threads N]     measure every runnable engine; write the listening sheet

Everything goes in RED_HOME\\cache\\voice-bakeoff\\ (models\\ and <date>-<time>\\ with clips\\, results.json,
report.md and sheet.html). Nothing is played: the numbers are measured, and the user listens to the sheet.

What is measured, per engine and companion (Red, Remy, Asha, each in its own Kokoro voice; an expressive engine
clones that voice from a Kokoro recording, so a clip bank would sound like the companion):
- time to first audio: a reply's short first sentence, from text to finished audio, on this PC;
- the real-time factor on a longer line;
- intelligibility: Whisper (base.en, what Red hears with) on the clip against the text, word error rate;
- tags: "[laugh] ..." must never be read aloud (Whisper must not hear the word), and should add a real sound
  (the clip with the tag is longer than without it);
- pitch: the median voice pitch, to check the companions are 15+ Hz apart and the clone keeps the voice;
- memory: the engine's files (all of these run on onnxruntime's CPU provider, so no VRAM next to the 4B model).

The decision (also in results.json):
- live engine for the Plus tier: licence Apache/MIT, runs under Smart App Control, first audio <= 1.0 s median,
  word errors <= 10%, no tag read aloud. Otherwise Plus speaks with Kokoro and clips like the other tiers.
- clip-bank engine (build time, every tier): licence Apache/MIT, word errors <= 15%, tags make sounds; speed
  doesn't matter at build time.

The torch models (Dia, Orpheus, CSM, Maya1, NeuTTS) are checked but not measured: their weights don't fit next
to the 4B model on a 4 or 6 GB GPU (or they have no laugh tags), and shipping torch means 2+ GB more and Smart
App Control's approval, which is reputation-based: it blocked torch's unsigned DLLs on 2026-11-13
(D:\\RED\\cache\\laugh-spike\\FINDINGS.md) and let them through on 2026-11-14, on the same PC. `check` probes it
when the spike's venv is there. Chatterbox-Turbo has an official ONNX export, which runs on the onnxruntime Red
already ships.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import statistics
import subprocess
import sys
import time
import urllib.request
import wave
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SR = 24000
OK_LICENCES = {"apache-2.0", "mit"}
STANDARD_HEADROOM_GB = 4.0 - 3.3 - 0.2      # a 4 GB card with qwen3.5-4b (3.3 GB) and its context
PLUS_HEADROOM_GB = 6.0 - 3.3 - 0.4

CANDIDATES = [
    # id, Hugging Face repo, runtime, tags it renders, note
    {"id": "kokoro", "repo": "onnx-community/Kokoro-82M-v1.0-ONNX", "runtime": "onnx", "tags": [],
     "note": "Red's voice today: 82M, onnxruntime on the CPU"},
    {"id": "chatterbox-turbo", "repo": "ResembleAI/chatterbox-turbo-ONNX", "runtime": "onnx",
     "tags": ["laugh", "chuckle", "sigh", "gasp", "cough"],
     "note": "350M, native paralinguistic tags, zero-shot voice cloning; official ONNX export"},
    {"id": "dia", "repo": "nari-labs/Dia-1.6B-0626", "runtime": "torch", "tags": ["laughs", "sighs", "coughs"],
     "note": "1.6B dialogue model with (laughs)"},
    {"id": "orpheus", "repo": "canopylabs/orpheus-3b-0.1-ft", "runtime": "torch", "tags": ["laugh", "sigh", "chuckle"],
     "note": "3B Llama-based, <laugh> tags"},
    {"id": "csm", "repo": "sesame/csm-1b", "runtime": "torch", "tags": [], "note": "1B conversational speech"},
    {"id": "maya1", "repo": "maya-research/maya1", "runtime": "torch", "tags": ["laugh", "sigh", "giggle"],
     "note": "3B, 20+ emotion tags"},
    {"id": "neutts-air", "repo": "neuphonic/neutts-air", "runtime": "torch", "tags": [],
     "note": "0.7B, GGUF backbone but a torch codec"},
]

# Chatterbox-Turbo ONNX, pinned to one commit of the repo. The SHA-256 of each file comes from the repo's
# LFS pointers at that commit and is checked after the download.
CBT_REPO, CBT_REV = "ResembleAI/chatterbox-turbo-ONNX", "d21799bd0354adb85e348b8a0442a8405110a2cf"
CBT_PARTS = {"language_model": "q4", "embed_tokens": "q4", "speech_encoder": "fp32", "conditional_decoder": "fp32"}
CBT_START, CBT_STOP, CBT_SILENCE = 6561, 6562, 4299
CBT_KV_HEADS, CBT_HEAD_DIM = 16, 64

FIRST = "Sure, give me a second."
LONG = "I checked the folder, and the report is the newest file in there, saved this morning at nine."
PLAIN = [
    "Okay, the timer is set for ten minutes.",
    "Your code is saved in Documents, in the Red Code folder.",
    "That's a fair question, and honestly I'm not sure yet.",
    "Twenty-four times seven is one hundred and sixty-eight.",
]
TAGGED = [
    ("laugh", "[laugh] Okay, okay, you got me there."),
    ("chuckle", "[chuckle] Fair enough, I'll give you that one."),
    ("sigh", "[sigh] Alright, let's try it one more time."),
]
REF_TEXT = ("Hey, it's me. I live on your screen and I help with whatever you're working on. "
            "Tell me what you need, and I'll get it done and tell you where it is.")
COMPANIONS = ("red", "remy", "asha")


def home() -> Path:
    return Path(os.environ.get("RED_HOME", r"D:\Perch"))


def work() -> Path:
    return home() / "cache" / "voice-bakeoff"


def _json(url: str, timeout: float = 30.0) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "red-voice-bakeoff"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


# --- check -------------------------------------------------------------------------------------------

def torch_blocked() -> str:
    """Does Smart App Control block torch on this PC? Uses the laugh spike's venv, never Red's."""
    py = home() / "cache" / "laugh-spike" / "venv" / "Scripts" / "python.exe"
    if not py.exists():
        return "not probed (no torch venv on this PC); blocked on 2026-11-13 (laugh-spike FINDINGS.md)"
    out = subprocess.run([str(py), "-I", "-c", "import torch; print(torch.__version__)"], capture_output=True,
                         text=True, timeout=120)
    if out.returncode == 0:
        return f"runs (torch {out.stdout.strip()})"
    err = (out.stderr or "").strip().splitlines()[-1:] or ["?"]
    return "blocked: " + err[0][:160]


def check(out=print) -> list[dict]:
    torch_state = torch_blocked()
    rows = []
    for c in CANDIDATES:
        row = dict(c)
        try:
            info = _json(f"https://huggingface.co/api/models/{c['repo']}?blobs=true")
            card = info.get("cardData") or {}
            lic = card.get("license") or next((t.split(":", 1)[1] for t in info.get("tags", [])
                                               if t.startswith("license:")), "?")
            files = info.get("siblings") or []
            weights = [f for f in files if re.search(r"\.(safetensors|onnx_data|onnx|bin|pt|pth|gguf)$", f["rfilename"])]
            row["licence"] = lic if isinstance(lic, str) else ",".join(lic)
            row["repo_gb"] = round(sum(f.get("size") or 0 for f in files) / 1e9, 2)
            if c["id"] == "chatterbox-turbo":
                want = {f"onnx/{n}{'' if d == 'fp32' else '_' + d}.onnx{x}" for n, d in CBT_PARTS.items() for x in ("", "_data")}
                row["run_gb"] = round(sum(f.get("size") or 0 for f in files if f["rfilename"] in want) / 1e9, 2)
            elif c["id"] == "kokoro":
                row["run_gb"] = 0.33
            else:
                st = [f for f in weights if f["rfilename"].endswith(".safetensors")] or weights
                row["run_gb"] = round(sum(f.get("size") or 0 for f in st) / 1e9, 2)
        except Exception as e:  # noqa: BLE001
            row.update(licence="?", repo_gb=None, run_gb=None, error=str(e))
        row["licence_ok"] = row["licence"].lower() in OK_LICENCES
        if c["runtime"] == "onnx":
            row["sac"] = "runs (onnxruntime, Microsoft-signed, already in Red)"
        elif torch_state.startswith("runs"):
            # Smart App Control judges unsigned DLLs by cloud reputation: torch passed here today, which
            # it didn't on 2026-11-13, and another PC may still block it. Fine at build time, not to ship.
            row["sac"] = f"{torch_state} here today; reputation-based, may be blocked on other PCs"
        else:
            row["sac"] = torch_state
        size = row.get("run_gb") or 99
        # onnx engines run on the CPU here: no VRAM. A torch engine would sit on the GPU next to the model.
        row["fits_standard"] = c["runtime"] == "onnx" or size / 2 <= STANDARD_HEADROOM_GB     # fp16 on the GPU
        row["fits_plus"] = c["runtime"] == "onnx" or size / 2 <= PLUS_HEADROOM_GB
        row["skip"] = skip_reason(row)
        row["runnable"] = row["licence_ok"] and not row["skip"]
        rows.append(row)
        out(f"{c['id']:17s} {row['licence']:11s} {str(row.get('run_gb')):>6} GB  "
            f"{'RUN' if row['runnable'] else 'skip: ' + (row['skip'] or 'licence')}")
    path = work() / "candidates.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"when": datetime.now().isoformat(timespec="seconds"), "rows": rows}, indent=1),
                    encoding="utf-8")
    return rows


MEASURED = ("kokoro", "chatterbox-turbo")      # the engines this script can run (onnxruntime, no torch)


def skip_reason(row: dict) -> str:
    """Why a candidate isn't measured, from the checks alone ("" when it is)."""
    if row["id"] in MEASURED:
        return ""
    if not row["tags"]:
        return "no laugh or sigh tags, so nothing to gain over Kokoro"
    if not row["fits_plus"]:
        return (f"{row.get('run_gb')} GB of weights: about {row.get('run_gb', 0) / 2:.1f} GB in fp16, which doesn't fit "
                "next to the 4B model on a 4 GB or 6 GB GPU, and a model this size is many seconds per line on a CPU")
    return "torch: needs torch shipped with Red (2+ GB) and Smart App Control's approval on every PC"


# --- fetch -------------------------------------------------------------------------------------------

def cbt_files() -> list[str]:
    names = ["tokenizer.json"]
    for n, d in CBT_PARTS.items():
        base = f"onnx/{n}{'' if d == 'fp32' else '_' + d}.onnx"
        names += [base, base + "_data"]
    return names


def cbt_dir() -> Path:
    return work() / "models" / f"chatterbox-turbo-{CBT_REV[:8]}"


def fetch(out=print) -> Path:
    info = _json(f"https://huggingface.co/api/models/{CBT_REPO}/revision/{CBT_REV}?blobs=true")
    meta = {f["rfilename"]: f for f in info.get("siblings") or []}
    folder = cbt_dir()
    for name in cbt_files():
        target = folder / name
        want = (meta.get(name, {}).get("lfs") or {}).get("sha256")
        if target.exists() and (want is None or _sha256(target) == want):
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_suffix(target.suffix + ".part")
        url = f"https://huggingface.co/{CBT_REPO}/resolve/{CBT_REV}/{name}"
        out(f"  {name} ({(meta.get(name, {}).get('size') or 0) / 1e6:.0f} MB)")
        req = urllib.request.Request(url, headers={"User-Agent": "red-voice-bakeoff"})
        with urllib.request.urlopen(req, timeout=60) as r, part.open("wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        if want is not None and _sha256(part) != want:
            part.unlink()
            raise RuntimeError(f"{name}: the SHA-256 doesn't match the repo's")
        part.replace(target)
    (folder / "PINNED.txt").write_text(f"{CBT_REPO}@{CBT_REV}\nMIT licence\n", encoding="utf-8")
    return folder


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


# --- engines -----------------------------------------------------------------------------------------

def _session(path: Path, threads: int):
    import onnxruntime as rt
    opts = rt.SessionOptions()
    if threads:
        opts.intra_op_num_threads, opts.inter_op_num_threads = threads, 1
    return rt.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])


class KokoroBake:
    name = "kokoro"
    tags: tuple[str, ...] = ()

    def __init__(self, threads: int = 0):
        from red.bench import kokoro_engine
        from red.config import load_settings
        self.engine = kokoro_engine(load_settings(), threads)

    def voice_for(self, voice: str, speed: float):
        return (voice, speed)

    def say(self, text: str, voice) -> np.ndarray:
        from red.tts_kokoro import speakable
        return self.engine.create(speakable(strip_tags(text)), voice[0], voice[1])


class ChatterboxTurbo:
    """Chatterbox-Turbo through its ONNX export: numpy + onnxruntime + tokenizers, no torch."""
    name = "chatterbox-turbo"
    tags = ("laugh", "chuckle", "sigh", "gasp", "cough")

    def __init__(self, folder: Path, threads: int = 0, kokoro: KokoroBake | None = None):
        from tokenizers import Tokenizer
        def part(n):
            d = CBT_PARTS[n]
            return folder / "onnx" / f"{n}{'' if d == 'fp32' else '_' + d}.onnx"
        self.encoder = _session(part("speech_encoder"), threads)
        self.embed = _session(part("embed_tokens"), threads)
        self.lm = _session(part("language_model"), threads)
        self.decoder = _session(part("conditional_decoder"), threads)
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.kokoro = kokoro
        self.kv = [(i.name, np.float16 if i.type == "tensor(float16)" else np.float32)
                   for i in self.lm.get_inputs() if "past_key_values" in i.name]

    def voice_for(self, voice: str, speed: float):
        """The companion's voice, cloned from Kokoro saying REF_TEXT (done once per companion, then cached)."""
        ref = self.kokoro.say(REF_TEXT, (voice, speed)).astype(np.float32)[np.newaxis, :]
        cond_emb, prompt_token, spk_emb, spk_feat = self.encoder.run(None, {"audio_values": ref})
        return {"cond_emb": cond_emb, "prompt_token": prompt_token, "spk_emb": spk_emb, "spk_feat": spk_feat}

    def say(self, text: str, v, penalty: float = 1.2) -> np.ndarray:
        ids = np.array([self.tokenizer.encode(text).ids], dtype=np.int64)
        max_new = int(25 * (len(text.split()) * 0.7 + 4))
        embeds = np.concatenate((v["cond_emb"], self.embed.run(None, {"input_ids": ids})[0]), axis=1)
        n = embeds.shape[1]
        past = {name: np.zeros([1, CBT_KV_HEADS, 0, CBT_HEAD_DIM], dtype=dt) for name, dt in self.kv}
        mask = np.ones((1, n), dtype=np.int64)
        pos = np.arange(n, dtype=np.int64).reshape(1, -1)
        out = [CBT_START]
        for _ in range(max_new):
            logits, *present = self.lm.run(None, dict(inputs_embeds=embeds, attention_mask=mask, position_ids=pos,
                                                       **past))
            scores = logits[:, -1, :].astype(np.float32)
            seen = np.array([out], dtype=np.int64)
            s = np.take_along_axis(scores, seen, axis=1)
            np.put_along_axis(scores, seen, np.where(s < 0, s * penalty, s / penalty), axis=1)
            nxt = int(np.argmax(scores, axis=-1)[0])
            out.append(nxt)
            if nxt == CBT_STOP:
                break
            embeds = self.embed.run(None, {"input_ids": np.array([[nxt]], dtype=np.int64)})[0]
            mask = np.concatenate([mask, np.ones((1, 1), dtype=np.int64)], axis=1)
            pos = pos[:, -1:] + 1
            for (name, _), value in zip(self.kv, present):
                past[name] = value
        speech = np.array([[t for t in out[1:] if t != CBT_STOP]], dtype=np.int64)
        speech = np.concatenate([v["prompt_token"], speech, np.full((1, 3), CBT_SILENCE, dtype=np.int64)], axis=1)
        wav = self.decoder.run(None, dict(speech_tokens=speech, speaker_embeddings=v["spk_emb"],
                                          speaker_features=v["spk_feat"]))[0]
        return np.asarray(wav, dtype=np.float32).squeeze()      # only the new speech (as in the model card)


# --- measuring ---------------------------------------------------------------------------------------

TAG_RE = re.compile(r"\[[a-z ]+\]\s*")


def strip_tags(text: str) -> str:
    return TAG_RE.sub("", text).strip()


def write_wav(path: Path, audio: np.ndarray, rate: int = SR) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(np.asarray(audio, dtype=np.float32), -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(rate)
        w.writeframes(pcm.tobytes())


def median_f0(a: np.ndarray, sr: int = SR) -> float:
    """Median pitch over voiced 40 ms frames (autocorrelation), Hz."""
    frame, hop = int(0.04 * sr), int(0.02 * sr)
    f0s = []
    for i in range(0, len(a) - frame, hop):
        f = a[i:i + frame].astype(np.float64)
        if np.sqrt(np.mean(f ** 2)) < 0.02:
            continue
        f = f - f.mean()
        ac = np.correlate(f, f, "full")[frame - 1:]
        lo, hi = int(sr / 400), int(sr / 60)
        seg = ac[lo:hi]
        if seg.size == 0 or seg.max() <= 0:
            continue
        lag = lo + int(np.argmax(seg))
        if ac[lag] > 0.3 * ac[0]:
            f0s.append(sr / lag)
    return round(float(np.median(f0s)), 1) if f0s else 0.0


_ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
         "seventeen eighteen nineteen").split()
_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def number_words(n: int) -> str:
    """168 -> "one hundred and sixty eight" (up to 999 999), the way the lines spell numbers."""
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + ("" if n % 10 == 0 else " " + _ONES[n % 10])
    if n < 1000:
        return _ONES[n // 100] + " hundred" + ("" if n % 100 == 0 else " and " + number_words(n % 100))
    return number_words(n // 1000) + " thousand" + ("" if n % 1000 == 0 else " " + number_words(n % 1000))


def spoken(text: str) -> str:
    """Whisper writes "24 times 7 is 168": compare it as the words that were said."""
    text = re.sub(r"\b(\d{1,6})\b", lambda m: number_words(int(m.group(1))), text.replace(",", " "))
    return re.sub(r"\band\b", " ", text.replace("-", " "), flags=re.I)


def wer(reference: str, heard: str) -> float:
    sys.path.insert(0, str(ROOT / "scripts"))
    from voice_bench import word_errors
    edits, n = word_errors(spoken(reference), spoken(heard))
    return edits / max(n, 1)


def read_aloud(tag: str, heard: str) -> bool:
    """Whisper wrote the tag's word as a word: the engine said "laugh" instead of laughing. Whisper's own
    note for a real sound, "(laughs)" or "[LAUGHTER]", doesn't count."""
    text = re.sub(r"[(\[][^)\]]*[)\]]", " ", heard.lower())
    return re.search(rf"\b{tag[:5]}\w*", text) is not None


def measure(engine, ear, voices: dict, clips: Path, out=print) -> dict:
    """Every line in every companion's voice: timings, Whisper, tags, pitch."""
    from red.bench import to_16k
    res = {"engine": engine.name, "companions": {}}
    for cid, (voice, speed) in voices.items():
        began = time.perf_counter()
        v = engine.voice_for(voice, speed)
        clone_s = time.perf_counter() - began
        engine.say(FIRST, v)                                                     # warm
        firsts = []
        for _ in range(3):
            t = time.perf_counter()
            a = engine.say(FIRST, v)
            firsts.append(time.perf_counter() - t)
        write_wav(clips / f"{engine.name}-{cid}-first.wav", a)
        t = time.perf_counter()
        long_audio = engine.say(LONG, v)
        rtf = (time.perf_counter() - t) / max(long_audio.size / SR, 1e-6)
        write_wav(clips / f"{engine.name}-{cid}-long.wav", long_audio)
        lines, errors = [], []
        for i, text in enumerate(PLAIN):
            a = engine.say(text, v)
            heard = ear.transcribe(to_16k(a))
            errors.append(wer(text, heard))
            write_wav(clips / f"{engine.name}-{cid}-plain{i}.wav", a)
            lines.append({"text": text, "heard": heard, "wer": round(errors[-1], 3), "seconds": round(a.size / SR, 2)})
        tags = []
        for tag, text in TAGGED:
            with_tag = engine.say(text if tag in engine.tags else strip_tags(text), v)
            without = engine.say(strip_tags(text), v)
            heard = ear.transcribe(to_16k(with_tag))
            write_wav(clips / f"{engine.name}-{cid}-{tag}.wav", with_tag)
            tags.append({"tag": tag, "text": text, "heard": heard, "rendered": tag in engine.tags,
                         "read_aloud": read_aloud(tag, heard),
                         "extra_s": round((with_tag.size - without.size) / SR, 2),
                         "wer": round(wer(strip_tags(text), heard), 3)})
        pitch = median_f0(np.concatenate([engine.say(t, v) for t in PLAIN[:2]]))
        row = {"voice": voice, "speed": speed, "clone_s": round(clone_s, 2),
               "first_audio_s": round(statistics.median(firsts), 3), "rtf": round(rtf, 3),
               "wer": round(statistics.mean(errors), 3), "pitch_hz": pitch, "lines": lines, "tags": tags}
        res["companions"][cid] = row
        out(f"  {engine.name:17s} {cid:5s} first audio {row['first_audio_s']:.2f} s, RTF {row['rtf']:.2f}, "
            f"WER {row['wer']:.0%}, pitch {pitch:.0f} Hz, tags read aloud "
            f"{sum(x['read_aloud'] for x in tags)}, tag extra {', '.join(str(x['extra_s']) for x in tags)} s")
    return summarize(res)


def summarize(res: dict) -> dict:
    """The engine's totals from its companions' rows."""
    comps = list(res["companions"].values())
    res["first_audio_median"] = round(statistics.median(c["first_audio_s"] for c in comps), 3)
    res["wer_mean"] = round(statistics.mean(c["wer"] for c in comps), 3)
    res["tags_read_aloud"] = sum(x["read_aloud"] for c in comps for x in c["tags"])
    res["tags_with_sound"] = sum(1 for c in comps for x in c["tags"] if x["rendered"] and x["extra_s"] >= 0.3)
    pitches = sorted(c["pitch_hz"] for c in comps)
    res["pitch_gap_min"] = round(min((b - a for a, b in zip(pitches, pitches[1:])), default=0.0), 1)
    return res


def decide(results: list[dict], candidates: list[dict]) -> dict:
    ok = {c["id"]: c for c in candidates if c.get("runnable")}
    live = [r for r in results if r["engine"] != "kokoro" and r["engine"] in ok and r["first_audio_median"] <= 1.0
            and r["wer_mean"] <= 0.10 and r["tags_read_aloud"] == 0]
    clips = [r for r in results if r["engine"] != "kokoro" and r["engine"] in ok and r["wer_mean"] <= 0.15
             and r["tags_with_sound"] > 0]
    live.sort(key=lambda r: r["first_audio_median"])
    clips.sort(key=lambda r: r["wer_mean"])
    why = []
    for r in results:
        if r["engine"] == "kokoro":
            continue
        reasons = []
        if r["first_audio_median"] > 1.0:
            reasons.append(f"first audio {r['first_audio_median']:.2f} s > 1.0 s")
        if r["wer_mean"] > 0.10:
            reasons.append(f"word errors {r['wer_mean']:.0%} > 10%")
        if r["tags_read_aloud"]:
            reasons.append(f"{r['tags_read_aloud']} tags read aloud")
        why.append(f"{r['engine']}: " + ("passes" if not reasons else "; ".join(reasons)))
    for c in candidates:
        if not c.get("runnable"):
            reason = c.get("skip") or c.get("sac", "") if c.get("licence_ok") else f"licence {c.get('licence', '?')}"
            why.append(f"{c['id']}: not run ({reason})")
    return {"live_engine": live[0]["engine"] if live else None,
            "clip_engine": clips[0]["engine"] if clips else None, "why": why}


# --- the sheet ---------------------------------------------------------------------------------------

def render_report(data: dict) -> str:
    d = data["decision"]
    lines = [f"# Voice bake-off {data['when']}", "",
             f"**Live engine for Plus:** {d['live_engine'] or 'none passed: Plus speaks with Kokoro and clips'}.  ",
             f"**Clip-bank engine (build time):** {d['clip_engine'] or 'none passed'}.", "",
             f"On {data['cpu']}, {data['threads'] or 'all'} CPU threads, onnxruntime CPU.", "",
             "| Engine | First audio (median) | Word errors | Tags read aloud | Tags with a sound | Pitch gap (min) |",
             "|---|---|---|---|---|---|"]
    for r in data["results"]:
        lines.append(f"| {r['engine']} | {r['first_audio_median']:.2f} s | {r['wer_mean']:.0%} | {r['tags_read_aloud']} | "
                     f"{r['tags_with_sound']} | {r['pitch_gap_min']} Hz |")
    lines += ["", "| Engine | Companion | Voice | First audio | RTF | WER | Pitch | Clone |", "|---|---|---|---|---|---|---|---|"]
    for r in data["results"]:
        for cid, c in r["companions"].items():
            lines.append(f"| {r['engine']} | {cid} | {c['voice']} | {c['first_audio_s']:.2f} s | {c['rtf']:.2f} | "
                         f"{c['wer']:.0%} | {c['pitch_hz']:.0f} Hz | {c['clone_s']:.1f} s |")
    lines += ["", "## Why", ""] + [f"- {w}" for w in d["why"]]
    lines += ["", "## Candidates", "", "| Model | Licence | Weights | Smart App Control | Measured |", "|---|---|---|---|---|"]
    for c in data["candidates"]:
        lines.append(f"| {c['id']} ({c['repo']}) | {c.get('licence')} | {c.get('run_gb')} GB | {c.get('sac')} | "
                     f"{'yes' if c.get('runnable') else 'no: ' + (c.get('skip') or 'licence')} |")
    return "\n".join(lines) + "\n"


def render_sheet(data: dict) -> str:
    """The listening sheet: every clip side by side, with the numbers. Open it in a browser."""
    esc = html.escape
    engines = [r["engine"] for r in data["results"]]
    rows = []
    for cid in COMPANIONS:
        rows.append(f"<h2>{esc(cid.capitalize())}</h2><table><tr><th>Line</th>" +
                    "".join(f"<th>{esc(e)}</th>" for e in engines) + "</tr>")
        keys = [("first", FIRST), ("long", LONG)] + [(f"plain{i}", t) for i, t in enumerate(PLAIN)] + \
               [(tag, text) for tag, text in TAGGED]
        for key, text in keys:
            cells = "".join(f'<td><audio controls preload="none" src="clips/{esc(e)}-{cid}-{key}.wav"></audio></td>'
                            for e in engines)
            rows.append(f"<tr><td>{esc(text)}</td>{cells}</tr>")
        rows.append("</table>")
    summary = render_report(data)
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>Voice bake-off</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root {{ --bg:#fff; --fg:#1d1d1f; --line:#ddd; --muted:#666; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#16161a; --fg:#eee; --line:#333; --muted:#aaa; }} }}
body {{ background:var(--bg); color:var(--fg); font:15px/1.5 system-ui, sans-serif; margin:0 auto; padding:16px;
       max-width:1100px; }}
table {{ border-collapse:collapse; width:100%; margin:8px 0 24px; }}
td, th {{ border-bottom:1px solid var(--line); padding:6px 8px; text-align:left; vertical-align:middle; }}
audio {{ width:220px; max-width:100%; }}
pre {{ white-space:pre-wrap; color:var(--muted); font-size:13px; }}
</style></head><body>
<h1>Voice bake-off</h1>
<p>Listen across a row: the same line in each engine, in that companion's voice. Does the clone sound like the
Kokoro voice? Do the laughs, chuckles and sighs sound real? Write your picks under Day 3 in docs/archive/plan-v1.md, or tell Red.</p>
{''.join(rows)}
<h2>The numbers</h2><pre>{esc(summary)}</pre>
</body></html>
"""


def run(threads: int, engines: list[str], out=print) -> Path:
    from red import companions
    from red.stt import Transcriber
    from red.config import load_settings
    from red.hardware import cpu_name
    settings = load_settings()
    cand_path = work() / "candidates.json"
    candidates = json.loads(cand_path.read_text(encoding="utf-8"))["rows"] if cand_path.exists() else check(out)
    voices = {}
    for cid in COMPANIONS:
        c = companions.load(cid, settings.home)
        voices[cid] = (c.voice_id, float(c.voice.get("speed", 1.0)))
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
    folder = work() / stamp
    clips = folder / "clips"
    ear = Transcriber(settings.models_dir / "whisper", "base.en", "cpu", beam_size=1)
    ear.load()
    kokoro = KokoroBake(threads)
    results = []
    for name in engines:
        out(f"{name}...")
        if name == "kokoro":
            engine = kokoro
        elif name == "chatterbox-turbo":
            if not (cbt_dir() / "tokenizer.json").exists():
                out("  not downloaded: python scripts/voice_bakeoff.py fetch chatterbox-turbo")
                continue
            engine = ChatterboxTurbo(cbt_dir(), threads, kokoro)
        else:
            out(f"  {name} can't run here (see check)")
            continue
        results.append(measure(engine, ear, voices, clips, out))
    data = {"when": datetime.now().isoformat(timespec="seconds"), "cpu": cpu_name(), "threads": threads,
            "candidates": candidates, "results": results}
    data["decision"] = decide(results, candidates)
    write(folder, data)
    out(render_report(data))
    return folder


def rescore(folder: Path, out=print) -> Path:
    """Grade a run again from what Whisper heard (results.json), without making the clips again."""
    data = json.loads((folder / "results.json").read_text(encoding="utf-8"))
    for r in data["results"]:
        for c in r["companions"].values():
            for line in c["lines"]:
                line["wer"] = round(wer(line["text"], line["heard"]), 3)
            for t in c["tags"]:
                t["wer"] = round(wer(strip_tags(t["text"]), t["heard"]), 3)
                t["read_aloud"] = read_aloud(t["tag"], t["heard"])
            c["wer"] = round(statistics.mean(x["wer"] for x in c["lines"]), 3)
        summarize(r)
    data["decision"] = decide(data["results"], data["candidates"])
    write(folder, data)
    out(render_report(data))
    return folder


def write(folder: Path, data: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "results.json").write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    (folder / "report.md").write_text(render_report(data), encoding="utf-8")
    (folder / "sheet.html").write_text(render_sheet(data), encoding="utf-8")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    f = sub.add_parser("fetch")
    f.add_argument("engine", choices=["chatterbox-turbo"])
    r = sub.add_parser("run")
    r.add_argument("--threads", type=int, default=0, help="CPU threads (0: onnxruntime's default)")
    r.add_argument("--engines", default="kokoro,chatterbox-turbo")
    g = sub.add_parser("rescore", help="grade a run's folder again from what Whisper heard")
    g.add_argument("folder", type=Path)
    args = p.parse_args(argv)
    if args.cmd == "check":
        check()
    elif args.cmd == "rescore":
        rescore(args.folder)
    elif args.cmd == "fetch":
        print(f"Chatterbox-Turbo ONNX -> {fetch()}")
    else:
        print(f"Saved in {run(args.threads, args.engines.split(','))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
