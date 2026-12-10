"""The follow-up window: what keeps Red listening, what ends it, answers and their questions."""

import pytest

from red import __main__ as cli
from voice_support import (
    Audio, Broken, CountingTranscriber, Launcher, answer_world, follow_app, make_app, world
)  # noqa: F401


def test_an_action_keeps_listening_for_a_follow_up(world, monkeypatch):
    # Night 2: "open Spotify" ... "and play something" was lost. Now no "Anything else?", but the
    # follow-up window stays open after an action too.
    app, speaker, overlay, record, out = follow_app(world, monkeypatch, "Open my downloads.")
    app.handle("wakeword")
    assert speaker.said == ["Opening Downloads."]
    assert record.timeouts == [{}, {"start_timeout": 7.0}]
    assert overlay.names[-1] == "idle"


def test_perch_answers_whats_up_once_without_a_model_reply(world, monkeypatch):
    app, speaker, _, record, _ = follow_app(world, monkeypatch, "What's up?")
    app.handle("wakeword")
    assert speaker.said == ["I'm good, thanks. How about you?"]
    assert record.calls[1]["start_timeout"] == 20.0


def test_check_in_acknowledges_the_user_and_answers_back(world, monkeypatch):
    app, speaker, _, record, _ = follow_app(
        world, monkeypatch, "How are you doing?", "I'm not fine.", "What about you?")
    app.handle("wakeword")
    assert speaker.said == [
        "I'm good, thanks. How about you?",
        "I'm sorry to hear that. Want to talk about it?",
        "I'm doing well, thanks for asking.",
    ]
    assert [call["start_timeout"] for call in record.calls[1:]] == [20.0, 20.0, 7.0]


@pytest.mark.parametrize("decline", ["No.", "Hmm, no.", "No thanks."])
def test_declining_a_check_in_keeps_listening_for_a_new_request(world, monkeypatch, decline):
    story = "A sparrow found its way home by following the stars."
    world["llm"].replies["Can you tell me a story?"] = {"tool": "none", "args": {"reply": story}}
    app, speaker, _, record, _ = follow_app(
        world, monkeypatch, "I'm not fine.", decline, "Can you tell me a story?")
    app.handle("wakeword")
    assert speaker.said == ["I'm sorry to hear that. Want to talk about it?", story]
    assert record.calls[2]["start_timeout"] == 20.0


def test_explicit_goodbye_after_a_check_in_stops_listening(world, monkeypatch):
    app, speaker, _, record, _ = follow_app(world, monkeypatch, "I'm not fine.", "No, that's all.")
    app.handle("wakeword")
    assert speaker.said == ["I'm sorry to hear that. Want to talk about it?", "Okay."]
    assert len(record.calls) == 2


def test_check_in_checks_a_possible_transcription_error(world, monkeypatch):
    app, speaker, *_ = follow_app(
        world, monkeypatch, "How are you doing?", "I'm not funny.", "What about you?")
    app.handle("wakeword")
    assert speaker.said[1:] == [
        "Did you say you're not doing okay?",
        "I'm doing well, thanks for asking.",
    ]


def test_dictation_starting_during_a_follow_up_discards_the_recording(world, monkeypatch):
    app, speaker, _, record, _ = follow_app(world, monkeypatch, "What's up?", "Hey Perch, open Downloads.")
    from red.conversation import OtherAppGuard

    busy = False
    guard = OtherAppGuard(app.conversation, lambda: None, lambda: None, check=lambda: busy)
    original = app.voice.record

    def record_with_dictation(**kwargs):
        nonlocal busy
        audio = original(**kwargs)
        if kwargs.get("start_timeout"):
            busy = True
            assert guard.tick()
            busy = False
            assert not guard.tick()
        return audio

    monkeypatch.setattr(app.voice, "record", record_with_dictation)
    busy = True
    assert guard.tick()
    app.handle("wakeword")
    assert not record.calls and not speaker.said

    busy = False
    assert not guard.tick()
    app.handle("wakeword")
    assert speaker.said == ["I'm good, thanks. How about you?"]
    assert len(record.calls) == 2
    assert not world["start"].calls


def test_chat_keeps_listening_and_stops_on_silence(world, monkeypatch):
    app, speaker, overlay, record, out = follow_app(world, monkeypatch, "Banana.")
    app.handle("wakeword")
    assert len(speaker.said) == 1                            # the reply, nothing on top
    assert record.timeouts == [{}, {"start_timeout": 7.0}]   # the follow-up waits 7 s for you
    assert overlay.names[-1] == "idle"


def test_says_no_and_red_stops(world, monkeypatch):
    app, speaker, overlay, record, out = follow_app(world, monkeypatch, "Banana.", "No, that's all.")
    app.handle("wakeword")
    assert speaker.said[-1] == "Okay."
    assert len(record.calls) == 2


def test_commands_after_chat_each_keep_the_follow_up_open(world, monkeypatch):
    app, speaker, overlay, record, out = follow_app(
        world, monkeypatch, "Hello.", "Open my downloads.", "Check my repos.")
    app.handle("hotkey")
    assert speaker.said[0].endswith(("What's up?", "What's going on?"))   # hello() by the hour
    assert speaker.said[1:] == ["Opening Downloads.", "1 of 2 repos needs attention."]
    assert len(record.calls) == 4                            # then silence ends it
    assert len(world["start"].calls) == 1


