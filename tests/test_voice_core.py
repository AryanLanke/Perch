"""VoiceApp's core: a command's flow, confirmation, the wake word and the listener, run and stop."""

import pytest
import threading
import time
from fakes import FakeAsk
from types import SimpleNamespace

from red.config import load_settings
from voice_support import (
    Audio, FakeListener, FakeTranscriber, GpuEars, WakeListener, log_lines, make_app, world
)  # noqa: F401

# Written for several companions with Milo on duty: run in that world (tests/conftest.py with_shelf).
pytestmark = pytest.mark.usefixtures("with_shelf")



def test_command_flow_states_and_reply(world):
    app, speaker, overlay, asked, out = make_app(world, "Open my downloads.")
    app.handle("hotkey")
    assert speaker.said == ["Opening Downloads."]
    assert overlay.names == ["listening", "thinking", "thinking", "speaking", "idle"]
    assert overlay.states[2] == ("thinking", "\u201cOpen my downloads.\u201d")
    assert overlay.states[-1] == ("idle", "Opening Downloads.")
    assert "You said: Open my downloads." in out
    assert len(world["start"].calls) == 1 and asked == []
    assert log_lines(world)[0]["command"] == "Open my downloads."


def test_a_gpu_whisper_goes_with_the_models_memory_and_comes_back_with_it(world):
    from red.light import ModelHold
    ears = GpuEars("Open my downloads.")
    app, *_ = make_app(world, transcriber=ears)
    unloaded = []
    hold = ModelHold(300, unload=lambda: unloaded.append(1), load=lambda: None, clock=lambda: 1000.0)
    app.use_hold(hold)
    app.router.llm.warm = lambda: None
    hold.unload()                                          # what tick() calls after the idle time
    assert unloaded == [1] and ears.unloads == 1 and not ears.loaded
    app.reload_model()                                     # the wake
    deadline = time.monotonic() + 2
    while not ears.loaded and time.monotonic() < deadline:
        time.sleep(0.01)
    assert ears.loads == 1 and ears.loaded
    app.reload_model()                                     # it didn't go this time: no second load
    assert ears.loads == 1


def test_a_cpu_whisper_stays_when_the_model_goes(world):
    from red.light import ModelHold
    app, *_ = make_app(world)                              # FakeTranscriber: on the CPU
    hold = ModelHold(300, unload=lambda: None, load=lambda: None, clock=lambda: 1000.0)
    app.use_hold(hold)
    hold.unload()
    assert app.free_ears() is False and not app._ears_out


def test_the_wake_loads_an_unloaded_model_and_the_turn_keeps_it(world):
    from red.light import ModelHold
    app, speaker, overlay, asked, out = make_app(world, "Open my downloads.")
    events = []
    hold = ModelHold(300, unload=lambda: events.append("unload"), load=lambda: events.append("load"),
                     clock=lambda: 1000.0)
    hold.loaded = False                                    # given back while nobody talked
    app.use_hold(hold)
    app.reload_model = lambda: events.append(("load", app.model_busy()))
    hold.load = app.reload_model
    assert not app.model_wanted()
    world["registry"].get("open_folder").run = lambda **kw: events.append(("run", hold.tick())) or "Opening."
    app.handle("hotkey")
    hold._loading.join(2)
    assert events[0][0] == "load"                          # started at the wake, before the sentence
    assert ("run", None) in events                         # no unload during the turn
    assert app.model_wanted() and hold.loads == 1 and not app.model_busy()


def test_reload_model_warms_then_primes_the_one_call(world):
    app, *_ = make_app(world)
    calls = []
    app.router.llm.warm = lambda: calls.append("warm")
    app.chat.one = SimpleNamespace(prime=lambda reloaded=False: calls.append(("prime", reloaded)))
    app.reload_model()
    assert calls == ["warm", ("prime", True)]          # its cache went with the unload


