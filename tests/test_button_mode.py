"""Button mode (A2g step 5, RED_MIC_MODE=button): tap to talk, tap again when done.

No wake word, and a pause never ends the recording — only the second tap (the zip) does.
Fakes only: no microphone, speakers or hotkey.
"""

import threading
from dataclasses import replace

import pytest

from red import events
from red.audio import SAMPLE_RATE, record_command
from red.config import load_settings
from test_voice_app import Audio, make_app, world  # noqa: F401 - world is a fixture
from voice_fakes import FakeMic, noise, tone


@pytest.fixture(autouse=True)
def _clean_events():
    events.clear()
    yield
    events.clear()


def button_app(world, monkeypatch, *texts):
    monkeypatch.setenv("RED_MIC_MODE", "button")
    monkeypatch.setenv("RED_CONVERSATION_IDLE", "60")
    app, speaker, overlay, asked, out = make_app(world, *texts, settings=load_settings(world["home"]))
    app.conversation._sound = None
    return app, speaker, overlay, out


def test_button_mode_needs_no_wake_word(world, monkeypatch):
    app, *_ = button_app(world, monkeypatch)
    assert app.settings.wakeword                       # one is configured, and stays unused
    listener = app.start_listener()
    assert listener.wakeword is None and listener.started
    assert app.notice == ""
    assert app.ready_text() == ("Press Ctrl+Alt+R or click the microphone button to talk, "
                                "and again when you're done.")


def test_button_mode_works_with_the_hotkey_off(world, monkeypatch):
    app, *_ = button_app(world, monkeypatch)
    app.settings = replace(app.settings, hotkey=None)  # the mic button alone can start a turn
    listener = app.start_listener()
    assert listener.hotkey is None and listener.started
    assert app.ready_text() == "Click the microphone button to talk, and again when you're done."


def test_a_pause_never_ends_a_button_recording(world, monkeypatch):
    app, *_ = button_app(world, monkeypatch)
    calls = []

    def record(**kw):
        calls.append(kw)
        return Audio(0)                                # silence: the conversation ends at once

    app.voice.record = record
    app.handle("conversation")
    kw = calls[0]
    assert "is_complete" not in kw and "on_pause" not in kw
    assert kw["silence_seconds"] > kw["max_seconds"]   # the quiet spell outlasts the recording
    assert kw["stop_event"] is app.conversation.stop   # the second tap (zip) is what ends it


class TapMic(FakeMic):
    """The second tap comes once the whole sentence — its long pause included — is in."""

    def __init__(self, stop, *pieces):
        super().__init__(*pieces)
        self._tap = stop

    def read(self, timeout: float = 2.0):
        if self.pos >= self.audio.size:
            self._tap.set()
        return super().read(timeout)


def test_the_recording_talks_through_a_long_pause_until_the_tap(world, monkeypatch):
    app, *_ = button_app(world, monkeypatch)
    app.conversation.begin("button")
    mic = TapMic(app.conversation.stop, tone(0.5), noise(2.0), tone(0.5))
    app.voice.record = lambda **kw: record_command(mic=mic, **kw)
    audio, early, stats = app._record(False, conversation=True)
    assert app.conversation.stop.is_set()
    assert audio.size >= int(2.9 * SAMPLE_RATE)        # both halves and the 2 s pause between them
    assert early is None                               # no speculative transcript: the tap ends it


def test_the_second_tap_ends_the_recording_and_the_command_is_answered(world, monkeypatch):
    app, speaker, overlay, out = button_app(world, monkeypatch, "Open my downloads.")
    app.start_listener()
    recording = threading.Event()

    def record(**kw):
        recording.set()
        assert kw["stop_event"].wait(5), "the second tap never came"
        return Audio(16000)

    app.voice.record = record
    turn = threading.Thread(target=app.handle, args=("conversation",), daemon=True)
    turn.start()
    assert recording.wait(2)
    assert app.toggle_conversation("button") is False  # the second tap: zip
    turn.join(5)
    assert not turn.is_alive()
    assert speaker.said == ["Opening Downloads."]
    assert app.conversation.zipped and not app.conversation.active


def test_button_mode_starts_no_take_back_watch(world, monkeypatch):
    app, *_ = button_app(world, monkeypatch)
    made = []
    app.voice.mic_factory = lambda: made.append(1)
    app._start_resume_watch(Audio(16000))
    assert made == [] and app._resume_watch is None    # the cut is your own tap: nothing to take back