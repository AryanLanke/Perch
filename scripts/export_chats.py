"""Red's own conversations as chat JSONL, for a LoRA run (never uploaded by this script).

    python scripts\\export_chats.py --home %RED_HOME% --out training\\data\\red-chats.jsonl
    python scripts\\export_chats.py --companion remy --out remy-chats.jsonl

Reads `logs/commands.jsonl` (what you said, what Red said back) and every
`cache/sim/*/results.jsonl` turn, drops stock assistant lines ("I'm here to help you!") and
duplicates, and writes one line per turn:

    {"messages": [{"role": "system", ...}, {"role": "user", ...}, {"role": "assistant", ...}]}

The system prompt is the one Red really uses: `CHAT_SYSTEM` plus the companion's persona, so the
fine-tune learns the voice it will be asked for at run time. It knows nothing about your memory:
facts and profile are not in it. Everything stays in the file you name; check it for private lines
before you upload it anywhere (a private Kaggle dataset or HF repo, never a public one).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

STOCK = (
    "i'm here to help", "i am here to help", "how can i assist", "what can i do for you",
    "how may i help", "is there anything else", "let me know if you need", "what can i assist you with",
)


def clean(text: object) -> str:
    return " ".join(str(text or "").split()).strip()


def useful(user: str, reply: str) -> bool:
    """A turn worth learning from: both sides said something, and Red didn't answer like a help desk."""
    if len(user) < 2 or len(reply) < 2:
        return False
    low = reply.lower()
    return not any(line in low for line in STOCK)


def from_commands(path: Path) -> list[tuple[str, str]]:
    turns = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return turns
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        user = clean(row.get("command"))
        args = row.get("args") if isinstance(row.get("args"), dict) else {}
        reply = clean(row.get("result") or args.get("reply"))
        if useful(user, reply):
            turns.append((user, reply))
    return turns


def from_sims(paths: list[Path]) -> list[tuple[str, str]]:
    turns = []
    for path in paths:
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            for turn in row.get("turns") or []:
                if not isinstance(turn, dict):
                    continue
                user = clean(turn.get("meant") or turn.get("heard"))
                reply = clean(turn.get("reply"))
                if useful(user, reply):
                    turns.append((user, reply))
    return turns


def system_prompt(companion_id: str) -> str:
    from red.chat import CHAT_SYSTEM, with_persona
    from red import companions

    return with_persona(CHAT_SYSTEM, companions.load(companion_id))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Red's chats as chat JSONL for a LoRA run.")
    parser.add_argument("--home", default=os.environ.get("RED_HOME", ""), help="RED_HOME (default: the env var)")
    parser.add_argument("--companion", default="red", help="whose persona goes in the system prompt (default: red)")
    parser.add_argument("--out", default=str(Path("training") / "data" / "red-chats.jsonl"))
    args = parser.parse_args(argv)
    home = Path(args.home) if args.home else None
    if home is None or not home.is_dir():
        print("error: --home (or RED_HOME) must be Red's home folder", file=sys.stderr)
        return 2

    turns = from_commands(home / "logs" / "commands.jsonl")
    errors = 0
    sims = sorted((home / "cache" / "sim").glob("*/results.jsonl"))
    turns += from_sims(sims)

    seen, unique = set(), []
    for user, reply in turns:
        key = (user.casefold(), reply.casefold())
        if key not in seen:
            seen.add(key)
            unique.append((user, reply))
    if not unique:
        print("error: no usable turns; run Red for a while first", file=sys.stderr)
        return 1

    system = system_prompt(args.companion)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for user, reply in unique:
            record = {"messages": [{"role": "system", "content": system},
                                   {"role": "user", "content": user},
                                   {"role": "assistant", "content": reply}]}
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(f"{len(turns)} turns, {len(unique)} after dropping stock replies and duplicates, "
          f"from {len(sims)} sim runs")
    print(f"wrote {out} ({out.stat().st_size / 1024:.0f} KB)")
    print("read it before uploading: your own words are in it. Use a private Kaggle dataset.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