def test_reload_model_skips_the_prime_when_the_turn_already_asked(world):
    app, *_ = make_app(world)
    calls = []
    llm = app.router.llm
    llm.requests = 5

    def warm():
        calls.append("warm")
        llm.requests += 1                                  # the user's sentence went out meanwhile
    llm.warm = warm
    app.chat.one = SimpleNamespace(prime=lambda reloaded=False: calls.append(("prime", reloaded)))
    app.reload_model()
    assert calls == ["warm"]


@pytest.mark.parametrize("answer, ran", [("Yes.", True), ("No.", False), (None, False),
                                         ("yes please", True), ("Yeah, go ahead.", True),
                                         ("okay", False), ("Yes, no, wait.", False)])
def test_destructive_asks_aloud(world, answer, ran):
    app, speaker, overlay, asked, _ = make_app(world, "Shut down in 2 hours.", answers=[answer])
    app.handle("wakeword")
    assert asked == ["Shut down in 2 hours (at 11:40 PM)?"]
    assert ("confirm", "Shut down in 2 hours (at 11:40 PM)?") in overlay.states
    if ran:
        assert world["runner"].flags == [["/a"], ["/s", "/t", "7200"]]
        assert "11:40 PM" in speaker.said[-1]
    else:
        assert world["runner"].calls == []
        assert speaker.said[-1] in ("Cancelled.", "No answer, so I cancelled it.")


def test_spoken_confirm_failure_falls_back_to_typed(world):
    typed = FakeAsk("y")
    app, speaker, _, asked, _ = make_app(world, "Shut down in 2 hours.",
                                         ask_error=OSError("no microphone"), typed=typed)
    app.handle("hotkey")
    assert typed.questions == [("Shut down in 2 hours (at 11:40 PM)?", 30.0)]
    assert world["runner"].flags[-1] == ["/s", "/t", "7200"]


def test_cancel_never_asks(world):
    world["llm"].replies["Cancel it."] = {"tool": "cancel_shutdown", "args": {}}
    app, speaker, _, asked, _ = make_app(world, "Cancel it.")
    app.handle("hotkey")
    assert asked == [] and world["runner"].flags == [["/a"]]
    assert "Nothing was scheduled" in speaker.said[-1]


def test_hey_red_and_a_command_in_one_breath_runs_the_command(world):
    app, speaker, _, _, out = make_app(world, "Hey Milo, open my downloads.")
    chimes, records = [], []
    app.voice.chime = lambda: chimes.append(1)
    app.voice.record = lambda **kw: records.append(kw) or Audio(32000)
    app.listener = WakeListener(Audio(24000))
    app.handle("wakeword")
    assert records[0]["prefix"].size == 24000           # recording carried on from the wake word
    assert chimes == []                                 # no beep in the middle of your sentence
    assert "You said: open my downloads." in out
    assert speaker.said == ["Opening Downloads."]


def test_one_breath_that_was_only_hey_red_asks_for_the_command(world):
    app, speaker, _, _, out = make_app(world, "Hey Milo.", "Open my downloads.")
    chimes, records = [], []
    app.voice.chime = lambda: chimes.append(1)
    app.voice.record = lambda **kw: records.append(kw) or Audio(16000)
    app.listener = WakeListener(Audio(24000))
    app.handle("wakeword")
    assert "prefix" in records[0] and "prefix" not in records[1]
    assert chimes == [1]                                # then the usual beep and recording
    assert speaker.said == ["Opening Downloads."]


def test_the_hotkey_ignores_a_leftover_wake_command(world):
    app, speaker, _, _, _ = make_app(world, "Open my downloads.")
    records = []
    app.voice.record = lambda **kw: records.append(kw) or Audio(16000)
    app.listener = WakeListener(Audio(24000))
    app.handle("hotkey")
    assert "prefix" not in records[0]


