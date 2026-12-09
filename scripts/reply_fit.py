"""Do the replies fit what was said? The A2f exit check on the real model (docs/archive/plan-v1.md A2f).

    python scripts\\reply_fit.py                         (the hidden Red's Ollama; never starts another)
    python scripts\\reply_fit.py --extra 10 --json D:\\RED\\cache\\reply-fit\\before.json

Plays the night's real lines (tests/replay/2026-11-15.toml) and `--extra` more talk lines from the replay,
each in a fresh world through the real turn loop (`VoiceApp._exchange`, the one call when it is on),
the companions taking turns (Red, Remy, Asha), and counts:

- replies to a short remark (8 words or fewer, red/replyfit.py `short_remark`): mean sentences, and how
  many have more than two;
- stock lines, words copied from the system prompt (6+ in a row), invented references ("the X you
  mentioned"), lectures ("you don't need X, you need Y"): each must be 0;
- the song lines: did play_online run, with the companion's own pick (no vague words searched)?
- the first word, median.

Heavy (the real model): run it through scripts/heavy.py.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from red import replay  # noqa: E402
from red import replyfit as fit  # noqa: E402
from red.sim import rules  # noqa: E402
from red.sim.harness import SimWorld  # noqa: E402
from red.sim.ollama import client as red_client  # noqa: E402

NIGHT = "2026-11-15"
NAME_QUESTION = "By the way, what should I call you?"
TEXT = ("stock", "parroted", "invented_reference", "lecture", "too_long_for_remark", "invented_life", "laughter")


def pick_lines(extra: int, seed: int) -> list[replay.Line]:
    lines = replay.load()
    night = [l for l in lines if l.source == NIGHT and l.kind in ("talk", "tool")]
    rest = [l for l in lines if l.source != NIGHT and l.kind == "talk"]
    random.Random(seed).shuffle(rest)
    return night + rest[:extra]


def play(line: replay.Line, companion: str, llm, real_home: Path | None) -> dict:
    with SimWorld(llm, real_home=real_home, confirm="no", companion=companion) as world:
        if line.after:
            world.say(line.after)
        turn = world.say(line.said, follow_up=bool(line.after))
        prompt = world.system_prompt()
    expect = replay.expectation(line)
    # Every fresh world asks the name once ("By the way, what should I call you?"): a real Red asks it once
    # ever, so it isn't counted in the reply's length.
    own = (turn.reply or "").replace(NAME_QUESTION, "").strip()
    history = [("you", line.after)] if line.after else []        # what the user said before this line (rules.grade)
    failures = [f for f in rules.grade(turn, expect, prompt=prompt, history=history) if f.code != "slow"]
    if fit.lecture(own):                                          # the lecture check lives in replyfit, not rules
        failures.append(rules.Failure("lecture", "tells them what they really need"))
    return {"said": line.said, "after": line.after, "want": line.want, "companion": companion,
            "short": fit.short_remark(line.said), "reply": turn.reply, "tool": turn.tool, "args": turn.args,
            "via": turn.via, "sentences": fit.sentence_count(own), "first_word": round(turn.first_word, 3),
            "failures": [str(f) for f in failures]}


def summary(rows: list[dict]) -> dict:
    talk = [r for r in rows if r["tool"] == "none" and r["reply"]]
    short = [r for r in talk if r["short"]]
    songs = [r for r in rows if "play_online" in r["want"]]

    def count(code: str) -> int:
        return sum(1 for r in rows for f in r["failures"] if f.split(":", 1)[0] == code)
    out = {
        "lines": len(rows),
        "short_replies": len(short),
        "short_mean_sentences": round(statistics.mean(r["sentences"] for r in short), 2) if short else None,
        "short_over_two": sum(1 for r in short if r["sentences"] > fit.SHORT_SENTENCES),
        "talk_mean_sentences": round(statistics.mean(r["sentences"] for r in talk), 2) if talk else None,
        "songs_played": f"{sum(1 for r in songs if r['tool'] == 'play_online')}/{len(songs)}",
        "wrong_tool": sum(1 for r in rows if any(f.split(':', 1)[0] in replay.CORRECT_CODES for f in r["failures"])),
        "first_word_median": round(statistics.median(r["first_word"] for r in rows), 2) if rows else None,
    }
    for code in TEXT:
        out[code] = count(code)
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--port", type=int, default=None)
    p.add_argument("--extra", type=int, default=10, help="talk lines from the rest of the replay")
    p.add_argument("--companions", default="red,remy,asha")
    p.add_argument("--seed", type=int, default=3)
    p.add_argument("--json", default=None)
    p.add_argument("--real-home", default=None)
    a = p.parse_args(argv)
    llm = red_client(a.port)
    cids = [c.strip() for c in a.companions.split(",") if c.strip()]
    rows = []
    for i, line in enumerate(pick_lines(a.extra, a.seed)):
        row = play(line, cids[i % len(cids)], llm, Path(a.real_home) if a.real_home else None)
        rows.append(row)
        mark = "  " if not row["failures"] else "XX"
        print(f"{mark} [{row['companion']:<4}] {row['said'][:46]:<46} -> {row['tool']:<12} "
              f"{row['sentences']}s {row['reply'][:110]!r}", flush=True)
        for f in row["failures"]:
            print(f"        {f}", flush=True)
    s = summary(rows)
    print(json.dumps(s, indent=1))
    if a.json:
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.json).write_text(json.dumps({"summary": s, "rows": rows}, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
