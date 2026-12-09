"""Bring the window Milo just opened to the front.

Milo usually runs hidden, and Windows doesn't let a background process push
a window in front of what you're using (the "foreground lock"): a new Edge
window would only flash in the taskbar. So after open_app, open_folder,
open_url or play_online starts something, Milo waits up to about 5 seconds
for its top-level window and brings it to the front:

1. Snapshot the visible top-level windows before launching.
2. After launching, look for a new window from the same process, program or
   with the expected title. Browsers often open a tab in a window that's
   already there, so for a browser Milo fronts the window whose title shows
   the page (it has the site's name, like "YouTube"), or else one whose title
   changed after the launch. A browser window whose title never changed
   isn't showing the page, so it's never fronted.
3. Restore it if it's minimised, then SetForegroundWindow, with
   AttachThreadInput (and the Alt-key trick if that isn't enough) to get
   past the foreground lock.

Only signed system APIs (user32, kernel32, dwmapi) through ctypes. Windows
are only looked at and activated; nothing is closed, moved or typed into.
"""

from __future__ import annotations

import logging
import os
import sys
import time
from typing import Callable

from .windows_targets import (  # noqa: F401 - still read from here by the tests and other modules
    BROWSERS, Desktop, FrontOps, Target, Window, _PROG_IDS, _SECOND_LEVEL, _URL_CHOICE, _assoc_https_exe,
    _https_prog_ids, app_target, browser_target, default_browser_exe, folder_target, site_name
)
from .windows_watch import (  # noqa: F401 - still read from here by the tests and other modules
    CHANGED_AFTER_SECONDS, POLL_SECONDS, WAIT_SECONDS, Watcher, _NoWatch
)
from .windows_foreground import (  # noqa: F401 - still read from here by the tests and other modules
    BROWSER_COMPOSE_TITLE, BROWSER_MAIL, CALL_APP_TITLES, CALL_EXES, CALL_TITLE, DESKTOP_CLASSES, EDITOR_EXES,
    ForegroundApp, GAME_EXES, GAME_FOLDERS, KINDS, MAIL_COMPOSE_TITLE, MAIL_EXES, NOT_GAMES, SHELL_CLASSES,
    TERMINAL_EXES, classify, covers_monitor
)


log = logging.getLogger(__name__)


# A restored, background-throttled Chrome can come to the front before it has
# painted, which leaves a blank white page. These give the renderer a moment
# and then ask Windows to paint the window again.
REPAINT_SETTLE_SECONDS = 0.06
SW_SHOW = 5


def front_window(ops: FrontOps, hwnd: int, *, settle: float = REPAINT_SETTLE_SECONDS,
                 sleep: Callable[[float], None] = time.sleep) -> bool:
    """Bring a window to the front, waking it first if it was minimised or hidden.

    A window that was minimised (or hidden behind another virtual desktop) may
    be throttled by its program and never paint: YouTube then shows a blank
    page when Chrome comes back. So restore it, paint it once, front it, then
    paint it again after a short yield.
    """
    woken = False
    if not ops.is_visible(hwnd):
        ops.show(hwnd, SW_SHOW)
        woken = True
    if ops.is_iconic(hwnd):
        ops.show(hwnd, SW_RESTORE)
        woken = True
    if woken:
        ops.update(hwnd)                 # paint the client area before it's fronted
    fronted = _activate(ops, hwnd)
    if fronted and woken:
        if settle:
            sleep(settle)                # let the compositor catch up
        ops.redraw(hwnd)                 # RedrawWindow + DwmFlush: no blank page
    return fronted


def _activate(ops: FrontOps, hwnd: int) -> bool:
    """SetForegroundWindow past the foreground lock, with the Alt-key trick as the backup."""
    if ops.foreground() == hwnd:
        return True
    # Share input with the window that has the foreground now: then
    # Windows treats Milo's request like one from that window.
    me = ops.current_thread()
    foreground = ops.foreground()
    other = ops.thread_of(foreground) if foreground else 0
    attached = bool(other and other != me and ops.attach(me, other, True))
    try:
        ops.bring_to_top(hwnd)
        ops.set_foreground(hwnd)
    finally:
        if attached:
            ops.attach(me, other, False)
    if ops.foreground() == hwnd:
        return True
    # The Alt-key trick: while Alt is down, Windows lifts the lock. An
    # unassigned key in between stops the Alt release from opening a menu.
    ops.press_alt()
    try:
        ops.set_foreground(hwnd)
    finally:
        ops.release_alt()
    return ops.foreground() == hwnd


