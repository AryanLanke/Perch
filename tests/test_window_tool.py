"""The window tool (A-2): close, minimise, maximise, restore, snap, show the desktop, switch to.
Fake window ops only: no real windows, keys or messages."""

import pytest

from red import window_control as wc
from red.tools.base import ToolError
from red.tools.window import AppWindows, WindowTool
from red.windows import Window

CODE = Window(11, 100, "code.exe", "docs/archive/plan-v1.md - red - Visual Studio Code")
CODE2 = Window(12, 100, "code.exe", "notes.md - Visual Studio Code")
CHROME = Window(21, 200, "chrome.exe", "YouTube - Google Chrome")
NOTEPAD = Window(31, 300, "notepad.exe", "Untitled - Notepad")
SPOTIFY = Window(41, 400, "spotify.exe", "Daft Punk - One More Time")
CALC = Window(51, 500, "applicationframehost.exe", "Calculator")
DESKTOP = Window(1, 9, "explorer.exe", "Program Manager", cls="Progman")


class FakeOps:
    def __init__(self, windows=(CODE, CHROME, NOTEPAD, SPOTIFY, CALC, CODE2, DESKTOP), front=CHROME,
                 close_ok=True):
        self._windows, self._front, self.close_ok = list(windows), front, close_ok
        self.closed, self.shown, self.fronted, self.pressed = [], [], [], []

    def windows(self):
        return list(self._windows)

    def foreground(self):
        return self._front

    def front(self, hwnd):
        self.fronted.append(hwnd)
        return True

    def close(self, hwnd):
        self.closed.append(hwnd)
        return self.close_ok

    def show(self, hwnd, command):
        self.shown.append((hwnd, command))

    def keys(self, combo):
        assert combo in wc.KEYS
        self.pressed.append(combo)


def tool(ops):
    return WindowTool(ops=lambda: ops, apps=AppWindows(allowlist=lambda name: set()))


def test_close_this_window_closes_the_one_in_front_without_asking():
    ops = FakeOps()
    t = tool(ops)
    assert t.destructive is False                       # the user's decision: no question
    assert t.run("close") == "Closing the window."
    assert ops.closed == [CHROME.hwnd]


def test_close_an_app_by_name_closes_all_its_windows():
    ops = FakeOps()
    assert tool(ops).run("close", app="VS Code") == "Closing VS Code's 2 windows."
    assert ops.closed == [CODE.hwnd, CODE2.hwnd]


def test_an_exe_name_and_a_title_word_find_an_app():
    ops = FakeOps()
    assert tool(ops).run("close", app="Spotify") == "Closing Spotify."
    assert tool(ops).run("close", app="calculator") == "Closing Calculator."
    assert ops.closed == [SPOTIFY.hwnd, CALC.hwnd]


def test_an_app_that_is_not_open_is_said_plainly():
    with pytest.raises(ToolError, match="I don't see Word open"):
        tool(FakeOps()).run("close", app="Word")


def test_the_desktop_and_taskbar_are_never_closed():
    ops = FakeOps(front=DESKTOP)
    with pytest.raises(ToolError, match="no window in front"):
        tool(ops).run("close")
    with pytest.raises(ToolError):
        tool(ops).run("close", app="Program Manager")
    assert ops.closed == []


def test_no_window_in_front():
    with pytest.raises(ToolError, match="no window in front"):
        tool(FakeOps(front=None)).run("minimize")


def test_a_close_windows_refuses_is_said():
    with pytest.raises(ToolError, match="administrator"):
        tool(FakeOps(close_ok=False)).run("close", app="Chrome")


def test_minimize_maximize_restore():
    ops = FakeOps()
    t = tool(ops)
    assert t.run("minimize", app="VS Code") == "Minimised VS Code."
    assert ops.shown == [(CODE.hwnd, wc.SW_MINIMIZE), (CODE2.hwnd, wc.SW_MINIMIZE)]
    assert t.run("maximize") == "Maximised the window."
    assert t.run("restore", app="notepad") == "Restored Notepad."
    assert ops.shown[2:] == [(CHROME.hwnd, wc.SW_MAXIMIZE), (NOTEPAD.hwnd, wc.SW_RESTORE)]


def test_snap_uses_only_the_fixed_keys():
    ops = FakeOps()
    t = tool(ops)
    assert t.run("snap_left") == "Snapped the window to the left."
    assert t.run("snap_right", app="Chrome") == "Snapped Chrome to the right."
    assert ops.pressed == [wc.SNAP_LEFT, wc.SNAP_RIGHT]
    assert ops.fronted == [CHROME.hwnd]                 # a named app comes to the front first


def test_show_desktop_and_switch_to():
    ops = FakeOps()
    t = tool(ops)
    assert t.run("show_desktop") == "Here's the desktop."
    assert t.run("switch_to", app="VS Code") == "Switched to VS Code."
    assert ops.pressed == [wc.SHOW_DESKTOP] and ops.fronted == [CODE.hwnd]


def test_this_and_it_mean_the_window_in_front():
    ops = FakeOps()
    tool(ops).run("close", app="this window")
    assert ops.closed == [CHROME.hwnd]


def test_the_window_keys_are_a_closed_list():
    assert wc.KEYS == {"win+left", "win+right", "win+d"}


def test_the_tool_is_registered_and_never_terminates_a_process():
    import inspect
    from red.tools import default_registry
    assert default_registry(google=False, plugins=False).get("window")
    source = inspect.getsource(wc) + inspect.getsource(__import__("red.tools.window", fromlist=["x"]))
    for word in ("TerminateProcess", "taskkill", "subprocess", "os.kill"):
        assert word not in source.replace("no TerminateProcess, no taskkill", "")
