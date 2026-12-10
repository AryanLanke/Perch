"""What Red opens: windows, targets (an app, a folder, a site) and the default browser."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from dataclasses import field
from typing import Callable
from typing import Protocol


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


def app_target(exe: str | None = None, title: str = "", pid: int | None = None) -> Target:
    exes = frozenset({os.path.basename(exe).lower()}) if exe else frozenset()
    return Target(exes=exes, pids={pid} if pid else set(),
                  titles=(title.strip().lower(),) if title.strip() else ())


def folder_target(name: str) -> Target:
    """A File Explorer window showing the folder `name`."""
    return Target(titles=(name.strip().lower(),))


def browser_target(exe: str | None = None, page: tuple[str, ...] | str = ()) -> Target:
    """A browser window showing a page.

    exe is the browser Perch started ("chrome.exe"); None means the Windows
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
    so Perch fronted an idle Edge window over the YouTube it had opened.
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
