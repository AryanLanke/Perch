"""Hands (W7 step 4): type_into and press_keys on a fake desk. No real keys, windows or clipboard."""

import pytest

from red.executor import Executor
from red.router import Route
from red.tools.base import ToolError, ToolRegistry
from red.tools.hands import KEYS, Hands, PressKeys, TypeInto
from red.tools.window import AppWindows
from red.windows import Window
from fakes import FakeAsk

CODE = Window(11, 100, "code.exe", "docs/archive/plan-v1.md - red - Visual Studio Code")
CHROME = Window(21, 200, "chrome.exe", "YouTube - Google Chrome")
TERMINAL = Window(31, 300, "windowsterminal.exe", "PowerShell")
RUN = Window(41, 400, "explorer.exe", "Run", cls="#32770")


class FakeOps:
    def __init__(self, windows=(CODE, CHROME, TERMINAL, RUN), front=CHROME, front_works=True, steal_after=None):
        self._windows, self._front = list(windows), front
        self.front_works, self.steal_after, self.fronted = front_works, steal_after, []

    def windows(self):
        return list(self._windows)

    def foreground(self):
        return self._front

    def front(self, hwnd):
        self.fronted.append(hwnd)
        if self.front_works:
            self._front = next(w for w in self._windows if w.hwnd == hwnd)
        return self.front_works


class Desk:
    def __init__(self, ops, clipboard="old", idle=(5.0,)):
        self.ops, self.clipboard, self.events = ops, clipboard, []
        self.idle = list(idle)
        self.slept = 0.0

    def hands(self):
        def idle():
            return self.idle.pop(0) if len(self.idle) > 1 else self.idle[0]

        def press(combo):
            self.events.append(("press", combo, self.ops.foreground().hwnd, self.clipboard))
            if self.ops.steal_after == combo:
                self.ops._front = CHROME            # another window jumps in front after the paste

        def sleep(s):
            self.slept += s
        return Hands(ops=lambda: self.ops, idle_seconds=idle,
                     clipboard=(lambda: self.clipboard, self._set), press=press, sleep=sleep,
                     clock=lambda: self.slept)

    def _set(self, text):
        self.clipboard = text


def make(tool_cls, **ops_kw):
    ops = FakeOps(**ops_kw)
    desk = Desk(ops)
    return tool_cls(hands=desk.hands(), apps=AppWindows(allowlist=lambda n: set())), desk, ops


def test_type_continue_in_vs_code_and_press_enter():
    tool, desk, ops = make(TypeInto)
    said = tool.run(text="continue", app="VS Code", then="enter")
    assert said == "Typed 'continue' in VS Code and pressed Enter."
    assert ops.fronted == [CODE.hwnd]
    assert desk.events == [("press", "ctrl+v", CODE.hwnd, "continue"), ("press", "enter", CODE.hwnd, "old")]
    assert desk.clipboard == "old"                    # put back


def test_typing_into_the_window_in_front():
    tool, desk, ops = make(TypeInto)
    assert tool.run(text="hello") == "Typed 'hello' in the window in front."
    assert ops.fronted == []


def test_nothing_is_typed_when_the_app_is_not_open():
    tool, desk, _ = make(TypeInto, windows=(CHROME,))
    with pytest.raises(ToolError, match="VS Code isn't open"):
        tool.run(text="continue", app="VS Code")
    assert desk.events == []


def test_nothing_is_typed_when_the_window_will_not_come_to_the_front():
    tool, desk, _ = make(TypeInto, front_works=False)
    with pytest.raises(ToolError, match="didn't type"):
        tool.run(text="continue", app="VS Code")
    assert desk.events == []


def test_enter_goes_to_the_same_window_even_if_another_took_the_front():
    tool, desk, ops = make(TypeInto, steal_after="ctrl+v")
    tool.run(text="continue", app="VS Code", then="enter")
    assert [(e[1], e[2]) for e in desk.events] == [("ctrl+v", CODE.hwnd), ("enter", CODE.hwnd)]
    assert ops.fronted == [CODE.hwnd, CODE.hwnd]      # checked again, and brought back, before Enter


def test_enter_is_never_pressed_into_another_window():
    tool, desk, ops = make(TypeInto, steal_after="ctrl+v")
    ops.front_works = True
    real_front = ops.front

    def front_once(hwnd):
        if ops.fronted:                               # the second time, Windows refuses
            ops.fronted.append(hwnd)
            return False
        return real_front(hwnd)
    ops.front = front_once
    with pytest.raises(ToolError, match="didn't type"):
        tool.run(text="continue", app="VS Code", then="enter")
    assert [e[1] for e in desk.events] == ["ctrl+v"]  # pasted into VS Code, never Enter into Chrome


def test_it_waits_while_the_user_is_typing():
    tool, desk, _ = make(TypeInto)
    desk.idle = [0.2, 0.9, 1.6, 2.5]
    hands = desk.hands()
    tool._hands = hands
    tool.run(text="hi")
    assert desk.slept >= 1.0                          # waited for 2 s of no typing


def test_never_the_run_box():
    tool, desk, _ = make(TypeInto, front=RUN)
    with pytest.raises(ToolError, match="Run box"):
        tool.run(text="cmd")
    assert desk.events == []


def test_a_terminal_is_read_back_first_and_nothing_else_is():
    tool, *_ = make(TypeInto)
    assert tool.destructive is False
    assert tool.destructive_for(app="Terminal") is True
    assert tool.destructive_for(app="VS Code") is False
    assert tool.destructive_for(app="Word") is False   # not open: run() says so, no question


def test_the_executor_asks_before_typing_into_a_terminal(tmp_path):
    tool, desk, _ = make(TypeInto, front=TERMINAL)
    ask = FakeAsk("no")
    ex = Executor(ToolRegistry([tool]), ask=ask, log_path=tmp_path / "log.jsonl")
    reply = ex.execute("type dir and press enter", Route(tool="type_into", args={"text": "dir", "then": "enter"}, destructive=False))
    assert reply == "Cancelled." and desk.events == []
    assert 'Type "dir" into the window in front and press Enter' in ask.questions[0][0]


def test_the_executor_does_not_ask_for_an_editor(tmp_path):
    tool, desk, _ = make(TypeInto)
    ask = FakeAsk("no")
    ex = Executor(ToolRegistry([tool]), ask=ask, log_path=tmp_path / "log.jsonl")
    ex.execute("type hi in vs code", Route(tool="type_into", args={"text": "hi", "app": "VS Code"}, destructive=False))
    assert ask.questions == [] and desk.events[0][1] == "ctrl+v"


def test_press_keys_only_from_the_closed_list():
    tool, desk, _ = make(PressKeys)
    assert tool.run(keys="ctrl+s", app="VS Code") == "Pressed Ctrl+S in VS Code."
    assert "win+r" not in KEYS and "alt+f4" not in KEYS
    assert tool.args_schema["properties"]["keys"]["enum"] == list(KEYS)
    with pytest.raises(ToolError):
        tool._hands.press("win+r")


def test_the_tools_are_registered():
    from red.tools import default_registry
    reg = default_registry(google=False, plugins=False)
    assert reg.get("type_into") and reg.get("press_keys")
