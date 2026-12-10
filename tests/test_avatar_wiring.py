"""The menu's connections to the voice loop, with fakes: no listener, no speakers, no real windows."""

import os
import time
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from red import events  # noqa: E402
from red.avatar import wiring  # noqa: E402


class Listener:
    def __init__(self):
        self.fired = []

    def _fire(self, source):
        self.fired.append(source)


def test_talk_fires_the_listener_like_the_hotkey():
    listener = Listener()
    wiring.talk_function(lambda: listener)()
    assert listener.fired == ["menu"]
    with pytest.raises(RuntimeError):
        wiring.talk_function(lambda: None)()


def test_a_public_trigger_is_preferred_to_the_private_one():
    class New(Listener):
        def trigger(self, source):
            self.fired.append("public-" + source)
    listener = New()
    wiring.talk_function(lambda: listener)()
    assert listener.fired == ["public-menu"]


def test_music_announces_then_plays_on_its_own_thread():
    import threading
    said, played, done = [], [], threading.Event()
    app = SimpleNamespace(settings=SimpleNamespace(home="x"), executor=SimpleNamespace(registry={}),
                          greet=lambda text: said.append(text) or True)

    def play():
        played.append(threading.current_thread().name)
        done.set()
    song = SimpleNamespace(announce="Putting on Back in Black.", play=play)
    music = wiring.music_function(app, make_music=lambda registry: (lambda companion: song),
                                  active=lambda: "red")
    assert music() is None
    assert done.wait(3)
    assert said == ["Putting on Back in Black."] and played == ["red-menu-song"]
    nothing = wiring.music_function(app, make_music=lambda registry: (lambda companion: None),
                                    active=lambda: "red")
    assert nothing() == "I can't find anything to play."


def test_a_song_that_fails_to_start_is_logged_not_raised():
    import threading
    done = threading.Event()

    def greet(text):
        done.set()
        raise OSError("no speakers")
    app = SimpleNamespace(settings=SimpleNamespace(home="x"), executor=SimpleNamespace(registry={}), greet=greet)
    song = SimpleNamespace(announce="x", play=lambda: None)
    wiring.music_function(app, make_music=lambda r: (lambda c: song), active=lambda: "red")()
    assert done.wait(3)


def test_quiet_mode_blocks_the_idle_life_and_gives_it_back():
    life = SimpleNamespace(_blocked=lambda: False)
    app = SimpleNamespace(idle=life)
    quiet = wiring.quiet_function(app)
    quiet(True)
    assert life._blocked() is True
    quiet(False)
    assert life._blocked() is False
    wiring.quiet_function(SimpleNamespace(idle=None))(True)            # no idle life: nothing happens


def test_switching_goes_through_set_active(monkeypatch, tmp_path):
    from red import companions
    seen = []
    monkeypatch.setattr(companions, "set_active", lambda cid, home=None: seen.append((cid, home)))
    app = SimpleNamespace(settings=SimpleNamespace(home=tmp_path))
    wiring.switch_function(app)("remy")
    assert seen == [("remy", tmp_path)]


class Child:
    """A launched process that has already exited with `code`."""

    def __init__(self, code=0):
        self.code = code

    def wait(self):
        return self.code


def test_settings_opens_the_app_in_its_own_process_with_this_home(tmp_path):
    seen = []

    def popen(cmd, **kw):
        seen.append((cmd, kw))
        return Child()

    wiring.settings_function(tmp_path, popen=popen, front=lambda: None)()
    cmd, kw = seen[0]
    assert cmd[1:3] == ["-m", "red"] and cmd[-1] == "app"
    assert cmd[cmd.index("--home") + 1] == str(tmp_path)      # the app reads this Perch's settings, not another's
    assert kw["cwd"] == str(wiring.Path(wiring.__file__).resolve().parents[2])   # the folder with the red package
    assert (tmp_path / "logs" / "settings-window.log").is_file()                 # its output is kept


def test_settings_fronts_the_window_once_it_is_started(tmp_path):
    fronted = []
    wiring.settings_function(tmp_path, popen=lambda cmd, **kw: Child(), front=lambda: fronted.append(True))()
    for _ in range(100):                                       # the front runs on its own thread
        if fronted:
            break
        time.sleep(0.01)
    assert fronted == [True]


def test_settings_that_fails_to_start_is_logged_not_raised(tmp_path, caplog):
    def popen(cmd, **kw):
        raise OSError("no such file")

    wiring.settings_function(tmp_path, popen=popen, front=lambda: None)()
    assert "Couldn't open the Perch settings window" in caplog.text


def test_settings_exit_with_an_error_is_logged(tmp_path, caplog):
    wiring._watch_settings(Child(code=3), tmp_path)
    assert "exited with code 3" in caplog.text and "settings-window.log" in caplog.text
    caplog.clear()
    wiring._watch_settings(Child(code=0), tmp_path)           # a second copy that handed over: exit 0
    assert caplog.text == ""


