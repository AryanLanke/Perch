"""How well "ask when unsure" (red/unsure.py) catches what Whisper got wrong (A2e, docs/archive/plan-v1.md 4b step 6).

    python scripts/hearing_confidence.py --model large-v3-turbo --device cuda     (heavy: loads a Whisper)
    python scripts/hearing_confidence.py --summary [file]                          (light)

For every clip with a known text (the bench sentences in RED_HOME\\cache\\voice-bench, clean and
noisy, and the user's own "Hey Red, open YouTube" takes in RED_HOME\\cache\\wake-corpus), the run
keeps what Transcriber.hear() gives: the text, each word's probability and the beam's other
hypotheses. --summary then plays red.unsure.doubt() over them for a grid of thresholds: questions
asked about sentences heard right (each one an annoyance), sentences heard wrong that got a question,
and how many of those the offered alternative would have fixed. The user's clips never leave this PC;
the output stays under RED_HOME\\cache.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from voice_bench import NAMES, bench_dir, home  # noqa: E402

# What the user said in each "Hey Red, open YouTube" take (by ear and by every model: 02-05 end in
# "now"; 07 is something else, so it's left out).
CMD_REFERENCE = {f"hey-red-cmd-{i:02d}.wav": "Hey Red, open YouTube now." if 2 <= i <= 5 else "Hey Red, open YouTube."
                 for i in range(1, 11) if i != 7}
DEFAULT_OUT = home() / "cache" / "voice-bench" / "a2e-confidence.jsonl"


def clips():
    """(name, path, reference) for every clip with a known text."""
    items = json.loads((bench_dir() / "items.json").read_text(encoding="utf-8"))
    for i, item in enumerate(items):
        for suffix in ("", "-noisy"):
            path = bench_dir() / f"{i:02d}{suffix}.wav"
            if path.exists():
                yield f"bench{suffix}-{i:02d}", path, item["said"]
    corpus = home() / "cache" / "wake-corpus"
    for name, ref in CMD_REFERENCE.items():
        if (corpus / name).exists():
            yield f"user-{name[:-4]}", corpus / name, ref


def degrade(audio: np.ndarray, snr_db: float, rng) -> np.ndarray:
    """The clip as the user's quiet mic hears it in a room: brown-ish noise at `snr_db`, then scaled to
    a peak of 0.05 (what Red's own voice reached on that mic). Gives the models real mistakes to catch."""
    audio = audio.astype(np.float32)
    noise = np.cumsum(rng.standard_normal(audio.size)).astype(np.float32)
    noise -= np.convolve(noise, np.ones(400) / 400, mode="same")          # no drift: low rumble + hiss
    noise += 0.3 * rng.standard_normal(audio.size).astype(np.float32) * noise.std()
    speech_power = float(np.mean(audio ** 2)) or 1e-9
    noise *= np.sqrt(speech_power / (10 ** (snr_db / 10)) / (float(np.mean(noise ** 2)) or 1e-9))
    mixed = audio + noise
    return (mixed * (0.05 / (float(np.max(np.abs(mixed))) or 1.0))).astype(np.float32)


def run(args) -> None:
    from red.stt import Transcriber, default_beam
    from red.wake_corpus import read_wav

    t = Transcriber(home() / "models" / "whisper", args.model, args.device, beam_size=default_beam(args.model),
                    hotwords=NAMES, cpu_threads=args.threads)
    t.load()
    out = Path(args.json)
    out.parent.mkdir(parents=True, exist_ok=True)
    plain_ms: list[float] = []
    hear_ms: list[float] = []
    first = True
    rng = np.random.default_rng(15)
    with out.open("a", encoding="utf-8") as f:
        for name, path, ref in clips():
            audio = read_wav(path)
            if args.snr is not None:
                audio = degrade(audio, args.snr, rng)
                name = f"{name}-snr{args.snr:g}"
            if first:
                t.hear(audio)                    # warm up
                first = False
            t0 = time.perf_counter()
            text = t.transcribe(audio)
            plain_ms.append((time.perf_counter() - t0) * 1000)
            t0 = time.perf_counter()
            heard = t.hear(audio)
            hear_ms.append((time.perf_counter() - t0) * 1000)
            f.write(json.dumps({
                "model": args.model, "device": t.device, "clip": name, "said": ref, "heard": heard.text,
                "same_text": text == heard.text, "score": heard.score, "others": heard.others,
                "words": [(w.text, round(w.probability, 4)) for w in heard.words]}) + "\n")
    print(f"{args.model} on {t.device}: transcribe {statistics.median(plain_ms):.0f} ms, "
          f"hear (words + hypotheses) {statistics.median(hear_ms):.0f} ms median over {len(plain_ms)} clips")


def _heard(row):
    from red.stt import Heard, Word
    return Heard(row["heard"], tuple(Word(w, p) for w, p in row["words"]), None, row["score"],
                 tuple((h, s) for h, s in row["others"]))


def _group(row) -> str:
    """The model, and the noise added (from the clip's name), so each condition is summed apart."""
    noise = row["clip"].rsplit("-snr", 1)
    return f"{row['model']} with noise at {noise[1]} dB" if len(noise) == 2 else row["model"]


def _same(a: str, b: str) -> bool:
    from red.unsure import WAKE_WORDS, canon
    return [c for c, _ in canon(a) if c not in WAKE_WORDS] == [c for c, _ in canon(b) if c not in WAKE_WORDS]


args_below: float | None = None
args_margin = 0.7


def summary(path: str) -> None:
    from red.unsure import doubt, settle
    from red.wakeword import strip_wake_phrase

    rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    names = {n.strip() for n in NAMES.split(",")}
    for model in sorted({_group(r) for r in rows}):
        mine = [r for r in rows if _group(r) == model]
        right = [r for r in mine if _same(r["said"], r["heard"])]
        wrong = [r for r in mine if r not in right]
        print(f"\n{model}: {len(mine)} clips, {len(wrong)} heard wrong (case, punctuation, digits, fillers ignored), "
              f"{sum(r['same_text'] for r in mine)}/{len(mine)} hear() == transcribe()")
        # Wrong in a way a question can help: not only a name or the wake words (never asked about).
        helpable = [r for r in wrong if not _same_but_names(r["said"], r["heard"], names)]
        print(f"   {len(helpable)} of them wrong in more than a name or the wake words")
        # (word probability below, margin): None = the hypotheses' scores alone (no word_timestamps).
        for below in (None, 0.3, 0.5, 0.7):
            for margin in (0.7, 1.4, 2.1, 3.0):
                asked_right = fixed = asked_wrong = 0
                for r in mine:
                    text = strip_wake_phrase(r["heard"]) or r["heard"]
                    d = doubt(_heard(r), text, names=names, below=below, margin=margin)
                    if d is None:
                        continue
                    if r in right:
                        asked_right += 1
                    else:
                        asked_wrong += 1
                        kind, new = settle(d, d.alternative) if d.alternative else ("", None)
                        if new and _same(strip_wake_phrase(r["said"]) or r["said"], new):
                            fixed += 1
                rule = "scores only" if below is None else f"word p < {below:.1f}"
                print(f"   {rule:>14}, margin {margin:.1f}: right sentences asked {asked_right}/{len(right)}; "
                      f"wrong ones asked {asked_wrong}/{len(wrong)}, fixed by the alternative {fixed}")
        for r in helpable:
            text = strip_wake_phrase(r["heard"]) or r["heard"]
            d = doubt(_heard(r), text, names=names, below=args_below, margin=args_margin)
            print(f"   wrong: {r['clip']}: said {r['said']!r}, heard {r['heard']!r}"
                  + (f" -> asks {d.question()!r}" if d else ""))
        for r in right:
            text = strip_wake_phrase(r["heard"]) or r["heard"]
            d = doubt(_heard(r), text, names=names, below=args_below, margin=args_margin)
            if d:
                print(f"   asked for nothing: {r['clip']}: {r['heard']!r} -> {d.question()!r}")


def _same_but_names(said: str, heard: str, names) -> bool:
    from red.unsure import WAKE_WORDS, canon, norm
    skip = WAKE_WORDS | {norm(n) for n in names}
    keep = lambda t: [c for c, w in canon(t) if w not in skip and c not in skip]   # noqa: E731
    return keep(said) == keep(heard)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", default="large-v3-turbo")
    p.add_argument("--device", default="auto")
    p.add_argument("--threads", type=int, default=0)
    p.add_argument("--snr", type=float, help="add room noise at this signal-to-noise ratio (dB), quiet mic level")
    p.add_argument("--json", default=str(DEFAULT_OUT))
    p.add_argument("--summary", nargs="?", const=str(DEFAULT_OUT))
    args = p.parse_args()
    if args.summary:
        summary(args.summary)
    else:
        run(args)


if __name__ == "__main__":
    main()
