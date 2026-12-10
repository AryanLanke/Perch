"""Hands (docs/archive/plan-v1.md 1f, W7 step 4): type the user's own words into an app, and press a key from a closed
list. "Type continue in VS Code and press Enter."

- **type_into** (text, app, then): brings the app's open window to the front (or uses the one in front),
  waits until the user hasn't typed for 2 s (up to 30 s), checks that window is still in front, pastes the
  text through the clipboard (putting the old clipboard back), checks again, then presses the `then` key.
  It ends "Typed 'continue' in VS Code and pressed Enter."
- **press_keys** (keys, app): one key or combination from KEYS, nothing else.

Safety (the rules don't change):
- Perch types only the user's words, pasted, never run. The keys come only from KEYS (no win+r, no alt+f4).
- A terminal (Windows Terminal, PowerShell, cmd) runs what is typed when Enter is pressed, so typing or
  pressing a key there is destructive: read back first, every time (`destructive_for`).
- Never into the Run box, and never into Perch's own windows. A window that went away, or a different
  window in front, means nothing is typed anywhere.
"""

from __future__ import annotations

import time
from typing import Callable

from .. import window_control as wc
from ..windows import Window
from .base import Tool, ToolError
from .window import AppWindows

# The closed list of keys Perch may press (docs/archive/plan-v1.md 1f).
KEYS = ("enter", "tab", "esc", "up", "down", "left", "right", "pageup", "pagedown", "home", "end",
        *(f"f{n}" for n in range(1, 13)),
        "ctrl+s", "ctrl+z", "ctrl+y", "ctrl+a", "ctrl+c", "ctrl+v", "ctrl+f", "ctrl+t", "ctrl+w", "ctrl+tab",
        "alt+tab")
_SAID = {"enter": "Enter", "tab": "Tab", "esc": "Escape", "pageup": "Page Up", "pagedown": "Page Down",
         "home": "Home", "end": "End", "up": "the up arrow", "down": "the down arrow",
         "left": "the left arrow", "right": "the right arrow", "alt+tab": "Alt+Tab"}
TERMINALS = frozenset({"windowsterminal.exe", "wt.exe", "powershell.exe", "pwsh.exe", "cmd.exe",
                       "conhost.exe", "openconsole.exe", "wsl.exe", "bash.exe", "mintty.exe"})
QUIET_SECONDS = 2.0         # the user hasn't typed for this long
QUIET_WAIT = 30.0           # ... waited for at most this long
PASTE_SETTLE = 0.25


def key_name(key: str) -> str:
    return _SAID.get(key, key.upper() if key.startswith("f") and key[1:].isdigit() else key.title())


class Hands:
    """What the hands tools need from the desktop. The real one is Win32; tests pass a fake."""

    def __init__(self, ops: Callable[[], wc.WindowOps] = wc.default_ops,
                 idle_seconds: Callable[[], float | None] | None = None,
                 clipboard: tuple[Callable[[], str | None], Callable[[str], None]] | None = None,
                 press: Callable[[str], None] | None = None, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic):
        self._ops_factory = ops
        self._idle = idle_seconds or _idle_seconds
        self._clipboard = clipboard
        self._press = press
        self.sleep, self.clock = sleep, clock

    def ops(self) -> wc.WindowOps:
        return self._ops_factory()

    def get_clipboard(self) -> str | None:
        if self._clipboard is not None:
            return self._clipboard[0]()
        from .. import desk
        return desk.get_clipboard()

    def set_clipboard(self, text: str) -> None:
        if self._clipboard is not None:
            return self._clipboard[1](text)
        from .. import desk
        desk.set_clipboard(text)

    def press(self, combo: str) -> None:
        if combo not in KEYS:
            raise ToolError(f"I only press the usual keys, not {combo}.")
        if self._press is not None:
            return self._press(combo)
        from .. import desk
        desk.press(combo)

    def wait_for_quiet(self) -> None:
        """Never type while the user is typing: wait for QUIET_SECONDS with no input, at most QUIET_WAIT."""
        end = self.clock() + QUIET_WAIT
        while self.clock() < end:
            idle = self._idle()
            if idle is None or idle >= QUIET_SECONDS:
                return
            self.sleep(min(0.25, QUIET_SECONDS - idle))


def _idle_seconds() -> float | None:
    try:
        from ..greeter import idle_seconds
        return idle_seconds()
    except Exception:  # noqa: BLE001 - not on Windows: don't wait
        return None


