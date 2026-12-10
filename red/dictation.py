"""Dictation (docs/archive/plan-v1.md 1c, W7 step 3): hold a key, talk, and Perch types exactly what you said into the app
in front. Perch doesn't answer, and nothing leaves the PC.

- **Hold** RED_DICTATION_HOTKEY (default Ctrl+Win) and talk; let go and the words are pasted.
- **Double-tap** it to keep the microphone on without holding; tap again to stop.
- A single short tap does nothing.

What happens: the window in front when you start is the target. The microphone records until you let
go (a pause never ends it). Whisper writes it, `red/transcript.py` takes out the fillers and resolves
"no wait, ..." the way it does for commands, and the text is pasted at the cursor through the clipboard
and Ctrl+V; the old clipboard is put back afterwards. If another window is in front by then, nothing
is pasted anywhere ("I didn't type it: the window changed").

Safety, as docs/archive/plan-v1.md 1c says: the user's own words, pasted and never run, no model rewriting them, and the
only key press is the fixed Ctrl+V. The wake word is paused while you dictate, so "Perch, ..." in what you
say never wakes Perch.

The parts are injected (record, transcribe, desk), so tests use fakes: no keys, no clipboard, no mic.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Protocol

from . import events
from .transcript import clean_transcript

log = logging.getLogger(__name__)

DEFAULT_KEY = "<ctrl>+<cmd>"
TAP_SECONDS = 0.35            # held shorter than this: a tap, not push-to-talk
DOUBLE_TAP_SECONDS = 0.6      # two taps this close: locked on until the next tap
MAX_SECONDS = 120.0           # a dictation can be long, but not endless
PASTE_SETTLE = 0.25           # let the app read the clipboard before the old text goes back
PASTE_KEYS = "ctrl+v"         # the one key press dictation ever makes

_KEY_NAMES = {"ctrl": "ctrl", "control": "ctrl", "cmd": "cmd", "win": "cmd", "windows": "cmd",
              "super": "cmd", "alt": "alt", "shift": "shift", "ctrl_r": "ctrl_r", "ctrl_l": "ctrl",
              "alt_r": "alt_r", "alt_l": "alt", "alt_gr": "alt_r", "shift_r": "shift_r", "cmd_r": "cmd_r"}
_KEY_NAMES.update({f"f{n}": f"f{n}" for n in range(1, 25)})


def parse_key(text: str | None) -> frozenset[str] | None:
    """'<ctrl>+<cmd>', 'Ctrl+Win', '<ctrl_r>', '<ctrl>+<alt>+d' -> the key names held together.
    None for "off" or nothing. Raises ValueError for a key it doesn't know."""
    if text is None or text.strip().lower() in ("", "off", "none", "no"):
        return None
    names = set()
    for part in text.split("+"):
        key = part.strip().strip("<>").lower()
        if len(key) == 1 and key.isalnum():
            names.add(key)
        elif key in _KEY_NAMES:
            names.add(_KEY_NAMES[key])
        else:
            raise ValueError(f"Unknown dictation key {part.strip()!r} in {text!r}")
    if len(names) == 1 and next(iter(names)) in ("ctrl", "alt", "shift", "cmd"):
        raise ValueError(f"{text!r} alone is pressed all the time; add a key, or use a right-hand one (<ctrl_r>)")
    return frozenset(names)


class HoldDetector:
    """Key events in, "start" / "stop" / "cancel" out. Pure: the clock comes in with each event.

    - all the keys down: "start" (or "stop" when it was locked on);
    - one of them up after TAP_SECONDS or more: "stop" (push-to-talk ends);
    - up sooner: a tap. The second tap within DOUBLE_TAP_SECONDS locks it on (no event); a lone tap is
      "cancel" (nothing was meant to be typed).
    """

    def __init__(self, keys: frozenset[str]):
        self.keys = keys
        self.down: set[str] = set()
        self.state = "idle"           # idle | holding | locked | releasing
        self._since = 0.0
        self._last_tap = -10.0

    def press(self, key: str, now: float) -> str | None:
        if key not in self.keys:
            # Ctrl+Win+D, Ctrl+Win+Left: Windows' own shortcut, not a dictation.
            if self.state == "holding":
                self.state = "releasing"
                return "cancel"
            return None
        if key in self.down:
            return None
        self.down.add(key)
        if self.down != self.keys:
            return None
        if self.state == "idle":
            self.state, self._since = "holding", now
            return "start"
        if self.state == "locked":
            self.state = "releasing"  # wait for the keys to come up before anything new
            return "stop"
        return None

    def release(self, key: str, now: float) -> str | None:
        if key not in self.down:
            return None
        was_full = self.down == self.keys
        self.down.discard(key)
        if self.state == "releasing":
            if not self.down:
                self.state = "idle"
            return None
        if self.state != "holding" or not was_full:
            return None
        if now - self._since >= TAP_SECONDS:
            self.state = "idle"
            return "stop"
        if now - self._last_tap <= DOUBLE_TAP_SECONDS:
            self.state = "locked"     # the second tap: keep listening until the next tap
            self._last_tap = -10.0
            return None
        self._last_tap = now
        self.state = "idle"
        return "cancel"


