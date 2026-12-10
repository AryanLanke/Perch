"""A2g step 6: the take-back watch wired into the turn. A pause that was only a breath mid-thought
gets its half reply stopped, the half exchange rolled out of the histories it reached, and one
bounded rejoin answering the whole thought. Fakes only: no microphone, speakers or models."""

import time

from red.config import load_settings
from test_speed import SlowMic
from test_understand import OneLLM, SAY
from voice_support import (COMMANDS, Audio, ScriptedLLM, log_lines, make_app, world)  # noqa: F401
from voice_fakes import FakeMic, noise, tone

HALF = "Could you pop my downloads up for me?"      # not a form the fast path knows: the model routes it
WHOLE = "Stop the music."
ROUTER_REPLIES = {**COMMANDS, HALF: {"tool": "open_folder", "args": {"folder": "Downloads"}}}


def watch_app(world, *texts, mic=None, llm=None, settings=None):
    """An app whose recording is a real array and whose watch hears `mic` (you resume at 0.3 s)."""
    if llm is not None:
        world["llm"] = llm
    app, speaker, overlay, asked, out = make_app(world, *texts, settings=settings)
    app.voice.mic_factory = lambda: mic if mic is not None else FakeMic(noise(0.3), tone(0.8), noise(3.0))
    app.voice.record = lambda **kw: tone(1.0, amp=0.3)
    return app, speaker, overlay, out


class SlowRouterLLM(ScriptedLLM):
    """Routing takes a moment, so the watch hears you resume while Perch is still thinking."""

    def complete_json(self, system, user, schema):
        time.sleep(0.15)
        return super().complete_json(system, user, schema)


def test_a_resume_while_thinking_never_runs_the_half_command(world):
    llm = SlowRouterLLM(ROUTER_REPLIES)
    app, speaker, overlay, out = watch_app(world, HALF, WHOLE, llm=llm)
    app.handle("hotkey")
    assert speaker.said == ["Stopped the music."]
    assert world["start"].calls == []                     # the half command never ran
    assert [e["tool"] for e in log_lines(world)] == ["stop_music"]
    assert list(app.chat.turns) == [("User", WHOLE), ("Perch", "Stopped the music.")]
    assert speaker.stopped                                # the half reply was stopped
    assert overlay.names.count("listening") == 1          # the rejoin doesn't chime and listen again
    assert app._resume_watch is None


def test_a_resume_over_the_reply_rolls_the_half_exchange_back(world):
    # The watch hears you resume (slow mic: ~65 ms in) while the tool runs (150 ms), so the cut is
    # caught after the reply, not before the action.
    repos = world["registry"].get("check_repos")
    quick = repos.run

    def slow_run():
        time.sleep(0.15)
        return quick()
    repos.run = slow_run
    mic = SlowMic(noise(0.3), tone(0.8), noise(3.0))
    app, speaker, overlay, out = watch_app(world, "Check my repos.", WHOLE, mic=mic)
    app.handle("hotkey")
    assert speaker.said == ["1 of 2 repos needs attention.", "Stopped the music."]
    assert speaker.stopped
    assert list(app.chat.turns) == [("User", WHOLE), ("Perch", "Stopped the music.")]
    assert [e["tool"] for e in log_lines(world)] == ["check_repos", "stop_music"]


class SlowOneLLM(OneLLM):
    def _written(self, system, user, schema, history):
        time.sleep(0.15)
        return super()._written(system, user, schema, history)


def test_a_resume_over_a_one_call_talk_rolls_both_histories_back(world, monkeypatch):
    monkeypatch.setenv("RED_ONE_CALL", "on")
    whole = "Could you pop my downloads up for me?"       # not a form the fast path knows
    llm = SlowOneLLM({"Banana.": {SAY: "Banana? What about it?"},
                      whole: {"tool": "open_folder", "args": {"folder": "Downloads"}}})
    mic = SlowMic(noise(0.3), tone(0.8), noise(3.0))      # resume heard ~65 ms in: mid-understand
    app, speaker, overlay, out = watch_app(world, "Banana.", whole, mic=mic, llm=llm,
                                           settings=load_settings(world["home"]))
    app.handle("hotkey")
    assert speaker.said == ["Opening Downloads."]         # the half talk never got a word out
    assert list(app.chat.turns) == [("User", whole), ("Perch", "Opening Downloads.")]
    one = app.chat.one
    assert len(one.thread) == 2 and whole in one.thread[0]["content"]
    assert one.notes == ['the tool ran and you said: "Opening Downloads."']


def test_the_rejoin_happens_at_most_once(world):
    # Even with a mic that always hears a resume, the rejoin starts no watch: two answers, no loop.
    repos = world["registry"].get("check_repos")
    quick = repos.run

    def slow_run():
        time.sleep(0.15)
        return quick()
    repos.run = slow_run
    mic = SlowMic(noise(0.3), tone(0.8), noise(3.0))
    app, speaker, overlay, out = watch_app(world, "Check my repos.", "Check my repos.", mic=mic)
    app.handle("hotkey")
    assert speaker.said == ["1 of 2 repos needs attention."] * 2
    assert app._resume_watch is None
    assert len(log_lines(world)) == 2


