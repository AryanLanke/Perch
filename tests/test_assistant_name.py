"""A-5 (2026-11-20): the user's own name for the assistant (RED_ASSISTANT_NAME). It wakes whoever is on
duty, hidden or visible, the prompt knows it, and a bad value is ignored rather than stopping Red."""

import pytest

from red import wakeword
from red.config import assistant_name, load_settings
from test_voice_app import world  # noqa: F401 (fixture)


@pytest.fixture(autouse=True)
def _names():
    saved = dict(wakeword.NAMES)
    yield
    wakeword.NAMES.clear()
    wakeword.NAMES.update(saved)


@pytest.mark.parametrize("raw, name", [
    ("Nova", "Nova"), ("  nova ", "Nova"), ("Zoë", "Zoë"), ("Mo-Mo", "Mo-Mo"), ("", ""),
    ("Hey", ""), ("the", ""), ("ok", ""), ("Nova Prime", ""), ("x" * 20, ""), ("R2D2", ""),
    ("Red", ""), ("rm -rf", ""),
])
def test_only_a_one_word_name_is_kept(raw, name):
    assert assistant_name(raw) == name


def test_the_setting_is_read(tmp_path, monkeypatch):
    monkeypatch.setenv("RED_ASSISTANT_NAME", "Nova")
    assert load_settings(tmp_path).assistant_name == "Nova"
    monkeypatch.setenv("RED_ASSISTANT_NAME", "two words")
    assert load_settings(tmp_path).assistant_name == ""          # ignored, Red still starts


@pytest.mark.parametrize("heard", ["Hey Nova", "Nova.", "Nova, open YouTube", "Nova what's the time",
                                   "Hey, Nova!"])
def test_the_name_wakes_whoever_is_on_duty(heard):
    wakeword.add_assistant_name("Nova")
    score, who, _ = wakeword.match_wake(heard, head=len(heard.split()) > 2)
    assert score >= 0.5 and who == wakeword.ASSISTANT


@pytest.mark.parametrize("heard", ["Nova is a car", "I saw a nova", "Hey, ready to go?"])
def test_talk_about_the_name_does_not_wake(heard):
    wakeword.add_assistant_name("Nova")
    assert wakeword.match_score(heard, head=len(heard.split()) > 2) < 0.5


def test_no_name_adds_nothing():
    before = dict(wakeword.NAMES)
    wakeword.add_assistant_name("")
    assert wakeword.NAMES == before


def test_the_name_is_stripped_from_a_command():
    wakeword.add_assistant_name("Nova")
    assert wakeword.strip_wake_phrase("Nova, open YouTube.") == "open YouTube."


def test_waking_by_the_name_never_switches_companion(world, monkeypatch):
    from red import companions
    from test_conversation_loop import Script, conv_app
    from test_voice_app import FakeListener
    script = Script("speech", None)
    app, speaker, overlay, out = conv_app(world, monkeypatch, ["Open my downloads."], script)
    switched = []
    monkeypatch.setattr(companions, "set_active", lambda cid, home=None: switched.append(cid))
    monkeypatch.setattr(companions, "active_id", lambda home=None: "red")
    app.listener = FakeListener(app.handle, "<ctrl>+<alt>+r")
    app.listener.wake_name, app.listener.wake_text = wakeword.ASSISTANT, "Nova"
    app.listener.take_wake_audio = lambda: None
    app.handle("wakeword")
    assert switched == [] and speaker.said[0] == "Opening Downloads."


def test_the_prompt_knows_the_name():
    from red.chat import Chat, CHAT_SYSTEM
    chat = Chat(None, also_called=lambda: "Nova")
    assert "call you Nova" in chat.system()
    assert chat.system().startswith(CHAT_SYSTEM)                  # the fixed part stays first (cache)
    assert "call you" not in Chat(None, also_called=lambda: "").system()
