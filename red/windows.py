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
from dataclasses import dataclass, field
from typing import Callable, Protocol

log = logging.getLogger(__name__)

WAIT_SECONDS = 5.0
POLL_SECONDS = 0.1
# A browser window whose title changed but doesn't name the site yet is
# fronted after this long (some pages never put the site's name in the title).
CHANGED_AFTER_SECONDS = 2.5

BROWSERS = frozenset({"msedge.exe", "chrome.exe", "firefox.exe", "brave.exe", "opera.exe",
                      "vivaldi.exe", "iexplore.exe", "arc.exe"})
# The default browser's ProgId prefix (UserChoice) -> its program.
_PROG_IDS = (("MSEdge", "msedge.exe"), ("ChromeHTML", "chrome.exe"), ("Firefox", "firefox.exe"),
             ("BraveHTML", "brave.exe"), ("Opera", "opera.exe"), ("Vivaldi", "vivaldi.exe"),
             ("IE.HTTP", "iexplore.exe"))


@dataclass(frozen=True)
class Window:
    hwnd: int
    pid: int
    exe: str          # lower case, e.g. "msedge.exe"
    title: str
    # Where it is on the screen, in physical pixels (left, top, right, bottom): the visible frame
    # (DWM's extended frame bounds, without the invisible resize border), or GetWindowRect.
    rect: tuple[int, int, int, int] | None = None
    minimised: bool = False
    maximised: bool = False
    cls: str = ""     # the window class, e.g. "Chrome_WidgetWin_1"


@dataclass
class Target:
    """What the launched thing's window looks like. Any one of these is enough."""

    exes: frozenset[str] = frozenset()
    pids: set[int] = field(default_factory=set)
    titles: tuple[str, ...] = ()      # lower case words expected in the title
    browser: bool = False             # the page may open as a tab in an existing window

    def matches(self, w: Window) -> bool:
        title = w.title.lower()
        return (w.pid in self.pids or w.exe in self.exes
                or any(t and t in title for t in self.titles))

    def shows_page(self, w: Window) -> bool:
        """Browsers: the title has the site's name (or the search words)."""
        title = w.title.lower()
        return any(t and t in title for t in self.titles)


class Desktop(Protocol):
    def windows(self) -> list[Window]: ...      # visible top-level windows, topmost first
    def front(self, hwnd: int) -> bool: ...


class FrontOps(Protocol):
    """The plain Win32 calls that wake a window. Win32Desktop is one; tests use a fake."""

    def is_visible(self, hwnd: int) -> bool: ...
    def is_iconic(self, hwnd: int) -> bool: ...
    def show(self, hwnd: int, command: int) -> None: ...
    def update(self, hwnd: int) -> None: ...
    def redraw(self, hwnd: int) -> None: ...
    def foreground(self) -> int: ...
    def thread_of(self, hwnd: int) -> int: ...
    def current_thread(self) -> int: ...
    def attach(self, mine: int, other: int, on: bool) -> bool: ...
    def bring_to_top(self, hwnd: int) -> None: ...
    def set_foreground(self, hwnd: int) -> None: ...
    def press_alt(self) -> None: ...
    def release_alt(self) -> None: ...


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


def app_target(exe: str | None = None, title: str = "", pid: int | None = None) -> Target:
    exes = frozenset({os.path.basename(exe).lower()}) if exe else frozenset()
    return Target(exes=exes, pids={pid} if pid else set(),
                  titles=(title.strip().lower(),) if title.strip() else ())


def folder_target(name: str) -> Target:
    """A File Explorer window showing the folder `name`."""
    return Target(titles=(name.strip().lower(),))


def browser_target(exe: str | None = None, page: tuple[str, ...] | str = ()) -> Target:
    """A browser window showing a page.

    exe is the browser Milo started ("chrome.exe"); None means the Windows
    default (or any browser, if Windows doesn't say which). page is the words
    the page's title should have: the site's name ("youtube") or the search.
    """
    exe = exe or default_browser_exe()
    words = (page,) if isinstance(page, str) else page
    return Target(exes=frozenset({exe.lower()}) if exe else BROWSERS,
                  titles=tuple(t.strip().lower() for t in words if t.strip()), browser=True)


# Second-level names under a country domain: bbc.co.uk -> bbc.
_SECOND_LEVEL = {"co", "com", "org", "net", "ac", "gov", "edu"}


