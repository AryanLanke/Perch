"""Red's own voice out of the wake check, measured in software (A2e2, docs/archive/plan-v1.md A2e step 5).

    python scripts/echo_check.py                 (light: the VAD only; counts clips that would go to Whisper)
    python scripts/echo_check.py --whisper       (heavier: base.en on 4 threads, counts real wakes)

No speakers and no microphone: Red's replies are the bench's Kokoro sentences (RED_HOME\\cache\\voice-bench),
played sentence by sentence with Red's pauses between them through a PlaybackTap, and the microphone is
that playback through a simulated room (the sound card's delay, reverb, a speaker's soft clipping, mic
hiss) at the level Red's voice reached the user's mic (peak 0.05-0.07, red.log). The user's own "Hey Red"
takes (RED_HOME\\cache\\wake-corpus, at their recorded level) are laid over it: in the middle of a sentence
and in the pause after one. The real HeyRedDetector (Silero VAD) runs on it twice, without and with
the echo check, on a clock that follows the samples.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from voice_bench import bench_dir, home  # noqa: E402

SR = 16_000
FRAME = 1280                          # what the wake word's microphone hands over (80 ms)
GAP = 0.35                            # Red's pause between two sentences of one reply
ROOMS = [                             # (sound card + room delay s, reverb RT60 s, Red's echo peak at the mic)
    (0.08, 0.25, 0.05), (0.15, 0.4, 0.07), (0.25, 0.6, 0.06), (0.12, 0.5, 0.10),
]


VERDICTS: list = []                 # (the user's voice in the clip, the echo check's Verdict)
HEARD: list = []                    # without the check: (the user's voice in it, Verdict, woke, text)


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class _Silent:
    def play(self, audio, samplerate):
        pass

    def wait(self):
        pass

    def stop(self):
        pass


def room_ir(rt60: float, rng) -> np.ndarray:
    n = int(rt60 * SR)
    t = np.arange(n) / SR
    tail = rng.standard_normal(n) * np.exp(-6.9 * t / rt60) * 0.35
    tail[0] = 1.0                                   # the direct sound
    return (tail / np.sqrt(np.sum(tail ** 2))).astype(np.float32)


def sentences() -> list[np.ndarray]:
    from red.wake_corpus import read_wav
    items = json.loads((bench_dir() / "items.json").read_text(encoding="utf-8"))
    return [read_wav(bench_dir() / f"{i:02d}.wav") for i in range(len(items))]


def user_takes() -> list[tuple[str, np.ndarray]]:
    from red.wake_corpus import read_wav
    corpus = home() / "cache" / "wake-corpus"
    return [(p.name, read_wav(p)) for p in sorted(corpus.glob("hey-red-*.wav"))]


def trim(audio: np.ndarray) -> np.ndarray:
    """The speech of a clip without its leading and trailing quiet."""
    loud = np.flatnonzero(np.abs(audio) > 0.1 * (np.abs(audio).max() or 1.0))
    return audio[loud[0]:loud[-1] + 1] if loud.size else audio


def scene(parts: list[np.ndarray], room, rng, user: np.ndarray | None = None, where: str = ""):
    """(mic, playback schedule [(start s, sentence)], the user's span (s) or None)."""
    delay, rt60, echo_peak = room
    lead = 1.0
    t = lead
    schedule = []
    for p in parts:
        p = trim(p)
        schedule.append((t, p))
        t += p.size / SR + GAP
    total = int((t + 1.5) * SR)
    far = np.zeros(total, np.float32)
    for start, p in schedule:
        i = int(start * SR)
        far[i:i + p.size] += p
    echo = np.convolve(np.tanh(2.0 * far) / 2.0, room_ir(rt60, rng))[:total]
    shift = int(delay * SR)
    echo = np.concatenate([np.zeros(shift, np.float32), echo[:total - shift]])
    echo *= echo_peak / (float(np.abs(echo).max()) or 1.0)
    mic = echo + rng.normal(0, 0.0015, total).astype(np.float32)
    span = None
    if user is not None:
        u = trim(user)
        first_start, first = schedule[0]
        if where == "over":                       # the middle of the first sentence
            at = first_start + delay + 0.4 * first.size / SR
        else:                                     # the pause after it, as Red's voice dies away
            at = first_start + delay + first.size / SR + 0.12
        i = int(at * SR)
        mic[i:i + u.size] += u[:max(0, total - i)]
        span = (at, at + u.size / SR)
    return mic.astype(np.float32), schedule, span


def run_detector(mic, schedule, span, check: bool, transcribe, echo):
    from red.echo import PlaybackTap
    from red.wakeword import HeyRedDetector, StreamingVAD

    clock = Clock()
    tap = PlaybackTap(_Silent(), clock)
    calls = []

    last = {}

    def hear(clip):
        from red.wakeword import match_wake
        calls.append(clock.t)
        text = transcribe(clip)
        if "verdict" in last:
            HEARD.append((last.pop("user"), last.pop("verdict"), match_wake(text)[0] > 0, text))
        return text

    det = HeyRedDetector(StreamingVAD(), hear, clock=clock)
    echo.tap = tap                         # one check per PC (room): what it learned carries over

    def judged(chunks, ago=0.0):
        v = echo(chunks, ago)
        end = clock.t - ago
        start = end - len(chunks) * 512 / SR
        user = span is not None and start < span[1] and end > span[0]
        if check:
            VERDICTS.append((user, v))
            return v
        last.update(user=user, verdict=v)       # without the check: what it would have said
        return dataclasses.replace(v, own=False)
    det.own_voice = judged
    pending = list(schedule)
    woke_user = woke_red = 0
    for i in range(0, mic.size - FRAME, FRAME):
        clock.t = (i + FRAME) / SR
        while pending and pending[0][0] <= clock.t:
            start, part = pending.pop(0)
            now, clock.t = clock.t, start          # play() runs as the sentence starts, as in Red
            tap.play(part, SR)
            clock.t = now
        before = len(calls)
        score = det.score(mic[i:i + FRAME])
        if score > 0:
            near_user = span is not None and span[0] - 0.5 <= clock.t <= span[1] + 1.5
            woke_user += near_user
            woke_red += not near_user
    user_calls = sum(1 for t in calls if span is not None and span[0] <= t <= span[1] + 1.5)
    return {"calls": len(calls), "user_calls": user_calls, "red_calls": len(calls) - user_calls,
            "woke_user": woke_user, "woke_red": woke_red, "skips": det.own_voice_skips}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--whisper", action="store_true", help="real base.en (counts real wakes)")
    p.add_argument("--limit", type=int, default=0, help="only this many user takes")
    p.add_argument("--verdicts", action="store_true", help="print every clip's echo numbers")
    args = p.parse_args()
    rng = np.random.default_rng(5)
    if args.whisper:
        from red.wakeword import make_wake_transcriber
        w = make_wake_transcriber(home() / "models" / "wakeword")
        w.load()
        transcribe = w.transcribe
    else:
        transcribe = lambda clip: ""            # noqa: E731
    said = sentences()
    takes = user_takes()[: args.limit or None]
    print(f"user takes: {len(takes)}, peak median {np.median([np.abs(a).max() for _, a in takes]):.3f}")
    totals = {}
    from red.echo import EchoCheck, PlaybackTap
    checks = {(room, check): EchoCheck(PlaybackTap(_Silent())) for room in ROOMS for check in (False, True)}

    def add(key, r):
        acc = totals.setdefault(key, {})
        for k, v in r.items():
            acc[k] = acc.get(k, 0) + v
        acc["scenes"] = acc.get("scenes", 0) + 1

    # Red talking on its own: replies of 3 sentences, in every room.
    for room in ROOMS:
        for j in range(0, len(said) - 2, 3):
            mic, sched, _ = scene(said[j:j + 3], room, rng)
            for check in (False, True):
                add(("echo only", check), run_detector(mic, sched, None, check, transcribe, checks[room, check]))
    # The user's "Hey Red" over Red, and in Red's pause.
    for k, (name, take) in enumerate(takes):
        room = ROOMS[k % len(ROOMS)]
        parts = [said[(3 * k) % len(said)], said[(3 * k + 1) % len(said)]]
        for where in ("over", "pause"):
            mic, sched, span = scene(parts, room, rng, take, where)
            for check in (False, True):
                add((f"user {where}", check), run_detector(mic, sched, span, check, transcribe,
                                                           checks[room, check]))
    if args.verdicts:
        for user, v in sorted(VERDICTS, key=lambda x: (x[0], x[1].match)):
            print(f"   {'USER' if user else 'red '} own={v.own!s:5} match {v.match:.2f} left {v.left_over:.2f} "
                  f"playing {v.playing:.2f} delay {v.delay*1000:.0f}")
    if args.whisper:
        print("clips that woke Red, without the check (what the check would have said):")
        for user, v, woke, text in HEARD:
            if woke:
                print(f"   {'user' if user else 'RED '} own={v.own!s:5} {v} heard {text!r}")
        out = home() / "cache" / "voice-bench" / "a2e2-echo-heard.jsonl"
        with out.open("w", encoding="utf-8") as f:
            for user, v, woke, text in HEARD:
                f.write(json.dumps({"user": user, "woke": woke, "text": text, **dataclasses.asdict(v)}) + "\n")
    for (room, check), c in checks.items():
        if check:
            got = c.learned
            print(f"room {room}: learned " + (f"delay {got[0] * 1000:.0f} ms, gain {got[1]:.3f}" if got else "nothing"))
    for (what, check), acc in sorted(totals.items()):
        print(f"{what:12s} {'with' if check else 'without':7s} the check: {acc['scenes']} scenes, "
              f"to Whisper: Red's voice {acc['red_calls']}, the user's {acc['user_calls']}; "
              f"skipped as Red's voice {acc['skips']}"
              + (f"; woke on the user {acc['woke_user']}, on Red {acc['woke_red']}" if args.whisper else ""))


if __name__ == "__main__":
    main()
