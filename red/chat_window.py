"""The chat window (docs/archive/plan-v1.md A4): type to Perch, and see code, drafts and tool results.

Open it with Ctrl+Alt+Space (RED_CHAT_HOTKEY) or by saying "open chat". It
holds one conversation with the voice loop: what you say aloud and what you
type land in the same `Chat`, so "what did I just ask?" works either way.

- Typed turns go through the same router, tools and confirmations as spoken
  ones (`typed_turn`), on a worker thread; the reply shows up as text and
  isn't spoken.
- Spoken turns appear too: the voice loop's own lines ("You said: ...",
  "Perch: ...") are mirrored in (`ChatUI.feed`), so nothing in the listener changes.
- Code in a reply (``` fences) gets Copy and Save buttons. Save opens a dialog
  in Documents\\Red Code that asks before replacing a file. Perch never runs it.
- A mail draft gets a Send button; sending still goes through the tool's
  read-back (the Executor asks once).

The look follows the glow rules: frosted, milky glass, no rim line, no outline,
square corners.
"""

from __future__ import annotations

import logging
import threading
from typing import Callable

from .code_files import (  # noqa: F401 - still read from here by the tests and other modules
    EXTENSIONS, _FENCE, code_filename, open_in_vscode, red_code_folder, split_code, vscode_exe
)
from .chat_bridge import (  # noqa: F401 - still read from here by the tests and other modules
    Line, _DETAIL, _RED, _YOU, _typed_turn, parse_out, run_action, typed_turn
)
from .chat_window_qt import (  # noqa: F401 - still read from here by the tests and other modules
    ACCENT, CODE_FILL, GLASS, GLASS_TINT, HEIGHT, INK, MAX_MESSAGES, MUTED, RED_FILL, WIDTH, YOU_FILL,
    _WINDOW_CLASS, _qt, frost, make_window_class, window_class
)


log = logging.getLogger(__name__)

DEFAULT_CHAT_HOTKEY = "<ctrl>+<alt>+<space>"


# --- from any thread --------------------------------------------------------------------

class ChatUI:
    """The chat window, safe to use from any thread. The window itself lives on Qt's thread.

    `on_text(text)` gets typed messages, and `on_action(tool, args, said)` the
    buttons; both are called on a fresh worker thread, never Qt's.
    """

    def __init__(self, on_text: Callable[[str], str], on_action: Callable[[str, dict, str], str] | None = None,
                 *, window_factory: Callable[[], object] | None = None):
        QtCore, _, QtWidgets = _qt()
        self._on_text = on_text
        self._on_action = on_action
        self._factory = window_factory or (lambda: window_class()())
        self.window = None
        ui = self

        class Bridge(QtCore.QObject):
            show = QtCore.Signal()
            toggle = QtCore.Signal()
            add = QtCore.Signal(object)
            status = QtCore.Signal(str)
            stream_start = QtCore.Signal(str)
            stream_set = QtCore.Signal(str, str)

            def do_stream_start(self, key):
                self._window().start_stream(key)

            def do_stream_set(self, key, text):
                self._window().set_stream(key, text)

            def _window(self):
                if ui.window is None:
                    ui.window = ui._factory()
                    ui.window.submitted.connect(ui._typed)
                    ui.window.action.connect(ui._action)
                    ui.window.place()
                return ui.window

            def do_show(self):
                window = self._window()
                window.show()
                window.raise_()
                window.activateWindow()
                window.input.setFocus()

            def do_toggle(self):
                if ui.window is not None and ui.window.isVisible():
                    ui.window.hide()
                else:
                    self.do_show()

            def do_add(self, line):
                self._window().add(line)

            def do_status(self, text):
                if ui.window is not None:
                    ui.window.set_status(text)

        self._bridge = Bridge()
        app = QtWidgets.QApplication.instance()
        if app is not None and self._bridge.thread() is not app.thread():
            self._bridge.moveToThread(app.thread())
        self._bridge.show.connect(self._bridge.do_show)
        self._bridge.toggle.connect(self._bridge.do_toggle)
        self._bridge.add.connect(self._bridge.do_add)
        self._bridge.status.connect(self._bridge.do_status)
        self._bridge.stream_start.connect(self._bridge.do_stream_start)
        self._bridge.stream_set.connect(self._bridge.do_stream_set)
        self._streams = 0

    def stream(self) -> "Stream":
        """A bubble to fill as text arrives: `s.set(text_so_far)`, then `s.done(final_text)`."""
        self._streams += 1
        key = f"s{self._streams}"
        self._bridge.stream_start.emit(key)
        return Stream(self._bridge, key)

    def show(self) -> None:
        self._bridge.show.emit()

    def toggle(self) -> None:
        self._bridge.toggle.emit()

    def add(self, who: str, text: str, action: tuple[str, dict] | None = None,
            action_label: str = "Send") -> None:
        self._bridge.add.emit(Line(who, text, action=action, action_label=action_label))

    def feed(self, line: str) -> None:
        """A line the voice loop printed: spoken turns show up in the window too."""
        shown = parse_out(str(line))
        if shown is not None:
            self._bridge.add.emit(shown)

    def _work(self, job: Callable[[], str]) -> None:
        def run():
            self._bridge.status.emit("Thinking...")
            try:
                reply = job()
            except Exception as e:  # noqa: BLE001 - show it rather than lose it
                log.exception("Chat window turn failed")
                reply = f"Sorry, that broke: {e}"
            self._bridge.status.emit("")
            if reply:
                self._bridge.add.emit(Line("red", reply))
        threading.Thread(target=run, name="red-chat-turn", daemon=True).start()

    def _typed(self, text: str) -> None:
        self._work(lambda: self._on_text(text))

    def _action(self, tool: str, args: dict, said: str) -> None:
        if self._on_action is not None:
            self._work(lambda: self._on_action(tool, args, said))