def test_silence_and_empty_transcript(world):
    app, speaker, overlay, _, _ = make_app(world, audio_size=0)
    app.handle("hotkey")
    assert speaker.said == ["I didn't hear anything. Could you say it again?"] and overlay.names[-1] == "idle"
    app, speaker, _, _, _ = make_app(world, "  ")
    app.handle("hotkey")
    assert speaker.said == ["Sorry, I didn't catch that. Could you say it again?"]


def test_route_error_and_none(world):
    from red.llm import LLMError
    world["llm"].replies["Banana split."] = LLMError("server down")
    app, speaker, _, _, _ = make_app(world, "Banana split.", "Banana.")
    app.handle("hotkey")
    app.handle("hotkey")
    assert speaker.said == ["Sorry, I didn't understand that. Could you say it another way?",
                            "What should I do?"]


def test_crash_in_one_command_is_reported_and_red_keeps_going(world):
    app, speaker, overlay, _, _ = make_app(world, transcriber=FakeTranscriber(error=RuntimeError("bad")))
    app.handle("hotkey")
    assert "error" in overlay.names and overlay.names[-1] == "idle"
    assert speaker.said == ["Sorry, something went wrong."]


def test_repo_details_go_to_overlay_and_log(world):
    app, speaker, overlay, _, out = make_app(world, "Check my repos.")
    app.handle("hotkey")
    assert ("thinking", "Checking your repos...") in overlay.states
    speaking = [t for s, t in overlay.states if s == "speaking"][0]
    assert speaking.startswith("1 of 2 repos needs attention.") and "red: 2 unpushed" in speaking
    assert speaker.said == ["1 of 2 repos needs attention."]   # details are shown, not spoken
    assert log_lines(world)[0]["details"] == "red: 2 unpushed commits\nnotes: clean"


def test_the_wake_check_learns_to_skip_reds_own_voice(world):
    from red.echo import EchoCheck, PlaybackTap

    class Detector:
        own_voice = None

    app, speaker, *_ = make_app(world)
    speaker.player = player = object()
    FakeListener.detector = Detector()
    try:
        app.start_listener()
        assert isinstance(speaker.player, PlaybackTap) and speaker.player.inner is player
        assert isinstance(FakeListener.detector.own_voice, EchoCheck)
    finally:
        del FakeListener.detector


def test_no_detector_or_player_no_echo_check(world):
    app, speaker, *_ = make_app(world)
    app.start_listener()                                   # the fake listener has no detector
    assert not hasattr(speaker, "player")


def test_listener_gets_settings(world):
    app, *_ = make_app(world)
    listener = app.start_listener()
    assert listener.started and listener.hotkey == "<ctrl>+<alt>+r"
    assert listener.wakeword == "hey_red" and listener.threshold == 0.5
    assert listener.model_dir == world["home"] / "models" / "wakeword"
    assert app.notice == ""
    assert app.ready_text() == 'Press Ctrl+Alt+R or say "Hey Perch", then speak.'


def test_wakeword_failure_means_hotkey_only(world):
    app, *_ = make_app(world, fail_wakeword=True)
    listener = app.start_listener()
    assert listener.started and listener.wakeword is None and listener.hotkey
    assert "Hey Perch" in app.notice and "only the hotkey" in app.notice
    assert app.ready_text() == "Press Ctrl+Alt+R, then speak."


def test_nothing_can_trigger(world, monkeypatch):
    monkeypatch.setenv("RED_HOTKEY", "off")
    settings = load_settings(world["home"])
    app, *_ = make_app(world, fail_wakeword=True, settings=settings)
    with pytest.raises(RuntimeError, match="hotkey is off"):
        app.start_listener()


def test_run_starts_and_stops_everything(world):
    app, speaker, overlay, _, out = make_app(world)
    stop = threading.Event()
    stop.set()
    app.run(stop)
    listener = FakeListener.instances[-1]
    assert listener.started and listener.stopped and speaker.stopped
    assert overlay.states[0][0] == "idle" and "Hey Perch" in overlay.states[0][1]
    assert any(line.startswith("Ready.") for line in out)
