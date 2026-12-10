"""Vocabulary, speaking while the model writes, interrupting, and several commands in one go."""

import pytest
import threading
from fakes import FakeAsk

from red import __main__ as cli
from red.config import load_settings
from red.router import Router
from voice_support import ANSWER, Broken, StreamingLLM, log_lines, make_app, streaming_app, world  # noqa: F401



def test_vocabulary_has_apps_and_contacts(world):
    home = world["home"]
    (home / "config").mkdir(exist_ok=True)
    (home / "config" / "allowlist.toml").write_text(
        '[apps]\nspotify = ["spotify.exe"]\n', encoding="utf-8")
    (home / "config" / "contacts.toml").write_text(
        '[contacts]\nrahul = "rahul@example.com"\n', encoding="utf-8")
    words = cli.vocabulary(load_settings(home))
    assert "Hey Copilot, Hey Siri, Alexa, OK Google, Gemini, YouTube" in words
    assert "Spotify" in words and "Rahul" in words


def test_vocabulary_starts_with_your_name_and_the_companions(world):
    from red.memory import Memory
    home = world["home"]
    Memory(home).set_name("Aryan")
    words = cli.vocabulary(load_settings(home))
    assert words.startswith("Aryan, Perch, Hey Copilot")           # the others are on the shelf
    assert "Downloads" in words and "Documents" in words


def test_a_broken_allowlist_still_gives_a_vocabulary(world):
    home = world["home"]
    (home / "config").mkdir(exist_ok=True)
    (home / "config" / "allowlist.toml").write_text("[apps\n", encoding="utf-8")
    assert "Hey Copilot" in cli.vocabulary(load_settings(home))


def test_an_answer_is_spoken_while_the_model_is_still_writing(world, monkeypatch, caplog):
    said_first = threading.Event()
    llm = StreamingLLM(ANSWER, wait_for=said_first)
    app, speaker, overlay, record = streaming_app(
        world, monkeypatch, llm, on_say=lambda t: t.startswith("First") and said_first.set())
    with caplog.at_level("INFO"):
        app.handle("wakeword")
    assert llm.waited_ok is True                    # sentence 1 was spoken before sentence 2 was written
    assert speaker.said == ["First sentence here.", "Second sentence here.", "Third one.",
                            "Anything more you want to know about it?"]
    assert any("first word at" in r.getMessage() for r in caplog.records)
    assert len(record.calls) == 2                    # then it listens for more


def test_the_log_and_memory_have_the_whole_answer(world, monkeypatch):
    llm = StreamingLLM(ANSWER)
    app, speaker, overlay, record = streaming_app(world, monkeypatch, llm)
    app.handle("wakeword")
    entry = log_lines(world)[-1]
    assert entry["result"] == ANSWER and entry["tool"] == "answer"
    assert "Third one." in app.chat.history(4) and "Anything more" not in app.chat.history(4)


def test_hey_red_while_talking_stops_and_listens(world, monkeypatch):
    llm = StreamingLLM(ANSWER)
    holder = {}

    def cut_in(text):
        if text.startswith("First"):
            holder["app"].interrupt()                # as the listener would on "Hey Perch"
    app, speaker, overlay, record = streaming_app(world, monkeypatch, llm, "Open my downloads.",
                                                  on_say=cut_in)
    holder["app"] = app
    app.start_listener()
    app.handle("wakeword")
    assert speaker.said[0] == "First sentence here."
    assert "Third one." not in speaker.said and "Anything more you want to know about it?" not in speaker.said
    assert speaker.said[-1] == "Opening Downloads."   # it listened, and ran the next command
    assert app.listener.interrupt_calls[:2] == [True, False]


def test_interrupt_does_nothing_when_red_isnt_talking(world):
    app, speaker, *_ = make_app(world)
    app.interrupt()
    assert app._interrupted is False and not speaker.stopped


# --- several commands in one sentence (docs/archive/plan-v1.md task 9) ----------------------------------

def test_two_commands_run_in_order_and_are_said_together(world):
    world["llm"].replies["check my repos"] = {"tool": "check_repos", "args": {}}
    app, speaker, overlay, asked, out = make_app(world, "Open my downloads and check my repos.")
    app.handle("hotkey")
    assert speaker.said == ["Opening Downloads. 1 of 2 repos needs attention."]
    assert [l["command"] for l in log_lines(world)] == ["Open my downloads", "check my repos"]
    assert len(world["start"].calls) == 1


def test_a_failing_step_stops_the_rest_and_says_which(world):
    world["registry"].add(Broken())
    world["llm"].replies["open Spotfy"] = {"tool": "open_app", "args": {"app": "Spotfy"}}
    app, speaker, *_ = make_app(world, "open Spotfy and open my downloads")
    app.handle("hotkey")
    assert speaker.said == ["Step 1, open Spotfy, didn't work: I couldn't find an app called Spotfy. I stopped there."]
    assert world["start"].calls == []                          # step 2 never ran


def test_no_to_a_risky_step_stops_there(world):
    world["llm"].replies["shut down in 2 hours"] = {"tool": "shutdown", "args": {"minutes": 120}}
    app, speaker, overlay, asked, out = make_app(world, "Open my downloads and shut down in 2 hours",
                                                 answers=("no",))
    app.handle("hotkey")
    assert asked == ["Shut down in 2 hours (at 11:40 PM)?"]
    assert speaker.said[-1] == "Opening Downloads. I didn't do step 2, shut down in 2 hours."
    assert world["runner"].calls == []


def test_typed_run_does_several_commands_too(world, capsys):
    from red.executor import Executor
    world["llm"].replies["check my repos"] = {"tool": "check_repos", "args": {}}
    router = Router(world["registry"], world["llm"])
    executor = Executor(world["registry"], ask=FakeAsk())
    cli._run(router, executor, "Open my downloads and check my repos.")
    printed = capsys.readouterr().out
    assert "Perch: Opening Downloads. 1 of 2 repos needs attention." in printed
    assert printed.count("  -> ") == 2


@pytest.mark.parametrize("done, total, said", [
    ([("a", "Done A.", "ok"), ("b", "Done B", "ok")], 2, "Done A. Done B."),
    ([("a", "Done A.", "ok"), ("b", "No such app.", "error")], 3,
     "Done A. Step 2, b, didn't work: No such app. I stopped there."),
    ([("a", "Cancelled.", "cancelled")], 2, "I stopped at step 1, a, so I didn't do the rest."),
])
def test_steps_reply(done, total, said):
    assert cli.steps_reply(done, total) == said