def watch(target: Target, desktop: Desktop | None = None):
    """Call before launching; pass the result to Tool.finish_later()."""
    if desktop is None:
        if sys.platform != "win32":
            return _NoWatch()
        try:
            desktop = Win32Desktop()
        except Exception:  # noqa: BLE001 - only polish; the launch still happens
            log.exception("Can't read the desktop's windows")
            return _NoWatch()
    try:
        return Watcher(target, desktop)
    except Exception:  # noqa: BLE001
        log.exception("Can't read the desktop's windows")
        return _NoWatch()


# --------------------------------------------------------------------------
# The real desktop (Windows only)
# --------------------------------------------------------------------------

SW_RESTORE = 9
GW_OWNER = 4
DWMWA_CLOAKED = 14
DWMWA_EXTENDED_FRAME_BOUNDS = 9
DESKTOP_SWITCHDESKTOP = 0x0100
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
VK_MENU = 0x12
VK_UNASSIGNED = 0x88       # a key nothing uses: stops the Alt tap from opening a menu
KEYEVENTF_KEYUP = 0x0002
MONITOR_DEFAULTTONEAREST = 2


class Win32Desktop:
    def __init__(self):
        import ctypes
        from ctypes import wintypes

        self._ct, self._wt = ctypes, wintypes
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        try:
            self.dwmapi = ctypes.WinDLL("dwmapi")
        except OSError:
            self.dwmapi = None
        u, k = self.user32, self.kernel32
        self._enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        u.EnumWindows.argtypes = [self._enum_proc, wintypes.LPARAM]
        u.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.IsWindowVisible.argtypes = [wintypes.HWND]
        u.IsIconic.argtypes = [wintypes.HWND]
        u.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        u.GetWindow.restype = wintypes.HWND
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u.GetWindowThreadProcessId.restype = wintypes.DWORD
        u.GetForegroundWindow.restype = wintypes.HWND
        u.SetForegroundWindow.argtypes = [wintypes.HWND]
        u.BringWindowToTop.argtypes = [wintypes.HWND]
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.UpdateWindow.argtypes = [wintypes.HWND]
        u.UpdateWindow.restype = wintypes.BOOL
        u.RedrawWindow.argtypes = [wintypes.HWND, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]
        u.RedrawWindow.restype = wintypes.BOOL
        u.InvalidateRect.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.BOOL]
        u.InvalidateRect.restype = wintypes.BOOL
        u.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
        u.IsZoomed.argtypes = [wintypes.HWND]
        u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        u.OpenInputDesktop.restype = wintypes.HANDLE
        u.SwitchDesktop.argtypes = [wintypes.HANDLE]
        u.CloseDesktop.argtypes = [wintypes.HANDLE]
        u.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_void_p]
        u.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        u.MonitorFromWindow.restype = wintypes.HANDLE
        u.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
        u.GetMonitorInfoW.restype = wintypes.BOOL
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.OpenProcess.restype = wintypes.HANDLE
        k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                 ctypes.POINTER(wintypes.DWORD)]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        self._exe_cache: dict[int, str] = {}
        self._own_pid = os.getpid()

    def _exe(self, pid: int) -> str:
        return os.path.basename(self.exe_path(pid))

    def exe_path(self, pid: int) -> str:
        """The program's full path, lower case ('' if Windows won't say)."""
        if pid in self._exe_cache:
            return self._exe_cache[pid]
        path = ""
        handle = self.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if handle:
            try:
                buf = self._ct.create_unicode_buffer(1024)
                size = self._wt.DWORD(len(buf))
                if self.kernel32.QueryFullProcessImageNameW(handle, 0, buf, self._ct.byref(size)):
                    path = buf.value.lower()
            finally:
                self.kernel32.CloseHandle(handle)
        self._exe_cache[pid] = path
        return path

    def monitor_rect(self, hwnd) -> tuple[int, int, int, int] | None:
        """The whole monitor the window is on (physical pixels), taskbar included."""
        ct, wt = self._ct, self._wt

        class MONITORINFO(ct.Structure):
            _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT),
                        ("dwFlags", wt.DWORD)]
        info = MONITORINFO()
        info.cbSize = ct.sizeof(MONITORINFO)
        monitor = self.user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        if not monitor or not self.user32.GetMonitorInfoW(monitor, ct.addressof(info)):
            return None
        m = info.rcMonitor
        return (m.left, m.top, m.right, m.bottom)

    def is_full_screen(self, hwnd) -> bool:
        """The window covers its whole monitor. GetWindowRect, not DWM's frame: DWM's is always in
        physical pixels, while this and the monitor's rectangle share the process's DPI view."""
        r = self._wt.RECT()
        if not self.user32.GetWindowRect(hwnd, self._ct.byref(r)):
            return False
        return covers_monitor((r.left, r.top, r.right, r.bottom), self.monitor_rect(hwnd))

    def _cloaked(self, hwnd) -> bool:
        """Hidden by the system (a suspended Store app, another virtual desktop)."""
        if self.dwmapi is None:
            return False
        value = self._ct.c_int(0)
        res = self.dwmapi.DwmGetWindowAttribute(self._wt.HWND(hwnd), DWMWA_CLOAKED,
                                                self._ct.byref(value), self._ct.sizeof(value))
        return res == 0 and value.value != 0

    def rect(self, hwnd) -> tuple[int, int, int, int] | None:
        """The visible frame of a window (physical pixels): DWM's bounds, else GetWindowRect."""
        r = self._wt.RECT()
        if self.dwmapi is not None:
            res = self.dwmapi.DwmGetWindowAttribute(self._wt.HWND(hwnd), DWMWA_EXTENDED_FRAME_BOUNDS,
                                                    self._ct.byref(r), self._ct.sizeof(r))
            if res == 0 and r.right > r.left:
                return (r.left, r.top, r.right, r.bottom)
        if self.user32.GetWindowRect(hwnd, self._ct.byref(r)):
            return (r.left, r.top, r.right, r.bottom)
        return None

    def class_name(self, hwnd) -> str:
        buf = self._ct.create_unicode_buffer(128)
        self.user32.GetClassNameW(hwnd, buf, 128)
        return buf.value

    def _window(self, hwnd, title: str, pid: int) -> Window:
        u = self.user32
        return Window(int(hwnd), pid, self._exe(pid), title, self.rect(hwnd), bool(u.IsIconic(hwnd)),
                      bool(u.IsZoomed(hwnd)), self.class_name(hwnd))

    def windows(self) -> list[Window]:
        u = self.user32
        found: list[Window] = []

        def visit(hwnd, _):
            if not u.IsWindowVisible(hwnd) or u.GetWindow(hwnd, GW_OWNER):
                return True
            length = u.GetWindowTextLengthW(hwnd)
            if length <= 0 or self._cloaked(hwnd):
                return True
            buf = self._ct.create_unicode_buffer(length + 1)
            u.GetWindowTextW(hwnd, buf, length + 1)
            pid = self._wt.DWORD(0)
            u.GetWindowThreadProcessId(hwnd, self._ct.byref(pid))
            if pid.value != self._own_pid:          # never Milo's own glow
                found.append(self._window(hwnd, buf.value, pid.value))
            return True

        u.EnumWindows(self._enum_proc(visit), 0)   # topmost first
        return found

    def foreground(self) -> Window | None:
        """The window in front (with its frame), or None. Milo's own windows count as nothing."""
        u = self.user32
        hwnd = u.GetForegroundWindow()
        if not hwnd:
            return None
        pid = self._wt.DWORD(0)
        u.GetWindowThreadProcessId(hwnd, self._ct.byref(pid))
        if pid.value == self._own_pid:
            return None
        length = max(0, u.GetWindowTextLengthW(hwnd))
        buf = self._ct.create_unicode_buffer(length + 1)
        u.GetWindowTextW(hwnd, buf, length + 1)
        return self._window(hwnd, buf.value, pid.value)

    def front(self, hwnd: int) -> bool:
        return front_window(_Win32Front(self), hwnd)

    def screen_locked(self) -> bool:
        """True while the lock screen is up: the input desktop can't be switched to from here."""
        u = self.user32
        desk = u.OpenInputDesktop(0, False, DESKTOP_SWITCHDESKTOP)
        if not desk:
            return True
        try:
            return not u.SwitchDesktop(desk)
        finally:
            u.CloseDesktop(desk)