def site_name(host: str) -> str:
    """'www.youtube.com' -> 'youtube', 'en.wikipedia.org' -> 'wikipedia', 'bbc.co.uk' -> 'bbc'.

    Empty when it's too short to recognise in a title ('x.com').
    """
    labels = [p for p in host.lower().strip(".").split(".") if p]
    if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in _SECOND_LEVEL:
        labels = labels[:-1]
    name = labels[-2] if len(labels) >= 2 else (labels[0] if labels else "")
    return name if len(name) >= 3 else ""


_URL_CHOICE = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https"


def default_browser_exe(assoc: Callable[[], str | None] | None = None,
                        prog_ids: Callable[[], list[str]] | None = None) -> str | None:
    """The program Windows opens https links with, e.g. "chrome.exe".

    Asks the shell first (AssocQueryStringW), which knows the real answer.
    Otherwise the registry: newer Windows 11 builds keep the choice in
    UserChoiceLatest\\ProgId and leave the old UserChoice key stale. On the
    developer's PC UserChoice still said Edge while links opened in Chrome,
    so Milo fronted an idle Edge window over the YouTube it had opened.
    """
    if sys.platform != "win32" and assoc is None and prog_ids is None:
        return None
    exe = (assoc or _assoc_https_exe)()
    if exe:
        name = os.path.basename(exe).lower()
        if name in BROWSERS:
            return name
    for prog_id in (prog_ids or _https_prog_ids)():
        for prefix, name in _PROG_IDS:
            if prog_id.startswith(prefix):
                return name
    return None


def _assoc_https_exe() -> str | None:
    """The shell's https handler program, through shlwapi's AssocQueryStringW."""
    try:
        import ctypes
        from ctypes import wintypes
        shlwapi = ctypes.WinDLL("shlwapi")
        query = shlwapi.AssocQueryStringW
        query.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR,
                          wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        query.restype = ctypes.c_long
        ASSOCF_IS_PROTOCOL, ASSOCSTR_EXECUTABLE = 0x1000, 2
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buf))
        if query(ASSOCF_IS_PROTOCOL, ASSOCSTR_EXECUTABLE, "https", "open", buf,
                 ctypes.byref(size)) == 0:
            return buf.value or None
    except (OSError, AttributeError):
        pass
    return None


def _https_prog_ids() -> list[str]:
    """ProgIds for https, the newest place first."""
    found = []
    try:
        import winreg
    except ImportError:
        return found
    for sub in (r"\UserChoiceLatest\ProgId", r"\UserChoice"):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _URL_CHOICE + sub) as key:
                value, _ = winreg.QueryValueEx(key, "ProgId")
        except OSError:
            continue
        if isinstance(value, str) and value:
            found.append(value)
    return found


class Watcher:
    """Made just before launching. Calling it waits for the window and fronts it."""

    def __init__(self, target: Target, desktop: Desktop, *, wait: float = WAIT_SECONDS,
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep):
        self.target = target
        self._desktop = desktop
        self._wait, self._clock, self._sleep = wait, clock, sleep
        # Each window's title before launching: a browser window that shows the
        # new page has a new title (or is a new window).
        self._before = {w.hwnd: w.title for w in desktop.windows()}
        self._changed: set[int] = set()

    def add_pid(self, pid: int | None) -> None:
        """The launched process, once it exists (open_app with Popen)."""
        if pid:
            self.target.pids.add(pid)

    def __call__(self) -> bool:
        start = self._clock()
        while True:
            now = self._desktop.windows()
            waited = self._clock() - start
            if self.target.browser:
                found = self._browser_window(now, waited)
                if found:
                    return self._front(*found)
            else:
                new = [w for w in now if w.hwnd not in self._before and self.target.matches(w)]
                if new:
                    return self._front(new[0], "new")
            if waited >= self._wait:
                log.info("No window showed the page for %s; fronting nothing", self.target)
                return False
            self._sleep(POLL_SECONDS)

    def _browser_window(self, now: list[Window], waited: float) -> tuple[Window, str] | None:
        """The browser window showing the page, once it's clear which one that is."""
        for w in now:
            if w.exe in self.target.exes and self._before.get(w.hwnd) != w.title:
                self._changed.add(w.hwnd)          # new, or its title changed: once is enough
        changed = [w for w in now if w.hwnd in self._changed]       # topmost first
        page = [w for w in changed if self.target.shows_page(w)]
        if page:
            return page[0], "page"
        if changed and waited >= CHANGED_AFTER_SECONDS:
            return changed[0], "changed"
        return None

    def _front(self, w: Window, kind: str) -> bool:
        ok = self._desktop.front(w.hwnd)
        log.info("Brought the %s window %r (%s) to the front: %s", kind, w.title[:60], w.exe, ok)
        return ok