def test_a_failure_keeps_listening_so_you_can_say_it_again(world, monkeypatch):
    world["registry"].add(Broken())
    world["llm"].replies["Open Spotfy."] = {"tool": "open_app", "args": {"app": "Spotfy"}}
    app, speaker, overlay, record, out = follow_app(world, monkeypatch, "Open Spotfy.", "Open my downloads.")
    app.handle("wakeword")
    assert speaker.said == ["I couldn't find an app called Spotfy.", "Opening Downloads."]
    assert len(record.calls) == 3                            # and one more follow-up, silent


def test_the_reply_is_spoken_while_the_follow_through_runs(world, monkeypatch):
    events = []
    world["registry"].add(Launcher(events))
    world["llm"].replies["Open Edge."] = {"tool": "open_app", "args": {"app": "Edge"}}
    app, speaker, *_ = make_app(world, "Open Edge.")
    speaker.say = lambda text, block=True: (events.append(f"said {text}"), speaker.said.append(text))
    app.handle("wakeword")
    assert events[0] == "launched"                      # launched before Perch speaks
    assert sorted(events[1:]) == ["brought to the front", "said Opening Edge."]
    assert app.executor.last_later is None


def test_a_failing_follow_through_is_only_logged(world, monkeypatch):
    class Flaky(Launcher):
        def run(self, app):
            self.finish_later(lambda: 1 / 0)
            return f"Opening {app}."
    world["registry"].add(Flaky([]))
    world["llm"].replies["Open Edge."] = {"tool": "open_app", "args": {"app": "Edge"}}
    app, speaker, *_ = make_app(world, "Open Edge.")
    app.handle("wakeword")
    assert speaker.said == ["Opening Edge."]


@pytest.mark.parametrize("reply, asks", [("Done.", False), ("Which one?", True), ('He said "why?"', True),
                                         ("Opening Edge.", False)])
def test_asks_back(reply, asks):
    assert cli.asks_back(reply) is asks


def test_a_question_in_the_reply_is_not_followed_by_another(world, monkeypatch):
    app, speaker, overlay, record, out = follow_app(world, monkeypatch, "Hello.", "No thanks.")
    app.handle("wakeword")
    assert speaker.said[0].endswith(("What's up?", "What's going on?"))   # hello() by the hour
    assert speaker.said[1:] == ["Okay."]


def test_a_routing_failure_keeps_listening(world, monkeypatch):
    from red.llm import LLMError
    world["llm"].replies["Banana split."] = LLMError("the model is down")
    app, speaker, overlay, record, out = follow_app(
        world, monkeypatch, "Banana split.", "Open my downloads.")
    app.handle("wakeword")
    assert speaker.said == ["Sorry, I didn't understand that. Could you say it another way?",
                            "Opening Downloads."]
    assert len(record.calls) == 3


def test_follow_ups_are_capped(world, monkeypatch):
    texts = ["Banana."] * (cli.MAX_FOLLOW_UPS + 1)   # chat keeps the conversation going
    app, speaker, overlay, record, out = follow_app(world, monkeypatch, *texts, speech_calls=99)
    app.handle("wakeword")
    assert len(record.calls) == cli.MAX_FOLLOW_UPS + 1


def test_goodbye_words_are_only_exits_in_a_follow_up(world, monkeypatch):
    # As the first thing you say, "no" is not an exit: it goes to the router.
    world["llm"].replies["No."] = {"tool": "none", "args": {"reply": "Okay, what would you like?"}}
    app, speaker, overlay, record, out = follow_app(world, monkeypatch, "No.", speech_calls=1)
    app.handle("wakeword")
    assert speaker.said == ["Okay, what would you like?"]


def test_go_away_ends_the_conversation_at_once(world, monkeypatch):
    app, speaker, overlay, record, out = follow_app(world, monkeypatch, "Fuck off from here.", speech_calls=1)
    app.handle("wakeword")
    assert speaker.said == ["That's not very nice. I'll leave you alone."]
    assert len(record.calls) == 1                     # no "Anything else?"


def test_go_away_in_a_follow_up(world, monkeypatch):
    app, speaker, overlay, record, out = follow_app(
        world, monkeypatch, "Banana.", "Just go from here, I don't need your help.")
    app.handle("wakeword")
    assert speaker.said[-1] == 'Okay. Say "Hey Perch" when you need me.'
    assert len(record.calls) == 2


def test_the_pause_check_transcript_is_used_once(world, caplog):
    transcriber = CountingTranscriber("Open my downloads.")
    app, speaker, *_ = make_app(world, transcriber=transcriber)
    clip = Audio(16000)

    def record(**kw):
        assert kw["is_complete"](clip) is True      # "Open my downloads." sounds finished
        return clip
    app.voice.record = record
    with caplog.at_level("INFO", logger="red"):
        app.handle("wakeword")
    assert speaker.said == ["Opening Downloads."]
    assert transcriber.calls == 1                    # not transcribed a second time
    assert any("Timing 'Open my downloads.' -> open_folder" in r.message for r in caplog.records)


