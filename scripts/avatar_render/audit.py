"""Audit a finished companion's frames for cut hands and for jumps (B-4).

    python scripts\\avatar_render\\audit.py red remy asha            report only
    python scripts\\avatar_render\\audit.py red remy asha --write    also flag the cut frames in frames.json

Cut: a frame whose opaque pixels, on a picture border that is not the screen's own edge in that frame
set (the bottom of `peek`, the bottom and outer side of a corner, the top of `top` ...), include skin
(a hand; hair and sleeves running off the picture are not counted). A frame is flagged `"cut": true`
and the window (red/avatar/window.py) never shows it: it shows the set's idle frame instead, and an idle
action that needs it doesn't start. A companion re-rendered with a wider crop (add.py) has none.

Jumps: how far the head mark moves between frames the window shows one after the other (the talking
frames, the blink, the wave, the carried frames), in pixels at the medium size.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image

# The picture borders that are the screen's own edge, per frame set (cut there on purpose).
SCREEN_EDGE = {"peek": {"bottom"}, "cornerR": {"bottom", "right"}, "cornerL": {"bottom", "left"},
               "top": {"top"}, "topR": {"top", "right"}, "topL": {"top", "left"}, "body": set()}
MEDIUM = 255            # px per metre of the medium size (red/avatar SIZES)
MIN_SKIN = 6            # skin pixels on a border before it counts as a cut hand
SKIN_DISTANCE = 42      # how far (RGB) from the companion's own skin a pixel may be
JUMP = 3.0              # px at the medium size: a head mark moving more than this between neighbours is a jump
# Frames the window shows one after the other.
NEIGHBOURS = [("idle", "idle_blink"), ("idle", "talk_1"), ("talk_1", "talk_2"), ("talk_2", "talk_3"),
              ("idle", "listen"), ("listen", "listen_blink"), ("idle", "think"), ("think", "think_blink"),
              ("idle", "happy"), ("happy", "happy_talk_1"), ("happy_talk_1", "happy_talk_2"),
              ("idle", "wave_1"), ("wave_1", "wave_2"), ("wave_2", "wave_3"), ("wave_3", "wave_2"),
              ("idle", "look_left"), ("idle", "look_right"), ("idle", "look_up"), ("idle", "yawn"),
              ("idle", "stretch"), ("idle", "sleepy"), ("idle", "sleep"), ("idle", "bored"), ("idle", "notice"),
              ("idle", "sad"), ("idle", "angry"), ("idle", "surprised"), ("idle", "shy"), ("idle", "laugh")]


def skin_colour(root: Path, frames: list[dict]) -> np.ndarray | None:
    """The companion's skin: the median colour round the head mark of the peek idle frame."""
    idle = next((f for f in frames if f["name"] == "peek_idle"), None)
    if idle is None or not idle["marks"].get("head"):
        return None
    hx, hy = (int(v) for v in idle["marks"]["head"])
    a = np.asarray(Image.open(root / "peek_idle.png").convert("RGBA"))[hy - 6: hy + 7, hx - 6: hx + 7]
    px = a[a[..., 3] > 200][:, :3].astype(float)
    return np.median(px, axis=0) if len(px) else None


def cut_hands(path: Path, allowed: set[str], skin: np.ndarray | None) -> dict[str, int]:
    """Skin pixels on each picture border that isn't the screen's own edge."""
    a = np.asarray(Image.open(path).convert("RGBA"))
    edges = {"top": a[0], "bottom": a[-1], "left": a[:, 0], "right": a[:, -1]}
    out = {}
    for side, strip in edges.items():
        if side in allowed:
            continue
        solid = strip[strip[:, 3] > 40]
        if not len(solid):
            continue
        if skin is None:
            hands = len(solid)
        else:
            hands = int((np.abs(solid[:, :3].astype(float) - skin).max(axis=1) < SKIN_DISTANCE).sum())
        if hands >= MIN_SKIN:
            out[side] = hands
    return out


def audit(root: Path, write: bool) -> dict:
    meta_path = root / "frames.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    ppm = float(meta["pxPerMetre"])
    skin = skin_colour(root, meta["sets"]["peek"]["frames"])
    report = {"cut": {}, "jumps": []}
    for set_name, allowed in SCREEN_EDGE.items():
        block = meta["sets"].get(set_name)
        if not block:
            continue
        for f in block["frames"]:
            bad = cut_hands(root / f"{f['name']}.png", allowed, skin)
            f.pop("cut", None)
            if bad:
                report["cut"][f["name"]] = bad
                f["cut"] = True
        if set_name == "body":
            continue
        marks = {f["name"].split("_", 1)[1]: f["marks"].get("head") for f in block["frames"]}
        for a, b in NEIGHBOURS:
            if marks.get(a) and marks.get(b):
                d = float(np.hypot(marks[a][0] - marks[b][0], marks[a][1] - marks[b][1])) / ppm * MEDIUM
                if d > JUMP:
                    report["jumps"].append((f"{set_name}: {a} -> {b}", round(d, 1)))
    if write:
        tmp = meta_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(meta, indent=1), encoding="utf-8")
        os.replace(tmp, meta_path)
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("companions", nargs="+")
    ap.add_argument("--write", action="store_true", help="flag the cut frames in frames.json")
    args = ap.parse_args()
    home = Path(os.environ.get("RED_HOME", r"D:\Perch"))
    for c in args.companions:
        folder = Path(c) if (Path(c) / "frames.json").is_file() else home / "models" / "companion" / c
        r = audit(folder, args.write)
        print(f"== {folder.name}: {len(r['cut'])} frames with a cut hand, {len(r['jumps'])} jumps over {JUMP} px")
        for name, bad in r["cut"].items():
            print("   cut", name, bad)
        for what, d in r["jumps"]:
            print("   jump", what, d, "px")
    sys.exit(0)


if __name__ == "__main__":
    main()