class _Desk:
    """Windows listed one poll after another; the last poll repeats."""

    def __init__(self, polls):
        self.polls, self.fronted = list(polls), []

    def windows(self):
        return self.polls.pop(0) if len(self.polls) > 1 else self.polls[0]

    def front(self, hwnd):
        self.fronted.append(hwnd)
        return True


def _win(hwnd, title):
    from red.windows import Window
    return Window(hwnd, 9, "pythonw.exe", title)


def test_front_window_waits_for_the_settings_window_then_fronts_it():
    from red.avatar.wiring import SETTINGS_TITLE
    desk = _Desk([[_win(1, "Notes")], [_win(1, "Notes"), _win(2, SETTINGS_TITLE)]])
    now = [0.0]
    ok = wiring.front_window(SETTINGS_TITLE, desk, clock=lambda: now[0],
                             sleep=lambda s: now.__setitem__(0, now[0] + s))
    assert ok and desk.fronted == [2]                           # the other window is left alone


def test_front_window_gives_up_when_the_window_never_comes():
    desk = _Desk([[_win(1, "Notes")]])
    now = [0.0]
    ok = wiring.front_window("Perch — Setup & Settings", desk, wait=2.0, clock=lambda: now[0],
                             sleep=lambda s: now.__setitem__(0, now[0] + s))
    assert ok is False and desk.fronted == []


def test_wire_menu_fills_the_window_and_survives_a_broken_app(tmp_path):
    window = SimpleNamespace(actions=None)
    overlay = SimpleNamespace(window=window)
    app = SimpleNamespace(settings=SimpleNamespace(home=tmp_path), listener=None,
                          executor=SimpleNamespace(registry={}), idle=None)
    actions = wiring.wire_menu(overlay, app)
    assert window.actions is actions and actions.can_talk and actions.can_play_music
    assert callable(window.on_switch) and callable(window.on_quiet) and callable(window.on_settings)
    assert wiring.wire_menu(SimpleNamespace(), SimpleNamespace()) is None       # no window, no settings: no crash
    events.clear()


def test_the_summon_hotkey_calls_the_windows_queued_signal():
    emitted = []
    window = SimpleNamespace(summon_signal=SimpleNamespace(emit=lambda: emitted.append("summon")))
    overlay = SimpleNamespace(window=window)
    started = []

    class Hotkey:
        def stop(self):
            started.append("stopped")

    def starter(hotkey, callback):
        started.append(hotkey)
        callback()                                       # pynput's thread pressing it
        return Hotkey()
    listener = wiring.start_summon_hotkey(overlay, SimpleNamespace(summon_hotkey="<ctrl>+<alt>+h"), starter)
    assert started == ["<ctrl>+<alt>+h"] and emitted == ["summon"] and overlay.summon_hotkey is listener
    assert wiring.start_summon_hotkey(overlay, SimpleNamespace(summon_hotkey=None), starter) is None   # off
    assert wiring.start_summon_hotkey(overlay, SimpleNamespace(), starter) is None

    def broken(hotkey, callback):
        raise OSError("no keyboard hook")
    assert wiring.start_summon_hotkey(overlay, SimpleNamespace(summon_hotkey="x"), broken) is None


def test_a_mouth_left_zipped_shows_the_zip_from_the_start():
    emitted = []
    overlay = SimpleNamespace(window=SimpleNamespace(conv_signal=SimpleNamespace(
        emit=lambda kind, on: emitted.append((kind, on)))))
    assert wiring.sync_zipped(overlay, SimpleNamespace(conversation=SimpleNamespace(zipped=True))) is True
    assert emitted == [("zipped", True)]
    assert wiring.sync_zipped(overlay, SimpleNamespace(conversation=SimpleNamespace(zipped=False))) is False
    assert wiring.sync_zipped(overlay, SimpleNamespace()) is False                # no conversation: nothing
    assert emitted == [("zipped", True)]


def test_a_microphone_left_off_shows_its_badge_once_the_listener_exists():
    emitted = []
    overlay = SimpleNamespace(window=SimpleNamespace(mic_signal=SimpleNamespace(emit=emitted.append)))
    listeners = iter([None, None, SimpleNamespace(muted=True)])
    naps = []
    assert wiring.sync_mic_badge(overlay, lambda: next(listeners), sleep=naps.append) is True
    assert emitted == [True] and naps == [0.5, 0.5]
    assert wiring.sync_mic_badge(overlay, lambda: SimpleNamespace(muted=False)) is False
    assert wiring.sync_mic_badge(overlay, lambda: None, sleep=lambda s: None, tries=3) is False
    assert emitted == [True]