class DeskOps(Protocol):
    def foreground(self) -> int | None: ...           # the window in front (its handle), None for none
    def get_clipboard(self) -> str | None: ...
    def set_clipboard(self, text: str) -> None: ...
    def press(self, combo: str) -> None: ...


class Win32DeskOps:
    def __init__(self):
        from .windows import Win32Desktop
        self._desktop = Win32Desktop()

    def foreground(self) -> int | None:
        w = self._desktop.foreground()              # None for Perch's own windows too
        return w.hwnd if w is not None else None

    def get_clipboard(self) -> str | None:
        from . import desk
        return desk.get_clipboard()

    def set_clipboard(self, text: str) -> None:
        from . import desk
        desk.set_clipboard(text)

    def press(self, combo: str) -> None:
        if combo != PASTE_KEYS:
            raise ValueError(f"dictation presses only {PASTE_KEYS}, not {combo!r}")
        from . import desk
        desk.press(combo)


class Dictation:
    """One dictation at a time: start() on the key going down, stop() or cancel() when it ends."""

    def __init__(self, record: Callable[..., object], transcribe: Callable[[object], str],
                 desk: DeskOps | Callable[[], DeskOps], *, clean: Callable[[str], str] = clean_transcript,
                 pause: Callable[[], object] | None = None, resume: Callable[[], object] | None = None,
                 say: Callable[[str], object] | None = None, sleep: Callable[[float], None] = time.sleep):
        self._record = record
        self._transcribe = transcribe
        self._desk_source = desk
        self._desk: DeskOps | None = None
        self._clean = clean
        self._pause, self._resume = pause, resume
        self._say = say
        self._sleep = sleep
        self._stop = threading.Event()
        self._cancelled = False
        self._thread: threading.Thread | None = None
        self.target: int | None = None
        self.last: dict = {}                         # what the last dictation did, for the log and tests

    @property
    def active(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def desk(self) -> DeskOps:
        if self._desk is None:
            source = self._desk_source       # the desk itself, or a function that makes it (on first use)
            self._desk = source if hasattr(source, "foreground") else source()
        return self._desk

    def start(self) -> bool:
        if self.active:
            return False
        self.target = self.desk().foreground()
        if self.target is None:
            log.info("Dictation: no window in front to type into")
            return False
        self._stop.clear()
        self._cancelled = False
        self._thread = threading.Thread(target=self._run, name="red-dictation", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()

    def cancel(self) -> None:
        self._cancelled = True
        self._stop.set()

    def wait(self, timeout: float | None = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def _run(self) -> None:
        started = time.perf_counter()
        events.emit("dictation", on=True)
        # The wake word pauses beside the recording, not before it: pause() waits for its microphone to
        # close, and the first words must not wait for that.
        pausing = None
        if self._pause is not None:
            pausing = threading.Thread(target=self._pause, name="red-dictation-pause", daemon=True)
            pausing.start()
        try:
            audio = self._record(stop_event=self._stop, max_seconds=MAX_SECONDS,
                                 silence_seconds=MAX_SECONDS + 1.0, start_timeout=MAX_SECONDS)
        except Exception:  # noqa: BLE001 - the mic went away
            log.exception("Dictation: couldn't record")
            audio = None
        finally:
            if pausing is not None:
                pausing.join(5.0)
            if self._resume is not None:
                self._resume()
            events.emit("dictation", on=False)
        released = time.perf_counter()
        if self._cancelled or audio is None or getattr(audio, "size", 0) == 0:
            self.last = {"typed": "", "why": "cancelled" if self._cancelled else "nothing heard"}
            return
        try:
            text = self._clean((self._transcribe(audio) or "").strip())
        except Exception:  # noqa: BLE001
            log.exception("Dictation: couldn't transcribe")
            self.last = {"typed": "", "why": "transcribe failed"}
            return
        if not text:
            self.last = {"typed": "", "why": "nothing heard"}
            return
        self.last = self._paste(text)
        self.last.update(record_seconds=round(released - started, 2),
                         after_release=round(time.perf_counter() - released, 2))
        log.info("Dictation: %s (%d characters, pasted %.2f s after you let go)",
                 "typed" if self.last.get("typed") else self.last.get("why"), len(text),
                 self.last["after_release"])

    def _paste(self, text: str) -> dict:
        desk = self.desk()
        if desk.foreground() != self.target:
            self._tell("I didn't type it: the window changed.")
            return {"typed": "", "why": "window changed", "text": text}
        old = None
        try:
            old = desk.get_clipboard()
        except Exception:  # noqa: BLE001 - an image on the clipboard, or it's busy: nothing to restore
            log.debug("Dictation: couldn't read the clipboard", exc_info=True)
        desk.set_clipboard(text)
        desk.press(PASTE_KEYS)
        self._sleep(PASTE_SETTLE)
        if old is not None:
            try:
                desk.set_clipboard(old)
            except Exception:  # noqa: BLE001
                log.warning("Dictation: couldn't put the clipboard back", exc_info=True)
        return {"typed": text, "restored": old is not None}

    def _tell(self, line: str) -> None:
        if self._say is not None:
            try:
                self._say(line)
            except Exception:  # noqa: BLE001
                log.debug("Dictation: couldn't say %r", line, exc_info=True)


class KeyWatch:
    """The dictation key through pynput's keyboard listener (press and release, not just a hotkey).
    Never started in tests (tests/conftest.py)."""

    def __init__(self, keys: frozenset[str], on_event: Callable[[str], None],
                 clock: Callable[[], float] = time.monotonic):
        self.detector = HoldDetector(keys)
        self._on_event = on_event
        self._clock = clock
        self._listener = None

    @staticmethod
    def name_of(key) -> str | None:
        name = getattr(key, "name", None)            # pynput Key: "ctrl_l", "cmd", "f9"...
        if name is None:
            char = getattr(key, "char", None)
            return char.lower() if isinstance(char, str) and len(char) == 1 else None
        return _KEY_NAMES.get(name, name)

    def _handle(self, kind: str, key) -> None:
        name = self.name_of(key)
        if name is None:
            return
        now = self._clock()
        event = (self.detector.press if kind == "down" else self.detector.release)(name, now)
        if event is not None:
            try:
                self._on_event(event)
            except Exception:  # noqa: BLE001 - the keyboard hook must survive
                log.exception("Dictation key handler failed")

    def start(self) -> "KeyWatch":
        from pynput import keyboard
        self._listener = keyboard.Listener(on_press=lambda k: self._handle("down", k),
                                           on_release=lambda k: self._handle("up", k))
        self._listener.daemon = True
        self._listener.start()
        return self

    def stop(self) -> None:
        if self._listener is not None:
            self._listener.stop()


def attach_dictation(app) -> KeyWatch | None:
    """Voice mode: the dictation key, sharing the voice loop's recorder and Whisper. None when off."""
    try:
        keys = parse_key(getattr(app.settings, "dictation_hotkey", DEFAULT_KEY))
    except ValueError as e:
        log.warning("Dictation is off: %s", e)
        return None
    if keys is None:
        return None
    listener = getattr(app, "listener", None)
    dictation = Dictation(app.voice.record, app.voice.transcriber.transcribe, lambda: Win32DeskOps(),
                          pause=getattr(listener, "pause", None), resume=getattr(listener, "resume", None))
    app.dictation = dictation

    def on_event(event: str) -> None:
        if event == "start":
            dictation.start()
        elif event == "stop":
            dictation.stop()
        else:
            dictation.cancel()
    try:
        return KeyWatch(keys, on_event).start()
    except Exception:  # noqa: BLE001 - Perch works without dictation
        log.exception("Couldn't start the dictation key")
        return None
