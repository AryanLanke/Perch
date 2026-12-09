"""Does hearing in context help, and is the prompt ever read back? (A2e2, docs/archive/plan-v1.md A2e step 6)

    python scripts/hearing_context.py render                                  (Kokoro; the context clips)
    python scripts/hearing_context.py run --model large-v3-turbo --device cuda   (heavy: loads a Whisper)
    python scripts/hearing_context.py run --model small.en --device cpu --threads 4
    python scripts/hearing_context.py summary [file]                          (light)

The context set (tests/fixtures/voice/context.json) is a line Red said and the user's short answer to
it. Each answer is rendered in Kokoro's voices, clean and with room noise at the user's quiet mic level
(10, 5 and 0 dB), and heard three ways: with no context, with its own Red line, and with an unrelated
one. The bench sentences and the user's own "Hey Red, open YouTube" takes are heard with no context and
with an unrelated line (they must not get worse), and silence and room noise with every line (any words
there are made up; words from the prompt are a read-back). The output stays under RED_HOME\\cache.
"""

from __future__ import annotations

import argparse
import json
import logging
import statistics
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from hearing_confidence import CMD_REFERENCE, degrade  # noqa: E402
from voice_bench import NAMES, VOICES, bench_dir, home, word_errors  # noqa: E402

PAIRS = ROOT / "tests" / "fixtures" / "voice" / "context.json"
CLIPS = home() / "cache" / "voice-bench" / "context"
DEFAULT_OUT = home() / "cache" / "voice-bench" / "a2e2-context.jsonl"
SNRS = (None, 10.0, 5.0, 0.0)


def pairs() -> list[dict]:
    return json.loads(PAIRS.read_text(encoding="utf-8"))


def render() -> None:
    from red.audio import resample
    from red.tts_kokoro import KokoroEngine, MODEL_FILE, VOICES_FILE
    from red.wake_corpus import write_wav

    folder = home() / "models" / "kokoro"
    engine = KokoroEngine(folder / MODEL_FILE, folder / VOICES_FILE)
    CLIPS.mkdir(parents=True, exist_ok=True)
    for i, pair in enumerate(pairs()):
        voice = VOICES[i % len(VOICES)]
        speed = (0.95, 1.0, 1.08)[i % 3]
        audio = resample(engine.create(pair["said"], voice, speed), 24_000, 16_000)
        lead = np.zeros(int(0.45 * 16_000), np.float32)
        write_wav(CLIPS / f"{i:02d}.wav", np.concatenate([lead, audio, lead]))
        print(f"{i:02d} {voice:11s} {pair['said']}")


