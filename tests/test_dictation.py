"""Dictation (W7 step 3): hold the key and talk, the words are pasted into the window in front.
Fakes only: no keys, no clipboard, no microphone, no Whisper."""

import threading

import pytest

from red import dictation as d
from red import events

CW = frozenset({"ctrl", "cmd"})


@pytest.fixture(autouse=True)
def _events():
    events.clear()
    yield
    events.clear()


# --- the key ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, keys", [
    ("<ctrl>+<cmd>", {"ctrl", "cmd"}), ("Ctrl+Win", {"ctrl", "cmd"}), ("<ctrl_r>", {"ctrl_r"}),
    ("<ctrl>+<alt>+d", {"ctrl", "alt", "d"}), ("F9", {"f9"}),
])
def test_keys_are_read(text, keys):
    assert d.parse_key(text) == keys


@pytest.mark.parametrize("text", ["off", "", None, "none"])
def test_off_is_off(text):
    assert d.parse_key(text) is None


@pytest.mark.parametrize("text", ["<ctrl>", "Shift", "<ctrl>+<banana>"])
def test_a_bad_key_is_refused(text):
    with pytest.raises(ValueError):
        d.parse_key(text)


def test_hold_starts_and_letting_go_stops():
    h = d.HoldDetector(CW)
    assert h.press("ctrl", 0.0) is None
    assert h.press("cmd", 0.05) == "start"
    assert h.press("cmd", 0.5) is None                 # key repeat while held
    assert h.release("cmd", 2.0) == "stop"
    assert h.release("ctrl", 2.05) is None


def test_a_lone_tap_cancels():
    h = d.HoldDetector(CW)
    h.press("ctrl", 0.0)
    assert h.press("cmd", 0.0) == "start"
    assert h.release("cmd", 0.1) == "cancel"


def test_double_tap_locks_on_until_the_next_tap():
    h = d.HoldDetector(CW)
    h.press("ctrl", 0.0), h.press("cmd", 0.0)
    assert h.release("cmd", 0.1) == "cancel"           # first tap
    assert h.press("cmd", 0.3) == "start"              # second tap (ctrl still down)
    assert h.release("cmd", 0.4) is None               # locked: keeps listening
    assert h.release("ctrl", 0.45) is None
    h.press("ctrl", 5.0)
    assert h.press("cmd", 5.0) == "stop"               # the next tap stops it
    assert h.release("cmd", 5.1) is None and h.release("ctrl", 5.1) is None
    assert h.state == "idle"


def test_other_keys_are_ignored():
    h = d.HoldDetector(CW)
    assert h.press("a", 0.0) is None and h.press("ctrl", 0.0) is None and h.release("a", 0.1) is None
    assert h.state == "idle"


# --- the dictation ---------------------------------------------------------------------------------

class FakeDesk:
    def __init__(self, front=101, clipboard="old text", fronts=None):
        self.front, self.clipboard, self.pressed, self.sets = front, clipboard, [], []
        self.fronts = list(fronts or [])              # what foreground() says, call by call

    def foreground(self):
        return self.fronts.pop(0) if self.fronts else self.front

    def get_clipboard(self):
        return self.clipboard

    def set_clipboard(self, text):
        self.sets.append(text)
        self.clipboard = text

    def press(self, combo):
        assert combo == "ctrl+v"
        self.pressed.append((combo, self.clipboard))


class Audio:
    def __init__(self, size):
        self.size = size


def make(desk, heard="Um, hello there, no wait, hi there.", audio=16000, record=None):
    seen = {}

    def default_record(**kw):
        seen.update(kw)
        kw["stop_event"].wait(2.0)
        return Audio(audio)
    paused = []
    dic = d.Dictation(record or default_record, lambda a: heard, desk, sleep=lambda s: None,
                      pause=lambda: paused.append("pause"), resume=lambda: paused.append("resume"))
    return dic, seen, paused


def test_what_you_said_is_cleaned_and_pasted_then_the_clipboard_goes_back():
    desk = FakeDesk()
    dic, seen, paused = make(desk)
    assert dic.start()
    dic.stop()
    dic.wait(2.0)
    assert desk.pressed == [("ctrl+v", "Hi there.")]   # Wispr-style clean-up, exactly what was meant
    assert desk.clipboard == "old text"
    assert dic.last["typed"] == "Hi there." and dic.last["restored"]
    assert seen["silence_seconds"] > seen["max_seconds"]   # a pause never ends a dictation
    assert paused == ["pause", "resume"]                    # the wake word rests meanwhile


def test_nothing_is_typed_when_the_window_changed():
    said = []
    desk = FakeDesk(fronts=[101, 202])                 # start: 101; at paste time: 202
    dic, *_ = make(desk)
    dic._say = said.append
    dic.start()
    dic.stop()
    dic.wait(2.0)
    assert desk.pressed == [] and desk.sets == []
    assert dic.last["why"] == "window changed"
    assert said == ["I didn't type it: the window changed."]


def test_no_window_in_front_means_no_dictation():
    dic, *_ = make(FakeDesk(front=None))
    assert dic.start() is False


def test_a_cancelled_tap_types_nothing():
    desk = FakeDesk()
    dic, *_ = make(desk)
    dic.start()
    dic.cancel()
    dic.wait(2.0)
    assert desk.pressed == [] and dic.last["why"] == "cancelled"


def test_silence_types_nothing():
    desk = FakeDesk()
    dic, *_ = make(desk, audio=0)
    dic.start()
    dic.stop()
    dic.wait(2.0)
    assert desk.pressed == []


def test_a_clipboard_with_no_text_is_left_with_the_dictation():
    desk = FakeDesk(clipboard=None)
    dic, *_ = make(desk, heard="Hello.")
    dic.start()
    dic.stop()
    dic.wait(2.0)
    assert desk.pressed == [("ctrl+v", "Hello.")] and dic.last["restored"] is False


def test_only_one_dictation_at_a_time():
    gate = threading.Event()
    dic, *_ = make(FakeDesk(), record=lambda **kw: gate.wait(2.0) and Audio(0))
    assert dic.start() and not dic.start()
    gate.set()
    dic.wait(2.0)


def test_the_companion_hears_when_dictation_runs():
    got = []
    events.on("dictation", lambda **kw: got.append(kw["on"]))
    dic, *_ = make(FakeDesk())
    dic.start()
    dic.stop()
    dic.wait(2.0)
    assert got == [True, False]


def test_the_real_desk_presses_only_ctrl_v():
    ops = d.Win32DeskOps.__new__(d.Win32DeskOps)
    with pytest.raises(ValueError):
        ops.press("win+r")


def test_the_setting_is_read(tmp_path, monkeypatch):
    from red.config import load_settings
    monkeypatch.delenv("RED_DICTATION_HOTKEY", raising=False)
    assert load_settings(tmp_path).dictation_hotkey == "<ctrl>+<cmd>"
    monkeypatch.setenv("RED_DICTATION_HOTKEY", "off")
    assert d.parse_key(load_settings(tmp_path).dictation_hotkey) is None


def test_a_windows_shortcut_on_the_same_keys_cancels():
    h = d.HoldDetector(CW)
    h.press("ctrl", 0.0)
    assert h.press("cmd", 0.0) == "start"
    assert h.press("d", 0.1) == "cancel"               # Ctrl+Win+D: a new desktop, not a dictation
    assert h.release("d", 0.2) is None and h.release("cmd", 0.2) is None and h.release("ctrl", 0.2) is None
    assert h.state == "idle"
