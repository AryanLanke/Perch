"""Never cut off mid-thought: A2g's exit check on paused lines, in software (no mic, no speakers).

    python scripts/cutoff_check.py render                                    (Kokoro; light-ish)
    python scripts/heavy.py run A "cutoff check" -- python scripts/cutoff_check.py run --model large-v3-turbo --device cuda
    python scripts/cutoff_check.py run --model small.en --device cpu --threads 4
    python scripts/cutoff_check.py summary [file]

Each line in tests/fixtures/voice/paused.json is two halves, rendered by Kokoro in turn in each of its
voices. They are played into the real `record_command` at the speed of speech, with a pause of 0.8,
1.4 or 2.0 s between them, using the same waits and the same "does it sound finished?" check as
`VoiceApp._record` (RED_UNFINISHED_WAIT, the short pause for a finished sentence, the speculative
transcript). When the recording ends in the pause (a cut), the rest of the stream goes on to the real
`ResumeWatch`, as in the voice loop: if it hears the second half start within RED_TAKE_BACK_SECONDS, the
cut is taken back and both parts are answered together. A cut it misses is "answered as half a thought"
(the exit check: 0). The finished lines (no second half) measure the wait after a finished sentence,
which is most of the first word. Output stays under RED_HOME\\cache\\voice-bench.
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

from voice_bench import VOICES, home, word_errors  # noqa: E402

LINES = ROOT / "tests" / "fixtures" / "voice" / "paused.json"
CLIPS = home() / "cache" / "voice-bench" / "paused"
PAUSES = (0.8, 1.4, 2.0)
SR = 16_000
BLOCK = 480                      # 30 ms, as the real microphone reads


def lines() -> list[dict]:
    return json.loads(LINES.read_text(encoding="utf-8"))


def render() -> None:
    from red.audio import resample
    from red.tts_kokoro import MODEL_FILE, VOICES_FILE, KokoroEngine
    from red.wake_corpus import write_wav

    folder = home() / "models" / "kokoro"
    engine = KokoroEngine(folder / MODEL_FILE, folder / VOICES_FILE)
    CLIPS.mkdir(parents=True, exist_ok=True)
    for i, line in enumerate(lines()):
        voice = VOICES[i % len(VOICES)]
        for part in ("first", "rest"):
            if line[part]:
                audio = resample(engine.create(line[part], voice, 1.0), 24_000, SR)
                write_wav(CLIPS / f"{i:02d}-{part}.wav", audio)
        print(f"{i:02d} {voice:11s} {line['kind']:15s} {line['first']} / {line['rest']}")


class Stream:
    """A microphone that plays a prepared stream in real time: 30 ms every 30 ms, then room noise."""

    def __init__(self, audio: np.ndarray, seed: int = 3):
        tail = np.random.default_rng(seed).normal(0, 0.002, 6 * SR).astype(np.float32)
        self.audio = np.concatenate([audio, tail])
        self.pos = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return None

    def read(self, timeout: float = 2.0) -> np.ndarray:
        time.sleep(BLOCK / SR)
        block = self.audio[self.pos:self.pos + BLOCK]
        self.pos += BLOCK
        if block.size < BLOCK:
            block = np.concatenate([block, np.zeros(BLOCK - block.size, np.float32)])
        return block


def _noise(seconds: float, seed: int) -> np.ndarray:
    return np.random.default_rng(seed).normal(0, 0.002, int(seconds * SR)).astype(np.float32)


def run(args) -> None:
    from red.__main__ import SHORT_REPLY_SILENCE
    from red.audio import ResumeWatch, record_command
    from red.config import load_settings
    from red.smalltalk import sounds_finished
    from red.stt import Transcriber, default_beam
    from red.wake_corpus import read_wav

    s = load_settings(home())
    unfinished_wait = s.unfinished_wait_seconds
    t = Transcriber(home() / "models" / "whisper", args.model, args.device, beam_size=default_beam(args.model),
                    cpu_threads=args.threads)
    t.load()
    t.transcribe(_noise(1.0, 0) + 0.0)
    out_path = Path(args.out or home() / "cache" / "voice-bench" / f"a2g-cutoff-{args.model}.jsonl")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for i, line in enumerate(lines()):
        if args.only and line["kind"] != args.only:
            continue
        first = read_wav(CLIPS / f"{i:02d}-first.wav")
        rest = read_wav(CLIPS / f"{i:02d}-rest.wav") if line["rest"] else None
        for pause in (PAUSES if rest is not None else (None,)):
            lead = _noise(0.4, i)
            parts = [lead, first] + ([_noise(pause, i + 1), rest] if rest is not None else [])
            second_starts = (lead.size + first.size + int(pause * SR)) if rest is not None else None
            mic = Stream(np.concatenate(parts), seed=i)
            heard: dict = {}
            stats: dict = {}

            def is_complete(audio):
                start = time.perf_counter()
                text = t.transcribe(audio)
                heard.update(text=text, seconds=time.perf_counter() - start)
                if not sounds_finished(text):
                    return unfinished_wait
                return True if len(text.split()) >= 3 else max(SHORT_REPLY_SILENCE, 0.0)

            audio = record_command(max_seconds=s.max_command_seconds,
                                   silence_seconds=max(s.end_silence_seconds, unfinished_wait),
                                   quick_silence=s.quick_end_silence_seconds,
                                   speculate_after=s.speculate_after_seconds, is_complete=is_complete,
                                   mic=mic, stats=stats)
            ended_at = mic.pos
            cut = second_starts is not None and ended_at < second_starts
            row = {"i": i, "kind": line["kind"], "pause": pause, "cut": cut, "quiet": stats.get("quiet"),
                   "ready": stats.get("ready"), "heard": heard.get("text", ""), "model": args.model}
            if cut:
                watch = ResumeWatch(audio, mic=mic, take_back=s.take_back_seconds, hold=s.cut_log_seconds,
                                    silence_seconds=s.end_silence_seconds, max_seconds=s.max_command_seconds)
                watch._run()                                 # on this thread: the stream is real time anyway
                joined = watch.joined()
                row["taken_back"] = joined is not None
                if joined is not None:
                    text = t.transcribe(joined)
                    errors, total = word_errors(f"{line['first']} {line['rest']}", text)
                    row.update(joined=text, joined_errors=errors, joined_words=total)
            elif rest is not None:
                text = t.transcribe(audio)
                errors, total = word_errors(f"{line['first']} {line['rest']}", text)
                row.update(whole=text, whole_errors=errors, whole_words=total)
            rows.append(row)
            with out_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
            verdict = ("finished" if pause is None else
                       "cut, taken back" if cut and row.get("taken_back") else
                       "CUT, ANSWERED AS HALF" if cut else "waited")
            print(f"{i:02d} {line['kind']:15s} pause {pause if pause else '-':>4} {verdict:22s} "
                  f"quiet {row['quiet'] or 0:.2f} s  {row['heard'][:50]!r}", flush=True)
    summary_of(rows)


def summary_of(rows: list[dict]) -> None:
    paused = [r for r in rows if r["pause"] is not None]
    halves = [r for r in paused if r["cut"] and not r.get("taken_back")]
    taken = [r for r in paused if r["cut"] and r.get("taken_back")]
    print(f"\nPaused lines: {len(paused)}; waited through the pause {len(paused) - len(halves) - len(taken)}, "
          f"cut and taken back {len(taken)}, **answered as half a thought {len(halves)}** (target 0)")
    for kind in ("unfinished", "sounds-finished"):
        for pause in PAUSES:
            group = [r for r in paused if r["kind"] == kind and r["pause"] == pause]
            if group:
                print(f"  {kind:15s} pause {pause} s: {sum(r['cut'] for r in group)}/{len(group)} cut, "
                      f"{sum(1 for r in group if r['cut'] and not r.get('taken_back'))} answered as half")
    finished = [r for r in rows if r["pause"] is None and r["quiet"] is not None]
    if finished:
        quiet = [r["quiet"] for r in finished]
        print(f"Finished sentences: wait after the last word median {statistics.median(quiet):.2f} s, "
              f"max {max(quiet):.2f} s ({len(finished)} lines)")
    for r in halves:
        print(f"  half: {r['i']:02d} pause {r['pause']} heard {r['heard']!r}")


def summary(path: str | None) -> None:
    files = [Path(path)] if path else sorted((home() / "cache" / "voice-bench").glob("a2g-cutoff-*.jsonl"))
    for f in files:
        print(f"== {f.name}")
        summary_of([json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()])


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=("render", "run", "summary"))
    p.add_argument("file", nargs="?")
    p.add_argument("--model", default="large-v3-turbo")
    p.add_argument("--device", default="cuda")
    p.add_argument("--threads", type=int, default=0)
    p.add_argument("--only", choices=("unfinished", "sounds-finished", "finished"))
    p.add_argument("--out")
    args = p.parse_args()
    if args.action == "render":
        render()
    elif args.action == "run":
        run(args)
    else:
        summary(args.file)


if __name__ == "__main__":
    main()