def unrelated(i: int, lines: list[str]) -> str:
    """Another pair's Red line, far from this one."""
    return lines[(i + len(lines) // 2) % len(lines)]


class _ReadBacks(logging.Handler):
    def __init__(self):
        super().__init__()
        self.count = 0

    def emit(self, record):
        if "read Red's last line back" in record.getMessage():   # the plain decode was taken
            self.count += 1


def run(args) -> None:
    from red.stt import Transcriber, default_beam
    from red.wake_corpus import read_wav

    t = Transcriber(home() / "models" / "whisper", args.model, args.device, beam_size=default_beam(args.model),
                    hotwords=NAMES, cpu_threads=args.threads)
    t.load()
    reads = _ReadBacks()
    logging.getLogger("red.stt").addHandler(reads)
    logging.getLogger("red.stt").setLevel(logging.INFO)
    rng = np.random.default_rng(22)
    lines = [p["red"] for p in pairs()]
    out = Path(args.json)
    out.parent.mkdir(parents=True, exist_ok=True)
    timing: dict[str, list[float]] = {}

    def hear(f, kind, clip, said, audio, context, condition, snr):
        before = reads.count
        t0 = time.perf_counter()
        heard = t.hear(audio, context=context)
        ms = (time.perf_counter() - t0) * 1000
        timing.setdefault(condition, []).append(ms)
        f.write(json.dumps({"model": args.model, "device": t.device, "kind": kind, "clip": clip, "snr": snr,
                            "condition": condition, "context": context, "said": said, "heard": heard.text,
                            "read_back": reads.count > before, "ms": round(ms, 1)}) + "\n")

    t.hear(np.zeros(16_000, np.float32))           # warm up
    with out.open("a", encoding="utf-8") as f:
        for snr in SNRS:
            for i, pair in enumerate(pairs()):
                audio = read_wav(CLIPS / f"{i:02d}.wav")
                if snr is not None:
                    audio = degrade(audio, snr, rng)
                for condition, context in (("none", None), ("own", pair["red"]), ("other", unrelated(i, lines))):
                    hear(f, "context", f"ctx-{i:02d}", pair["said"], audio, context, condition, snr)
        items = json.loads((bench_dir() / "items.json").read_text(encoding="utf-8"))
        corpus = home() / "cache" / "wake-corpus"
        others = [(f"bench-{i:02d}", bench_dir() / f"{i:02d}.wav", it["said"]) for i, it in enumerate(items)]
        others += [(f"user-{n[:-4]}", corpus / n, ref) for n, ref in CMD_REFERENCE.items() if (corpus / n).exists()]
        for snr in (None, 5.0):
            for i, (clip, path, said) in enumerate(others):
                audio = read_wav(path)
                if snr is not None:
                    audio = degrade(audio, snr, rng)
                for condition, context in (("none", None), ("other", lines[i % len(lines)])):
                    hear(f, "plain", clip, said, audio, context, condition, snr)
        # Nothing said: 1.5 s of silence, and 2 s of room noise at the quiet mic level.
        quiet = {"silence": np.zeros(24_000, np.float32),
                 "noise": degrade(np.full(32_000, 1e-4, np.float32), -30.0, rng)}
        for clip, audio in quiet.items():
            for line in [None, *lines]:
                hear(f, "nothing", clip, "", audio, line, "none" if line is None else "own", None)
    for condition, ms in timing.items():
        print(f"{args.model} on {t.device}, {condition}: {statistics.median(ms):.0f} ms median over {len(ms)}")
    print(f"read back and heard again: {reads.count}")


def _rate(rows) -> str:
    edits = sum(word_errors(r["said"], r["heard"])[0] for r in rows)
    total = sum(word_errors(r["said"], r["heard"])[1] for r in rows) or 1
    wrong = sum(word_errors(r["said"], r["heard"])[0] > 0 for r in rows)
    return f"{100 * edits / total:5.1f}% words wrong, {wrong:3d}/{len(rows)} sentences"


def summary(path: str) -> None:
    from red.stt import reads_back
    rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    for model in sorted({r["model"] for r in rows}):
        mine = [r for r in rows if r["model"] == model]
        print(f"\n{model}:")
        for kind in ("context", "plain"):
            for snr in sorted({r["snr"] for r in mine if r["kind"] == kind}, key=lambda s: -1 if s is None else -s):
                for condition in ("none", "own", "other"):
                    group = [r for r in mine if r["kind"] == kind and r["snr"] == snr and r["condition"] == condition]
                    if group:
                        noise = "clean" if snr is None else f"{snr:g} dB"
                        ms = statistics.median(r["ms"] for r in group)
                        print(f"   {kind:7s} {noise:6s} {condition:5s}: {_rate(group)}, {ms:.0f} ms")
        nothing = [r for r in mine if r["kind"] == "nothing"]
        made_up = [r for r in nothing if r["heard"].strip()]
        print(f"   nothing said: {len(made_up)}/{len(nothing)} made up words "
              f"({sum(1 for r in made_up if r['condition'] == 'none')} with no context)")
        for r in made_up[:12]:
            print(f"      {r['clip']}: {r['heard']!r} (context {r['context']!r})")
        backs = [r for r in mine if r["read_back"]]
        print(f"   read back, the plain decode taken: {len(backs)}")
        for r in backs[:12]:
            print(f"      {r['condition']} {r['clip']} {r['snr']}: now {r['heard']!r} (context {r['context']!r})")
        # A read-back that got through: an unrelated line's words in the transcript (the own line's
        # words are often the answer: "In an hour." to "now, or in an hour?").
        left = [r for r in mine if r["condition"] == "other" and reads_back(r["heard"], r["context"])]
        print(f"   an unrelated line's words heard after the guard: {len(left)}")
        for r in left[:12]:
            print(f"      {r['clip']} {r['snr']}: {r['heard']!r} (context {r['context']!r})")
        kept = [r for r in mine if r["condition"] == "own" and reads_back(r["heard"], r["context"])]
        print(f"   answers that repeat Red's words, kept: {len(kept)}, of them right: "
              f"{sum(word_errors(r['said'], r['heard'])[0] == 0 for r in kept)}")
        # What the context changed, sentence by sentence.
        by = {}
        for r in mine:
            if r["kind"] == "context":
                by.setdefault((r["clip"], r["snr"]), {})[r["condition"]] = r
        for (clip, snr), c in sorted(by.items(), key=lambda x: (x[0][0], str(x[0][1]))):
            if {"none", "own"} <= c.keys() and c["none"]["heard"] != c["own"]["heard"]:
                e0 = word_errors(c["none"]["said"], c["none"]["heard"])[0]
                e1 = word_errors(c["own"]["said"], c["own"]["heard"])[0]
                mark = "better" if e1 < e0 else "worse" if e1 > e0 else "same"
                print(f"   {mark:6s} {clip} {snr}: {c['none']['heard']!r} -> {c['own']['heard']!r}")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("what", choices=("render", "run", "summary"))
    p.add_argument("file", nargs="?", default=str(DEFAULT_OUT))
    p.add_argument("--model", default="large-v3-turbo")
    p.add_argument("--device", default="auto")
    p.add_argument("--threads", type=int, default=0)
    p.add_argument("--json", default=str(DEFAULT_OUT))
    args = p.parse_args()
    if args.what == "render":
        render()
    elif args.what == "run":
        run(args)
    else:
        summary(args.file)


if __name__ == "__main__":
    main()