class _NoWatch:
    """Off Windows (or if the desktop can't be read): nothing to do."""

    def add_pid(self, pid) -> None:
        pass

    def __call__(self) -> bool:
        return False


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
DESKTOP_CLASSES = frozenset({"Progman", "WorkerW"})        # the desktop's own windows
SHELL_CLASSES = DESKTOP_CLASSES | {"Shell_TrayWnd", "Shell_SecondaryTrayWnd"}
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


def desktop_in_front(foreground: Window | None, windows: list[Window]) -> bool:
    """The desktop is what the user sees: its own window is in front, or every app window is minimised.

    `foreground` and `windows` come from a Desktop (Win32Desktop, or a fake in tests). The taskbar in
    front (a click on it) counts as the desktop only when nothing else is open."""
    apps = [w for w in windows if w.cls not in SHELL_CLASSES]
    if foreground is not None and foreground.cls in DESKTOP_CLASSES:
        return True
    if all(w.minimised for w in apps):
        return True
    return foreground is not None and foreground.cls in SHELL_CLASSES and not apps


# --------------------------------------------------------------------------
# What's in front: foreground_app() (docs/archive/plan-v1.md B4)
# --------------------------------------------------------------------------
# Who uses it: the body hides for a game or full screen, the model is unloaded for a game (A2c),
# habits and proactive chat wait out calls and serious work (1a), hands treat a terminal as
# destructive (1f), dictation knows an editor. Only the window's program, title, class and frame
# are read, never its contents. Best effort: a kind that can't be told is "other".

EDITOR_EXES = frozenset({
    "code.exe", "code - insiders.exe", "cursor.exe", "windsurf.exe", "zed.exe", "devenv.exe",
    "pycharm64.exe", "idea64.exe", "webstorm64.exe", "clion64.exe", "rider64.exe", "goland64.exe",
    "phpstorm64.exe", "rustrover64.exe", "studio64.exe", "sublime_text.exe", "notepad++.exe",
    "notepad.exe", "winword.exe", "obsidian.exe", "notion.exe", "typora.exe", "gvim.exe",
    "emacs.exe", "runemacs.exe", "excel.exe", "powerpnt.exe", "onenote.exe", "wordpad.exe",
})
TERMINAL_EXES = frozenset({
    "windowsterminal.exe", "wt.exe", "powershell.exe", "pwsh.exe", "cmd.exe", "conhost.exe",
    "openconsole.exe", "mintty.exe", "alacritty.exe", "wezterm-gui.exe", "putty.exe",
})
CALL_EXES = frozenset({"zoom.exe", "ms-teams.exe", "teams.exe", "skype.exe", "webex.exe",
                       "ciscocollabhost.exe", "slack.exe", "discord.exe", "whatsapp.exe",
                       "telegram.exe", "signal.exe"})
MAIL_EXES = frozenset({"outlook.exe", "olk.exe", "thunderbird.exe", "hxoutlook.exe"})
# Full screen but not a game: a video, slides, a photo, the browser's F11.
NOT_GAMES = BROWSERS | EDITOR_EXES | TERMINAL_EXES | CALL_EXES | MAIL_EXES | frozenset({
    "vlc.exe", "mpc-hc64.exe", "mpc-be64.exe", "potplayermini64.exe", "wmplayer.exe", "video.ui.exe",
    "microsoft.media.player.exe", "photos.exe", "microsoft.photos.exe", "acrord32.exe", "acrobat.exe",
    "spotify.exe", "obs64.exe", "explorer.exe", "applicationframehost.exe", "mspaint.exe",
    "snippingtool.exe", "screenclippinghost.exe", "lockapp.exe",
})
# Where games live: a program under one of these folders is a game, full screen or not.
GAME_FOLDERS = ("\\steamapps\\common\\", "\\epic games\\", "\\xboxgames\\", "\\gog galaxy\\games\\",
                "\\riot games\\", "\\ea games\\", "\\ubisoft game launcher\\games\\", "\\battle.net\\",
                "\\minecraft", "\\roblox\\versions\\", "\\windowsapps\\microsoft.minecraft")