def test_no_watch_when_the_take_back_is_turned_off(world, monkeypatch):
    monkeypatch.setenv("RED_TAKE_BACK_SECONDS", "0")
    app, speaker, overlay, out = watch_app(world, "Open my downloads.",
                                           settings=load_settings(world["home"]))
    app.handle("hotkey")
    assert speaker.said == ["Opening Downloads."]
    assert app._resume_watch is None


class HonestRecord:
    """A recorder that, like record_command, stops at once (with nothing) when the zip is set."""

    def __init__(self, speech: int):
        self.speech = speech            # how many calls hear a sentence; the rest hear silence
        self.calls = []

    def __call__(self, **kw):
        stop = kw.get("stop_event")
        zipped = stop is not None and stop.is_set()
        self.calls.append({"zipped": zipped})
        if zipped or len(self.calls) > self.speech:
            return Audio(0)
        return tone(1.0, amp=0.3)


def test_expiring_the_watch_never_sets_the_zip():
    import threading
    from red.audio import ResumeWatch
    zip_event = threading.Event()
    watch = ResumeWatch(tone(1.0), mic=SlowMic(noise(1.0)), stop_event=zip_event).start()
    watch.expire()
    assert watch.done and not zip_event.is_set()


def test_the_zip_still_stops_the_watch():
    import threading
    from red.audio import ResumeWatch
    zip_event = threading.Event()
    watch = ResumeWatch(tone(1.0), mic=SlowMic(noise(3.0)), stop_event=zip_event).start()
    zip_event.set()
    assert watch.wait(timeout=1.0) and not watch.resumed


def test_a_follow_up_after_a_watched_turn_still_records(world, monkeypatch):
    # Bug 1 (2026-11-20): expire() set the conversation's zip, so the follow-up stopped at once.
    monkeypatch.setenv("RED_FOLLOW_UP_SECONDS", "7")
    app, speaker, overlay, out = watch_app(world, "Open my downloads.", "Check my repos.",
                                           mic=FakeMic(noise(3.0)), settings=load_settings(world["home"]))
    record = HonestRecord(speech=2)
    app.voice.record = record
    app.handle("hotkey")
    assert speaker.said[:2] == ["Opening Downloads.", "1 of 2 repos needs attention."]
    assert not any(c["zipped"] for c in record.calls)
    assert not app.conversation.stop.is_set()


def test_two_conversation_turns_are_both_answered(world, monkeypatch):
    monkeypatch.setenv("RED_FOLLOW_UP_SECONDS", "10")
    monkeypatch.setenv("RED_CONVERSATION_IDLE", "60")
    app, speaker, overlay, out = watch_app(world, "Open my downloads.", "Check my repos.",
                                           mic=FakeMic(noise(3.0)), settings=load_settings(world["home"]))
    app.conversation._sound = None
    record = HonestRecord(speech=2)
    app.voice.record = record
    app.handle("conversation")
    assert speaker.said[:2] == ["Opening Downloads.", "1 of 2 repos needs attention."]
    assert not any(c["zipped"] for c in record.calls[:2])


def test_the_next_recording_expires_the_previous_watch(world):
    app, speaker, *_ = make_app(world, "Open my downloads.")
    app.voice.mic_factory = lambda: SlowMic(noise(1.0))   # a long quiet hold: still watching
    app._start_resume_watch(tone(1.0))
    watch = app._resume_watch
    assert watch is not None and not watch.done
    app._record(False)
    assert app._resume_watch is None and watch.done

def test_streamed_playback_cannot_trigger_a_take_back(world):
    import threading

    from red.speech import SpeechStream

    playback_started = threading.Event()
    mic_reading = threading.Event()
    mic = FakeMic(tone(1.0), block=16000)
    read = mic.read

    def echo_read(timeout):
        mic_reading.set()
        assert playback_started.wait(2)
        return read(timeout)

    mic.read = echo_read
    app, speaker, *_ = watch_app(world, mic=mic)
    speaker.speaking = False  # the stream calls the player without entering Speaker.say()
    played = []

    class Player:
        def play(self, audio, rate):
            played.append(audio.size)
            playback_started.set()
            assert app._resume_watch.wait(2)

        def wait(self):
            pass

    speaker.player = Player()
    speaker.synthesize = lambda text: (tone(1.0), 16000)
    app._stream = SpeechStream(speaker)
    app._start_resume_watch(tone(1.0))
    assert mic_reading.wait(2)
    app._stream.say("This is the original reply.")
    app._stream.finish(timeout=3)
    assert played == [16000]
    assert app._resume_watch.done
    assert not app._cut_off() and not speaker.stopped
