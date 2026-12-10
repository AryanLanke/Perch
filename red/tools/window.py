"""The `window` tool: close, minimise, maximise, restore, snap, show the desktop, switch to an app.

"Close this window", "close VS Code", "minimise Chrome", "snap this to the left", "switch to Spotify".
The window in front is used when no app is named. An app name is only a lookup key: the well-known
apps' exe names (red/tools/apps.py), the allowlist's programs, the exe's own name ("spotify" for
spotify.exe), or a word in a window's title. Nothing is launched and nothing runs a command.

Closing asks no question (the user's decision, 2026-11-20): it is the window's own close (WM_CLOSE,
red/window_control.py), so an app with unsaved work shows its own "Save changes?" and nothing is
lost. Perch never force-kills a program, and never closes the desktop, the taskbar or its own windows.
"""

from __future__ import annotations

import re
from typing import Callable

from .. import window_control as wc
from ..windows import Window
from .apps import _ALIASES, app_key
from .base import Tool, ToolError

ACTIONS = ("close", "minimize", "maximize", "restore", "snap_left", "snap_right", "show_desktop",
           "switch_to")
_DONE = {"close": "Closing", "minimize": "Minimised", "maximize": "Maximised", "restore": "Restored",
         "snap_left": "Snapped {} to the left", "snap_right": "Snapped {} to the right",
         "switch_to": "Switched to"}


def _allowlist_exes(name: str) -> set[str]:
    try:
        from ..allowlist import load_allowlist
        argv = load_allowlist().app(name)
    except Exception:  # noqa: BLE001 - a broken allowlist: the other ways still match
        return set()
    if not argv:
        return set()
    exe = re.split(r"[\\/]", argv[0])[-1].lower()
    return {exe if exe.endswith(".exe") else exe + ".exe"}


class AppWindows:
    """Which open windows belong to a spoken app name."""

    def __init__(self, allowlist: Callable[[str], set[str]] = _allowlist_exes):
        self._allowlist = allowlist

    def display(self, name: str) -> str:
        entry = _ALIASES.get(app_key(name))
        if entry:
            return entry[0]
        said = " ".join(name.split())
        return said.title() if said.islower() else said      # "notepad" -> "Notepad", "iTunes" stays

    def exes(self, name: str) -> set[str]:
        key = app_key(name)
        entry = _ALIASES.get(key)
        found = {e.lower() for e in entry[1]} if entry else set()
        found |= self._allowlist(name)
        squashed = key.replace(" ", "")
        if squashed:
            found.add(squashed + ".exe")                # "spotify" -> spotify.exe
        return found

    def match(self, name: str, windows: list[Window]) -> list[Window]:
        exes = self.exes(name)
        by_exe = [w for w in windows if w.exe.lower() in exes]
        if by_exe:
            return by_exe
        key = app_key(name)
        if len(key) < 3:
            return []
        word = re.compile(r"\b" + re.escape(key) + r"\b", re.I)
        return [w for w in windows if word.search(w.title)]  # "Untitled - Notepad"


def _ordinary(w: Window) -> bool:
    return w.cls not in wc.SHELL_CLASSES


class WindowTool(Tool):
    name = "window"
    description = ("Act on an open window: close it, minimize, maximize, restore, snap it to the left or "
                   "right half, show the desktop, or switch to an open app. With no app it's the window "
                   "in front. Closing is the window's own close, so the app asks about unsaved work.")
    args_schema = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": list(ACTIONS)},
            "app": {"type": "string", "maxLength": 60,
                    "description": "The app as said (\"VS Code\", \"Chrome\"); empty for the window in front."},
        },
        "required": ["action"],
        "additionalProperties": False,
    }

    def __init__(self, ops: Callable[[], wc.WindowOps] = wc.default_ops, apps: AppWindows | None = None):
        self._ops_factory = ops
        self._apps = apps or AppWindows()

    def run(self, action: str, app: str = "") -> str:
        if action not in ACTIONS:
            raise ToolError("I can close, minimise, maximise, restore or snap a window, show the desktop, "
                            "or switch to an app.")
        ops = self._ops_factory()
        if action == "show_desktop":
            ops.keys(wc.SHOW_DESKTOP)
            return "Here's the desktop."
        app = " ".join((app or "").split())
        if app.lower() in ("this", "it", "that", "the window", "this window", "window", "current"):
            app = ""
        targets, label = self._targets(ops, app)
        if action == "close":
            return self._close(ops, targets, label)
        top = targets[0]
        if action == "minimize":
            for w in targets:
                ops.show(w.hwnd, wc.SW_MINIMIZE)
        elif action == "maximize":
            ops.show(top.hwnd, wc.SW_MAXIMIZE)
            ops.front(top.hwnd)
        elif action == "restore":
            ops.show(top.hwnd, wc.SW_RESTORE)
            ops.front(top.hwnd)
        elif action == "switch_to":
            if not ops.front(top.hwnd):
                raise ToolError(f"I couldn't bring {label} to the front.")
        else:                                           # snap_left / snap_right
            if app and not ops.front(top.hwnd):
                raise ToolError(f"I couldn't bring {label} to the front to snap it.")
            ops.keys(wc.SNAP_LEFT if action == "snap_left" else wc.SNAP_RIGHT)
        done = _DONE[action]
        return (done.format(label) if "{}" in done else f"{done} {label}") + "."

    def _targets(self, ops: wc.WindowOps, app: str) -> tuple[list[Window], str]:
        if not app:
            front = ops.foreground()
            if front is None or not _ordinary(front):
                raise ToolError("There's no window in front to do that to.")
            return [front], "the window"
        found = [w for w in self._apps.match(app, ops.windows()) if _ordinary(w)]
        label = self._apps.display(app)
        if not found:
            raise ToolError(f"I don't see {label} open.")
        return found, label

    def _close(self, ops: wc.WindowOps, targets: list[Window], label: str) -> str:
        closed = sum(1 for w in targets if ops.close(w.hwnd))
        if not closed:
            raise ToolError(f"Windows didn't let me close {label}; it may be running as administrator.")
        if closed > 1:
            return f"Closing {label}'s {closed} windows."
        return f"Closing {label}."
