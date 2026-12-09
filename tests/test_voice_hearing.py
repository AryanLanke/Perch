"""Hearing: asking when unsure, context for Whisper, and the quiet-microphone line."""

import json
import numpy as np

from red import __main__ as cli
from red.config import load_settings
from voice_support import HearingTranscriber, make_app, misheard_uploads, world  # noqa: F401


def test_an_unsure_word_is_asked_about_and_the_answer_puts_it_right(world):
    ears = HearingTranscriber(misheard_uploads(), "Downloads.")
    app, speaker, _overlay, _asked, _out = make_app(world, transcriber=ears)
    app.handle("hotkey")
    assert speaker.said == ["Did you say “uploads”, or “downloads”?"]
    assert world["start"].calls == []                      # nothing done on a guess
    app.handle("hotkey")
    assert speaker.said[-1] == "Opening Downloads." and len(world["start"].calls) == 1
    label = json.loads((world["settings"].logs_dir / "heard-fixes.jsonl").read_text(encoding="utf-8"))
    assert label["heard"] == "Open my uploads." and label["meant"] == "Open my downloads."


def test_a_plain_no_asks_once_more_and_the_repeat_is_taken_as_said(world):
    ears = HearingTranscriber(misheard_uploads(), "No.", misheard_uploads())
    app, speaker, *_ = make_app(world, transcriber=ears)
    world["llm"].replies["Open my uploads."] = {"tool": "none", "args": {"reply": "Which folder is that?"}}
    app.handle("hotkey")
    app.handle("hotkey")
    assert speaker.said[-1] == "Say it once more?"
    app.handle("hotkey")                                    # the same doubt again: not asked twice
    assert speaker.said[-1] == "Which folder is that?"


def test_yes_keeps_the_sentence_as_heard(world):
    ears = HearingTranscriber(misheard_uploads(), "Yes.")
    app, speaker, *_ = make_app(world, transcriber=ears)
    world["llm"].replies["Open my uploads."] = {"tool": "none", "args": {"reply": "Which folder is that?"}}
    app.handle("hotkey")
    app.handle("hotkey")
    assert speaker.said[-1] == "Which folder is that?"
    assert not (world["settings"].logs_dir / "heard-fixes.jsonl").exists()   # heard right: no label


def test_an_answer_long_after_the_question_is_a_new_sentence(world):
    ears = HearingTranscriber(misheard_uploads(), "Banana.")
    app, speaker, *_ = make_app(world, transcriber=ears)
    app.handle("hotkey")
    d, at = app._unsure
    app._unsure = (d, at - cli.UNSURE_ANSWER_SECONDS - 1)
    app.handle("hotkey")
    assert speaker.said[-1] == "What should I do?"         # "Banana." as said, not "Open my Banana."


def test_ask_when_unsure_off_never_asks(world, monkeypatch):
    monkeypatch.setenv("RED_ASK_WHEN_UNSURE", "off")
    ears = HearingTranscriber(misheard_uploads())
    app, speaker, *_ = make_app(world, transcriber=ears, settings=load_settings(world["home"]))
    world["llm"].replies["Open my uploads."] = {"tool": "none", "args": {"reply": "Which folder is that?"}}
    app.handle("hotkey")
    assert speaker.said == ["Which folder is that?"]


# --- hearing in context (A2e2, docs/archive/plan-v1.md A2e step 6) ------------------------------------------

def test_the_question_red_asked_helps_whisper_hear_the_answer(world):
    ears = HearingTranscriber(misheard_uploads(), "Downloads.")
    app, speaker, *_ = make_app(world, transcriber=ears)
    app.handle("hotkey")
    app.handle("hotkey")
    assert ears.contexts[0] is None                        # nothing said yet
    assert ears.contexts[-1] == "Did you say “uploads”, or “downloads”?"


def test_a_line_said_long_ago_is_not_context(world):
    ears = HearingTranscriber("Open my downloads.", "Open my documents.")
    app, speaker, *_ = make_app(world, transcriber=ears)
    app.handle("hotkey")
    app._spoke_at -= cli.CONTEXT_SECONDS + 1
    app.handle("hotkey")
    assert ears.contexts == [None, None]


def test_hearing_in_context_off(world, monkeypatch):
    monkeypatch.setenv("RED_HEAR_IN_CONTEXT", "off")
    ears = HearingTranscriber(misheard_uploads(), "Downloads.")
    app, speaker, *_ = make_app(world, transcriber=ears, settings=load_settings(world["home"]))
    app.handle("hotkey")
    app.handle("hotkey")
    assert ears.contexts == [None, None]


def test_a_transcriber_without_hear_gets_the_context_too(world):
    app, speaker, *_ = make_app(world, "Open my downloads.", "Open my documents.")
    app.handle("hotkey")
    app.handle("hotkey")
    assert app.voice.transcriber.contexts == [None, "Opening Downloads."]


# --- the microphone level (A2e2, docs/archive/plan-v1.md A2e step 7) ---------------------------------------

def test_a_quiet_microphone_is_mentioned_once_after_a_reply(world):
    from red import mic_level
    n = mic_level.RECENT
    app, speaker, *_ = make_app(world, *(["Open my downloads."] * (n + 1)))
    quiet = (np.sin(np.arange(16000) / 5.0) * 0.05).astype(np.float32)
    app.voice.record = lambda **kw: quiet
    for _ in range(n + 1):
        app.handle("hotkey")
    assert speaker.said.count(mic_level.ADVICE) == 1
    assert speaker.said[-3:] == ["Opening Downloads.", mic_level.ADVICE, "Opening Downloads."]


def test_a_good_microphone_is_never_mentioned(world):
    from red import mic_level
    n = mic_level.RECENT
    app, speaker, *_ = make_app(world, *(["Open my downloads."] * n))
    app.voice.record = lambda **kw: (np.sin(np.arange(16000) / 5.0) * 0.4).astype(np.float32)
    for _ in range(n):
        app.handle("hotkey")
    assert mic_level.ADVICE not in speaker.said


def test_a_transcriber_without_hear_never_asks(world):
    app, speaker, *_ = make_app(world, "Open my downloads.")
    app.handle("hotkey")
    assert speaker.said == ["Opening Downloads."]