def foreground_app(desktop=None, mic_busy: Callable[[], bool] | None = None) -> ForegroundApp:
    """What's in front right now (ForegroundApp). Never raises: unknown is ForegroundApp("none").

    `desktop` is a Win32Desktop (the shared one by default) or a fake with foreground(), and optionally
    is_full_screen(hwnd) and exe_path(pid). `mic_busy` tells whether another app has the microphone."""
    try:
        desk = desktop if desktop is not None else win32()
        if desk is None:
            return ForegroundApp("none")
        w = desk.foreground()
        if w is None:
            return ForegroundApp("none")
        covers = bool(desk.is_full_screen(w.hwnd)) if hasattr(desk, "is_full_screen") else False
        path = desk.exe_path(w.pid) if hasattr(desk, "exe_path") else ""
        busy = False
        if mic_busy is not None and w.exe.lower() in CALL_EXES:
            try:
                busy = bool(mic_busy())
            except Exception:  # noqa: BLE001 - unknown means not in a call
                busy = False
        return classify(w, covers=covers, path=path, mic_busy=busy)
    except Exception:  # noqa: BLE001 - not Windows, or a call failed: unknown
        log.debug("Couldn't tell what's in front", exc_info=True)
        return ForegroundApp("none")


_desktop: Win32Desktop | None = None


