"""main() in voice mode, the pretty names and small talk without the model."""

import pytest
import threading
from fakes import FakeAsk

from red import __main__ as cli
from voice_support import (
    Audio, FakeListener, FakeOverlay, FakeSpeaker, FakeTranscriber, make_app, world
)  # noqa: F401


# ---------- main() in voice mode ----------

def test_main_voice_mode_end_to_end(world, monkeypatch, capsys):
    monkeypatch.setenv("RED_HOME", str(world["home"]))
    monkeypatch.setattr(cli, "default_registry", lambda: world["registry"])
    monkeypatch.setattr(cli, "connect", lambda settings: (world["llm"], None))
    speaker = FakeSpeaker()
    transcriber = FakeTranscriber("Open my downloads.")
    voice = cli.Voice(transcriber=transcriber, speaker=speaker, record=lambda **kw: Audio(8000),
                      chime=lambda: None, listener_factory=FakeListener,
                      make_ask=lambda s, t: FakeAsk("no"))
    monkeypatch.setattr(cli, "load_voice", lambda settings: voice)
    monkeypatch.setattr(cli, "attach_reminders", lambda on_due: None)
    overlay = FakeOverlay()

    def fake_run_with_overlay(worker, style="card", settings=None):
        assert style == "companion"   # the default look
        assert settings is not None   # the companion needs RED_HOME's pictures
        thread = threading.Thread(target=worker, args=(overlay,), daemon=True)
        thread.start()
        for _ in range(200):
            if FakeListener.instances and FakeListener.instances[-1].started:
                break
            threading.Event().wait(0.01)
        FakeListener.instances[-1].on_trigger("hotkey")
        return 130                                   # as if Ctrl+C was pressed

    import red.overlay
    monkeypatch.setattr(red.overlay, "run_with_overlay", fake_run_with_overlay)
    assert cli.main([]) == 0
    assert transcriber.loaded
    assert speaker.said == ["Opening Downloads."] and speaker.stopped
    assert len(world["start"].calls) == 1
    assert FakeListener.instances[-1].stopped
    assert "Bye." in capsys.readouterr().out


def test_main_voice_mode_without_voice_packages(world, monkeypatch, capsys):
    monkeypatch.setenv("RED_HOME", str(world["home"]))
    monkeypatch.setattr(cli, "connect", lambda settings: (world["llm"], None))

    def missing(settings):
        raise ImportError("No module named 'numpy'")
    monkeypatch.setattr(cli, "load_voice", missing)
    assert cli.main([]) == 2
    assert "--typed" in capsys.readouterr().err


@pytest.mark.parametrize("hotkey, text", [("<ctrl>+<alt>+r", "Ctrl+Alt+R"),
                                          ("<ctrl>+<shift>+<space>", "Ctrl+Shift+Space")])
def test_pretty_hotkey(hotkey, text):
    assert cli.pretty_hotkey(hotkey) == text


def test_pretty_wakeword():
    assert cli.pretty_wakeword("hey_red") == "Hey Perch"
    assert cli.pretty_wakeword("D:\\models\\hey_red_v0.1.onnx") == "Hey Perch"


def test_small_talk_is_answered_without_the_model(world):
    app, speaker, overlay, asked, out = make_app(world, "Thanks, Perch.")
    app.handle("wakeword")
    assert speaker.said == ["Anytime!"]
    # "thinking" once while Whisper transcribes, then straight to the answer:
    # no second "thinking" while the model works.
    assert overlay.names == ["listening", "thinking", "speaking", "idle"]
    # ScriptedLLM has no reply for this sentence and would raise if asked.
    assert "Sorry, something went wrong." not in speaker.said
    assert asked == []
