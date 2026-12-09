"""Talk that goes straight to chat, reading the chat prompt ahead, and cleaned-up fillers."""

import threading

from red.config import load_settings
from voice_support import FakeListener, TalkLLM, log_lines, make_app, world  # noqa: F401


def test_talk_goes_straight_to_chat_without_the_router(world, monkeypatch):
    monkeypatch.setenv("RED_CHAT_FIRST", "on")
    world["llm"] = TalkLLM()
    app, speaker, _, _, _ = make_app(world, "You're crazy.", settings=load_settings(world["home"]))
    app.handle("hotkey")
    calls = [c for c in world["llm"].calls if c != "prime"]
    assert calls == ["chat"]                              # one model call, not route + chat
    assert speaker.said == ["Rude. What did I do?"]
    assert log_lines(world)[0]["tool"] == "none"


def test_a_command_still_goes_to_the_router_with_chat_first_on(world, monkeypatch):
    monkeypatch.setenv("RED_CHAT_FIRST", "on")
    world["llm"] = TalkLLM()
    app, speaker, _, _, _ = make_app(world, "Shut down in 2 hours.", settings=load_settings(world["home"]))
    app.handle("hotkey")
    assert "chat" not in world["llm"].calls[:1]           # the router (or its fast path), never chat
    assert log_lines(world)[0]["tool"] == "shutdown"


def test_waking_reads_the_chat_prompt_ahead_once_a_minute(world, monkeypatch):
    monkeypatch.setenv("RED_CHAT_FIRST", "on")
    world["llm"] = TalkLLM()
    app, *_ = make_app(world, "You're crazy.", "You're a nerd.", settings=load_settings(world["home"]))
    started = []
    monkeypatch.setattr(app.chat, "prime", lambda: started.append(1))
    app.handle("hotkey")
    app.handle("hotkey")                                  # within a minute: no second read-ahead
    for t in threading.enumerate():
        if t.name == "red-prime":
            t.join(2)
    assert started == [1]


def test_the_listener_gets_the_mic_shortcut_state_file_and_sound(world):
    app, *_ = make_app(world)
    app.start_listener()
    kw = FakeListener.instances[-1].kwargs
    from red.listener import normalize_hotkey
    assert normalize_hotkey(kw["mute_hotkey"]) == "<ctrl>+<alt>+m"
    assert kw["mic_state"] == app.settings.cache_dir / "mic.json"
    assert "mute_sound" in kw


def test_fillers_and_self_corrections_are_cleaned_before_anything_runs(world):
    app, speaker, *_ = make_app(world, "Um, open my documents, no wait, open my downloads.")
    app.handle("wakeword")
    assert speaker.said == ["Opening Downloads."]