class Stream:
    """One streaming bubble. set() is throttled (the window redraws a few times a second)."""

    EVERY = 0.12            # seconds between redraws

    def __init__(self, bridge, key: str, clock: Callable[[], float] | None = None):
        import time
        self._bridge, self.key = bridge, key
        self._clock = clock or time.monotonic
        self._last = -1e9
        self.text = ""

    def set(self, text: str) -> None:
        self.text = text
        now = self._clock()
        if now - self._last >= self.EVERY:
            self._last = now
            self._bridge.stream_set.emit(self.key, text)

    def done(self, text: str | None = None) -> None:
        if text is not None:
            self.text = text
        self._bridge.stream_set.emit(self.key, self.text)


# --- the hotkey -------------------------------------------------------------------------

def start_hotkey(hotkey: str, callback: Callable[[], None]):
    """A global hotkey (pynput) that calls `callback`. Returns the listener (stop() it)."""
    from pynput import keyboard
    listener = keyboard.GlobalHotKeys({hotkey: callback})
    listener.daemon = True
    listener.start()
    return listener


def _attach_chat_window(app):
    """Give a running VoiceApp its chat window: the hotkey, "open chat", and both kinds of turns.

    None when there's no Qt app (the overlay is off or notifications only).
    """
    try:
        from PySide6.QtWidgets import QApplication
        if QApplication.instance() is None:
            return None
        ui = ChatUI(lambda text: typed_turn(app, text),
                    lambda tool, args, said: run_action(app, tool, args, said))
    except Exception:  # noqa: BLE001 - Perch works without the window
        log.exception("Couldn't set up the chat window")
        return None
    out = app.out

    def tee(line: str) -> None:
        out(line)
        try:
            ui.feed(line)
        except Exception:  # noqa: BLE001
            log.exception("Chat window feed failed")
    app.out = tee
    for tool in app.executor.registry:
        bind = getattr(tool, "bind_chat_window", None)
        if callable(bind):
            bind(ui.show)
        bind = getattr(tool, "bind_chat", None)           # tools that write into the window
        if callable(bind):
            bind(ui)
    hotkey = getattr(app.settings, "chat_hotkey", DEFAULT_CHAT_HOTKEY)
    if hotkey:
        try:
            ui.hotkey = start_hotkey(hotkey, ui.toggle)
        except Exception:  # noqa: BLE001 - "open chat" still works
            log.exception("Couldn't start the chat window hotkey %r", hotkey)
    return ui


attach_chat_window = _attach_chat_window