def win32() -> Win32Desktop | None:
    """One shared Win32Desktop, or None off Windows (or if user32 can't be loaded)."""
    global _desktop
    if _desktop is None and sys.platform == "win32":
        try:
            _desktop = Win32Desktop()
        except Exception:  # noqa: BLE001
            log.exception("Can't read the desktop's windows")
    return _desktop


class _Win32Front:
    """Win32Desktop's plain Win32 calls, for front_window()."""

    REDRAW_FLAGS = 0x0001 | 0x0004 | 0x0080 | 0x0100   # INVALIDATE | ERASE | ALLCHILDREN | UPDATENOW

    def __init__(self, desktop: Win32Desktop):
        self._u = desktop.user32
        self._k = desktop.kernel32
        self._dwm = desktop.dwmapi

    def is_visible(self, hwnd: int) -> bool:
        return bool(self._u.IsWindowVisible(hwnd))

    def is_iconic(self, hwnd: int) -> bool:
        return bool(self._u.IsIconic(hwnd))

    def show(self, hwnd: int, command: int) -> None:
        self._u.ShowWindow(hwnd, command)

    def update(self, hwnd: int) -> None:
        self._u.UpdateWindow(hwnd)

    def redraw(self, hwnd: int) -> None:
        if not self._u.RedrawWindow(hwnd, None, None, self.REDRAW_FLAGS):
            self._u.InvalidateRect(hwnd, None, True)
            self._u.UpdateWindow(hwnd)
        flush = getattr(self._dwm, "DwmFlush", None) if self._dwm is not None else None
        if flush is not None:
            flush()                       # wait until the compositor has the new frame

    def foreground(self) -> int:
        return int(self._u.GetForegroundWindow() or 0)

    def thread_of(self, hwnd: int) -> int:
        if not hwnd:
            return 0
        return int(self._u.GetWindowThreadProcessId(hwnd, None))

    def current_thread(self) -> int:
        return int(self._k.GetCurrentThreadId())

    def attach(self, mine: int, other: int, on: bool) -> bool:
        return bool(self._u.AttachThreadInput(mine, other, on))

    def bring_to_top(self, hwnd: int) -> None:
        self._u.BringWindowToTop(hwnd)

    def set_foreground(self, hwnd: int) -> None:
        self._u.SetForegroundWindow(hwnd)

    def press_alt(self) -> None:
        u = self._u
        u.keybd_event(VK_MENU, 0, 0, None)
        u.keybd_event(VK_UNASSIGNED, 0, 0, None)
        u.keybd_event(VK_UNASSIGNED, 0, KEYEVENTF_KEYUP, None)

    def release_alt(self) -> None:
        self._u.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, None)