def test_an_unfinished_pause_check_is_transcribed_again(world):
    transcriber = CountingTranscriber("Open my", "Open my downloads.")
    app, speaker, *_ = make_app(world, transcriber=transcriber)

    def record(**kw):
        # "Open my" is unfinished: A2g waits the longer spell (a number), not the quick pause.
        assert kw["is_complete"](Audio(8000)) == app.settings.unfinished_wait_seconds
        return Audio(16000)                               # more audio came after
    app.voice.record = record
    app.handle("wakeword")
    assert speaker.said == ["Opening Downloads."] and transcriber.calls == 2


def test_filler_runs_nothing_and_listens_once_more(world, monkeypatch):
    # 22:26 in the log: "you know" went to the answer tool.
    app, speaker, overlay, record, out = follow_app(world, monkeypatch, "you know", "Open my downloads.")
    app.handle("wakeword")
    assert speaker.said == ["Opening Downloads."]          # nothing said for "you know"
    assert record.timeouts == [{}, {"start_timeout": 7.0}, {"start_timeout": 7.0}]


def test_filler_in_a_follow_up_just_ends(world, monkeypatch):
    app, speaker, overlay, record, out = follow_app(world, monkeypatch, "Banana.", "hmm", "Open my downloads.")
    app.handle("wakeword")
    assert len(speaker.said) == 1 and len(record.calls) == 2
    assert world["start"].calls == []


def test_quiet_perch_answers_once_and_keeps_listening(world, monkeypatch):
    monkeypatch.delenv("RED_CHATTINESS", raising=False)
    answer_world(world)
    app, speaker, _, record, _ = follow_app(world, monkeypatch, "How tall is Everest?")
    app.handle("wakeword")
    assert speaker.said == ["Mount Everest is 8,849 metres tall."]
    assert record.timeouts == [{}, {"start_timeout": 7.0}]


def test_an_answer_asks_if_you_want_more_and_keeps_listening(world, monkeypatch):
    monkeypatch.setenv("RED_CHATTINESS", "friendly")
    answer_world(world)
    app, speaker, overlay, record, out = follow_app(world, monkeypatch, "How tall is Everest?")
    app.handle("wakeword")
    assert speaker.said == ["Mount Everest is 8,849 metres tall. Anything more you want to know about it?"]
    assert record.timeouts == [{}, {"start_timeout": 7.0}]     # listened for the answer, then silence
    assert overlay.names[-1] == "idle"


def test_the_follow_up_question_is_never_the_same_twice_in_a_row(world, monkeypatch):
    monkeypatch.setenv("RED_CHATTINESS", "friendly")
    answer_world(world)
    app, speaker, overlay, record, out = follow_app(
        world, monkeypatch, "How tall is Everest?", "And K2?", "What about Kangchenjunga?")
    app.handle("wakeword")
    questions = [s.removeprefix("Mount Everest is 8,849 metres tall. ") for s in speaker.said]
    assert len(questions) == 3 and all(q in cli.FOLLOW_UP_QUESTIONS for q in questions)
    assert questions[0] == "Anything more you want to know about it?"
    assert all(a != b for a, b in zip(questions, questions[1:]))


def test_an_answer_that_already_asks_gets_no_second_question(world, monkeypatch):
    answer_world(world, reply="Do you mean the mountain or the film?")
    app, speaker, overlay, record, out = follow_app(world, monkeypatch, "How tall is Everest?")
    app.handle("wakeword")
    assert speaker.said == ["Do you mean the mountain or the film?"]
    assert len(record.calls) == 2


@pytest.mark.parametrize("bye", ["No.", "That's it.", "Not really.", "Nope, that's all."])
def test_no_after_the_question_ends_it(world, monkeypatch, bye):
    answer_world(world)
    app, speaker, overlay, record, out = follow_app(world, monkeypatch, "How tall is Everest?", bye)
    app.handle("wakeword")
    assert speaker.said[-1] == "Okay."
    assert len(record.calls) == 2


def test_a_failed_answer_has_no_follow_up_question(world, monkeypatch):
    answer_world(world, reply=None)
    app, speaker, overlay, record, out = follow_app(world, monkeypatch, "How tall is Everest?")
    app.handle("wakeword")
    assert speaker.said == ["I couldn't find that."]


def test_an_action_after_an_answer_keeps_listening_too(world, monkeypatch):
    answer_world(world)
    app, speaker, overlay, record, out = follow_app(
        world, monkeypatch, "How tall is Everest?", "Open my downloads.", "Check my repos.")
    app.handle("wakeword")
    assert speaker.said[1:] == ["Opening Downloads.", "1 of 2 repos needs attention."]
    assert len(record.calls) == 4


def test_the_conversation_remembers_the_answer_without_the_question(world, monkeypatch):
    answer_world(world)
    app, speaker, overlay, record, out = follow_app(world, monkeypatch, "How tall is Everest?")
    app.handle("wakeword")
    assert "Anything more" not in app.chat.history(4)
