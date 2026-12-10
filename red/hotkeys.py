"""Hotkey text in pynput's form, with nothing heavy imported.

The hotkey watcher (`python -m red hotkey`, red/background.py) runs all day next to Perch and needs only
this. Taking it from red/listener.py pulled in numpy and the audio stack (docs/archive/plan-v1.md A2c step 5).
"""

from __future__ import annotations

_MODIFIERS = {"ctrl", "control", "alt", "shift", "cmd", "win", "super", "alt_gr"}
_ALIASES = {"control": "ctrl", "win": "cmd", "super": "cmd", "windows": "cmd", "escape": "esc",
            "return": "enter", "del": "delete"}


def normalize_hotkey(text: str) -> str:
    """'Ctrl+Alt+R' or '<ctrl>+<alt>+r' -> pynput's '<ctrl>+<alt>+r'."""
    parts = [p.strip().strip("<>").lower() for p in text.split("+")]
    if not parts or any(not p for p in parts):
        raise ValueError(f"Invalid hotkey {text!r}; use something like Ctrl+Alt+R")
    out = []
    for p in parts:
        p = _ALIASES.get(p, p)
        out.append(p if len(p) == 1 else f"<{p}>")
    if len(out) < 2 or not all(o.strip("<>") in _MODIFIERS for o in out[:-1]):
        raise ValueError(f"Invalid hotkey {text!r}; use one or more modifiers and a key, like Ctrl+Alt+R")
    return "+".join(out)
