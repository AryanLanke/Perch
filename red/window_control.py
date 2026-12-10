"""Windows' own window actions for the `window` tool: close, minimise, maximise, restore, front.

Everything here is a normal request to a window, the same as its title-bar buttons:
- close posts WM_CLOSE, exactly what the X button sends. The app decides; its own "Save changes?"
  still shows. Perch never terminates a process (no TerminateProcess, no taskkill).
- the keys are fixed combinations chosen here (Win+Left, Win+Right, Win+D), never by the model.

Reading the windows reuses `red.windows.Win32Desktop` (visible, titled, top-level, not Perch's own).
"""

from __future__ import annotations

from typing import Protocol

from .windows import Window

WM_CLOSE = 0x0010
SW_MAXIMIZE, SW_MINIMIZE, SW_RESTORE = 3, 6, 9

# The desktop and the taskbar: never closed or moved, whatever a title says.
SHELL_CLASSES = frozenset({"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"})

# The only key presses the window tool makes.
SNAP_LEFT, SNAP_RIGHT, SHOW_DESKTOP = "win+left", "win+right", "win+d"
KEYS = frozenset({SNAP_LEFT, SNAP_RIGHT, SHOW_DESKTOP})


class WindowOps(Protocol):
    def windows(self) -> list[Window]: ...          # topmost first
    def foreground(self) -> Window | None: ...
    def front(self, hwnd: int) -> bool: ...
    def close(self, hwnd: int) -> bool: ...         # WM_CLOSE, posted
    def show(self, hwnd: int, command: int) -> None: ...
    def keys(self, combo: str) -> None: ...         # one of KEYS


class Win32WindowOps:
    """The real thing (Windows only)."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes

        from .windows import Win32Desktop
        self._desk = Win32Desktop()
        self._user32 = u = ctypes.WinDLL("user32", use_last_error=True)
        u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u.PostMessageW.restype = wintypes.BOOL
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]

    def windows(self) -> list[Window]:
        return self._desk.windows()

    def foreground(self) -> Window | None:
        return self._desk.foreground()

    def front(self, hwnd: int) -> bool:
        return self._desk.front(hwnd)

    def close(self, hwnd: int) -> bool:
        # Fails for a window of an elevated app (Windows blocks messages to a higher integrity level).
        return bool(self._user32.PostMessageW(hwnd, WM_CLOSE, 0, 0))

    def show(self, hwnd: int, command: int) -> None:
        self._user32.ShowWindow(hwnd, command)

    def keys(self, combo: str) -> None:
        if combo not in KEYS:
            raise ValueError(f"not a window key: {combo!r}")
        from . import desk
        desk.press(combo)


def default_ops() -> WindowOps:
    return Win32WindowOps()