GAME_EXES = frozenset({"javaw.exe"})          # Minecraft Java runs as javaw (checked with the title)
# A call in any window, a browser tab too: Zoom's "Zoom Meeting", a Google Meet tab ("Meet - abc-defg").
CALL_TITLE = ("zoom meeting", "google meet", "meet - ", "meet – ", "whereby", "jitsi meet",
              "webex meeting")
# A call app's window during a call: Teams' "Meeting with ..." / "Call with ...", a Slack huddle.
CALL_APP_TITLES = ("meeting", "call", "huddle", "voice connected", "screen share")
# A mail being written: Outlook's "Untitled - Message (HTML)" (a mail opened in its own window looks
# the same), Thunderbird's "Write: ...". Gmail's compose box inside the page doesn't change the tab's
# title, so only its pop-out ("Compose Mail") and Outlook on the web's "New message" are seen.
MAIL_COMPOSE_TITLE = ("- message (html)", "- message (plain text)", "- message (rich text)",
                      "untitled - message", "write: ")
BROWSER_COMPOSE_TITLE = ("compose mail", "new message")
BROWSER_MAIL = ("gmail", "outlook", "proton mail", "yahoo mail")


@dataclass(frozen=True)
class ForegroundApp:
    """The window in front, sorted into what Milo needs to know."""

    kind: str                # call, mail_compose, game, editor, terminal, full_screen, browser, desktop,
                             # other, or none (nothing, or Milo's own window)
    exe: str = ""            # lower case, e.g. "code.exe"
    title: str = ""
    full_screen: bool = False   # it covers its whole monitor (any kind can be, an editor's F11 too)
    window: Window | None = None

    @property
    def busy(self) -> bool:
        """Not a moment for habits, proactive chat or sounds: a call, a game, or anything full screen."""
        return self.kind in ("call", "game", "full_screen") or self.full_screen


KINDS = ("call", "mail_compose", "game", "editor", "terminal", "full_screen", "browser", "desktop",
         "other", "none")


def covers_monitor(rect: tuple[int, int, int, int] | None,
                   monitor: tuple[int, int, int, int] | None) -> bool:
    if not rect or not monitor:
        return False
    return rect[0] <= monitor[0] and rect[1] <= monitor[1] and rect[2] >= monitor[2] and rect[3] >= monitor[3]


def classify(w: Window | None, *, covers: bool = False, path: str = "",
             mic_busy: bool = False) -> ForegroundApp:
    """Sort the front window: the first that fits of call, mail_compose, game, editor, terminal,
    full_screen, browser, desktop, other. `covers`: the window covers its whole monitor; `path` is the
    program's full path (finds games by their folder); `mic_busy`: another app has the microphone (a
    call app in front is then in a call)."""
    if w is None:
        return ForegroundApp("none")
    exe, title, path = w.exe.lower(), w.title.lower(), (path or "").lower()
    # A maximised browser or editor under a taskbar that hides itself covers the monitor too: that's
    # not full screen. F11, a video and a game are never maximised windows (or are unknown programs).
    full = covers and w.cls not in SHELL_CLASSES and not (w.maximised and exe in NOT_GAMES)

    def made(kind: str) -> ForegroundApp:
        return ForegroundApp(kind, exe, w.title, full, w)

    if w.cls in SHELL_CLASSES:
        return made("desktop")
    browser = exe in BROWSERS
    if (browser or exe in CALL_EXES) and any(t in title for t in CALL_TITLE):
        return made("call")
    if exe in CALL_EXES and (mic_busy or any(t in title for t in CALL_APP_TITLES)):
        return made("call")
    if exe in MAIL_EXES and any(t in title for t in MAIL_COMPOSE_TITLE):
        return made("mail_compose")
    if browser and any(m in title for m in BROWSER_MAIL) and any(t in title for t in BROWSER_COMPOSE_TITLE):
        return made("mail_compose")
    if any(f in path for f in GAME_FOLDERS) or (exe in GAME_EXES and "minecraft" in title):
        return made("game")
    if full and exe and exe not in NOT_GAMES:
        return made("game")
    if exe in EDITOR_EXES:
        return made("editor")
    if exe in TERMINAL_EXES:
        return made("terminal")
    if full:
        return made("full_screen")
    if browser:
        return made("browser")
    return made("other")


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