def _run_box(w: Window) -> bool:
    return w.cls == "#32770" and w.title.strip().lower() == "run"


class _HandsTool(Tool):
    def __init__(self, hands: Hands | None = None, apps: AppWindows | None = None):
        self._hands = hands or Hands()
        self._apps = apps or AppWindows()

    def _target(self, app: str) -> tuple[Window, str]:
        ops = self._hands.ops()
        app = " ".join((app or "").split())
        if not app or app.lower() in ("this", "it", "here", "the window", "this window"):
            front = ops.foreground()
            if front is None or front.cls in wc.SHELL_CLASSES:
                raise ToolError("There's no window in front to type into.")
            return front, "the window in front"
        found = [w for w in self._apps.match(app, ops.windows()) if w.cls not in wc.SHELL_CLASSES]
        label = self._apps.display(app)
        if not found:
            raise ToolError(f"{label} isn't open. Say \"open {label}\" first, then ask me again.")
        return found[0], label

    def destructive_for(self, app: str = "", **_) -> bool:
        """A terminal runs what's typed: read it back first, every time."""
        try:
            target, _label = self._target(app)
        except ToolError:
            return False            # nothing to type into: run() will say so without a question
        return target.exe.lower() in TERMINALS

    def _in_front(self, target: Window) -> None:
        ops = self._hands.ops()
        if _run_box(target):
            raise ToolError("I don't type into the Run box.")
        front = ops.foreground()
        if front is None or front.hwnd != target.hwnd:
            if not ops.front(target.hwnd):
                raise ToolError("I couldn't bring that window to the front, so I didn't type anything.")
            front = ops.foreground()
        if front is None or front.hwnd != target.hwnd:
            raise ToolError("Another window is in front, so I didn't type anything.")


class TypeInto(_HandsTool):
    name = "type_into"
    description = ("Type the user's own words into an open app and optionally press a key after it: \"type "
                   "continue in VS Code and press Enter\". app empty = the window in front. Pasted, never run.")
    args_schema = {
        "type": "object",
        "properties": {
            "text": {"type": "string", "minLength": 1, "maxLength": 2000,
                     "description": "Exactly the words to type, as the user said them."},
            "app": {"type": "string", "maxLength": 60, "description": "The open app (\"VS Code\"); empty: the one in front."},
            "then": {"type": "string", "enum": list(KEYS), "description": "A key to press after typing, if asked."},
        },
        "required": ["text"],
        "additionalProperties": False,
    }

    def describe(self, text: str, app: str = "", then: str | None = None) -> str:
        _, label = self._target(app)
        after = f" and press {key_name(then)}" if then else ""
        return f"Type \"{text}\" into {label}{after}"

    def run(self, text: str, app: str = "", then: str | None = None) -> str:
        hands = self._hands
        target, label = self._target(app)
        hands.wait_for_quiet()
        self._in_front(target)
        old = None
        try:
            old = hands.get_clipboard()
        except Exception:  # noqa: BLE001 - nothing to put back
            old = None
        hands.set_clipboard(text)
        hands.press("ctrl+v")
        hands.sleep(PASTE_SETTLE)
        if old is not None:
            try:
                hands.set_clipboard(old)
            except Exception:  # noqa: BLE001
                pass
        quoted = text if len(text) <= 40 else text[:37] + "..."
        if then:
            self._in_front(target)          # checked again before Enter
            hands.press(then)
            return f"Typed '{quoted}' in {label} and pressed {key_name(then)}."
        return f"Typed '{quoted}' in {label}."


class PressKeys(_HandsTool):
    name = "press_keys"
    description = ("Press one key or shortcut from a fixed list in an open app (Enter, Tab, Escape, arrows, "
                   "F1-F12, Ctrl+S, Ctrl+Z, Alt+Tab...). app empty = the window in front.")
    args_schema = {
        "type": "object",
        "properties": {
            "keys": {"type": "string", "enum": list(KEYS)},
            "app": {"type": "string", "maxLength": 60},
        },
        "required": ["keys"],
        "additionalProperties": False,
    }

    def describe(self, keys: str, app: str = "") -> str:
        _, label = self._target(app)
        return f"Press {key_name(keys)} in {label}"

    def run(self, keys: str, app: str = "") -> str:
        target, label = self._target(app)
        self._hands.wait_for_quiet()
        self._in_front(target)
        self._hands.press(keys)
        return f"Pressed {key_name(keys)} in {label}."
