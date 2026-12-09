"""Does a gain before Whisper help a quiet microphone? (A2e2, docs/archive/plan-v1.md A2e step 7)

    python scripts/hearing_gain.py --model large-v3-turbo --device cuda     (heavy: loads a Whisper)
    python scripts/hearing_gain.py --model small.en --device cpu --threads 4

The user's own takes (RED_HOME\\cache\\wake-corpus: "Hey Red, open YouTube" x10, at the level their mic
recorded them, peak about 0.08) and the bench sentences at the quiet mic level (peak 0.05, clean and
with room noise at 10 and 0 dB) are heard as they are and made louder first (to a peak of 0.3 and of
0.5, at most 20x, as the wake check does). Whisper's features are log-mel with no loudness
normalisation, so a quiet clip reaches it shifted down. Output stays under RED_HOME\\cache.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from hearing_confidence import CMD_REFERENCE, degrade  # noqa: E402
from voice_bench import NAMES, bench_dir, home, word_errors  # noqa: E402

TARGETS = (None, 0.3, 0.5)
MAX_GAIN = 20.0


def louder(audio: np.ndarray, target: float | None) -> np.ndarray:
    peak = float(np.abs(audio).max()) or 1.0
    if target is None or peak >= target:
        return audio
    return (audio * min(target / peak, MAX_GAIN)).astype(np.float32)


def main() -> None:
    from red.stt import Transcriber, default_beam
    from red.wake_corpus import read_wav

    p = argparse.ArgumentParser()
    p.add_argument("--model", default="large-v3-turbo")
    p.add_argument("--device", default="auto")
    p.add_argument("--threads", type=int, default=0)
    args = p.parse_args()
    t = Transcriber(home() / "models" / "whisper", args.model, args.device, beam_size=default_beam(args.model),
                    hotwords=NAMES, cpu_threads=args.threads)
    t.load()
    rng = np.random.default_rng(31)
    groups: dict[str, list] = {}
    corpus = home() / "cache" / "wake-corpus"
    for name, ref in CMD_REFERENCE.items():
        if (corpus / name).exists():
            groups.setdefault("the user's takes, as recorded", []).append((read_wav(corpus / name), ref))
    items = json.loads((bench_dir() / "items.json").read_text(encoding="utf-8"))
    for i, item in enumerate(items):
        clean = read_wav(bench_dir() / f"{i:02d}.wav")
        quiet = (clean * (0.05 / (float(np.abs(clean).max()) or 1.0))).astype(np.float32)
        groups.setdefault("bench, quiet mic, clean", []).append((quiet, item["said"]))
        for snr in (10.0, 0.0):
            groups.setdefault(f"bench, quiet mic, {snr:g} dB", []).append((degrade(clean, snr, rng), item["said"]))
    out = home() / "cache" / "voice-bench" / "a2e2-gain.jsonl"
    with out.open("a", encoding="utf-8") as f:
        for group, clips in groups.items():
            peaks = [float(np.abs(a).max()) for a, _ in clips]
            line = []
            for target in TARGETS:
                edits = words = wrong = 0
                for audio, ref in clips:
                    heard = t.transcribe(louder(audio, target))
                    e, n = word_errors(ref, heard)
                    edits, words, wrong = edits + e, words + n, wrong + (e > 0)
                    f.write(json.dumps({"model": args.model, "group": group, "target": target, "said": ref,
                                        "heard": heard}) + "\n")
                line.append(f"{'as is' if target is None else f'to {target:g}'}: {100 * edits / words:.1f}% "
                            f"({wrong}/{len(clips)})")
            print(f"{args.model} {group} (peak median {np.median(peaks):.3f}): " + ", ".join(line))


if __name__ == "__main__":
    main()
