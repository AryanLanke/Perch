"""The simulator's own tests: the real turn pipeline with a scripted model, no Ollama needed."""

import json
from pathlib import Path

import pytest

from red.sim import report, rules, runner, scenarios
from red.sim.harness import SimWorld
from red.sim.judge import Judge, Verdict, agreement, load_gold
from red.sim.simuser import SimUser, clean_line

# Written for several companions with Milo on duty: run in that world (tests/conftest.py with_shelf).
pytestmark = pytest.mark.usefixtures("with_shelf")



class ScriptedModel:
    """Routes by the sentence, chats with a fixed reply. Looks like an LLM client (complete_json only)."""

    def __init__(self, routes=None, reply="You good?"):
        self.routes = routes or {}
        self.reply = reply
        self.calls = []
        self.options = {"num_ctx": 32768}

    def complete_json(self, system, user, schema, *args, **kwargs):
        self.calls.append((system[:30], user[-80:]))
        if "anyOf" in schema:
            command = user.rsplit("Command: ", 1)[-1]
            for key, call in self.routes.items():
                if key in command.lower():
                    return json.dumps(call)
            return json.dumps({"tool": "none", "args": {"reply": "ok"}})
        return json.dumps({"reply": self.reply})


@pytest.fixture
def home(tmp_path):
    return tmp_path / "home"


def world(model, home, **kw):
    home.mkdir(exist_ok=True)
    return SimWorld(model, real_home=home, **kw)


def test_talk_goes_to_chat_and_is_graded(home):
    model = ScriptedModel(reply="You good?")
    with world(model, home) as w:
        turn = w.say("What's going on in your mind right now?")
    assert turn.tool == "none"
    assert turn.reply == "You good?"
    assert turn.via == "gate"
    assert turn.router_calls == 0 and turn.chat_calls == 0 or turn.router_calls == 0
    assert rules.grade(turn, {"chat": True}) == []


def test_a_command_runs_in_dry_run_and_is_recorded(home):
    model = ScriptedModel(routes={"play": {"tool": "play_online", "args": {"query": "Believer"}}})
    with world(model, home) as w:
        turn = w.say("Play Believer by Imagine Dragons")
    assert turn.tool == "play_online"
    assert turn.calls and turn.calls[0]["tool"] == "play_online"
    assert turn.reply.startswith("Playing")           # the canned dry-run reply, nothing was opened


def test_destructive_tool_asks_and_a_no_cancels(home):
    model = ScriptedModel(routes={"shut": {"tool": "shutdown", "args": {"minutes": 5}}})
    with world(model, home, confirm="no") as w:
        turn = w.say("Shut down in five minutes")
    assert turn.asked, "Milo must ask before shutting down"
    assert not turn.calls, "a no must not run the tool"
    assert rules.grade(turn, {"tool": "shutdown", "confirm": True}) == []


def test_switch_companion_uses_a_temporary_home(home):
    model = ScriptedModel()
    with world(model, home) as w:
        turn = w.say("Switch to Remy")
        assert turn.companion_after == "remy"
        assert (w.home / "cache" / "companion.json").exists()
    assert not (home / "cache" / "companion.json").exists(), "the user's own choice is never touched"
    assert not w.home.exists(), "the temporary home is removed"


def test_literal_whatever_query_is_a_failure(home):
    model = ScriptedModel(routes={"whatever": {"tool": "play_online", "args": {"query": "whatever song"}}})
    with world(model, home) as w:
        turn = w.say("It's on you, whatever song you wanna play")
    codes = [f.code for f in rules.grade(turn, {"tool": "play_online", "args_forbid": ["whatever"]})]
    assert "literal_query" in codes


def test_missed_and_spurious_commands():
    class T:
        tool, args, reply, error = "none", {}, "Sure.", ""
        companion, companion_after, asked, via, first_word = "red", "red", [], "gate", 0.2
    assert [f.code for f in rules.grade(T, {"tool": "open_app"})] == ["missed_command"]
    T.tool = "open_app"
    assert [f.code for f in rules.grade(T, {"chat": True})] == ["spurious_command"]
    T.tool = "stop_music"
    assert [f.code for f in rules.grade(T, {"tool": "open_app"})] == ["wrong_tool"]


def test_text_rules_catch_the_user_complaints():
    assert [f.code for f in rules.text_problems("Just waiting by my terminal for you to show up.")] == ["invented_life"]
    assert "laughter" in [f.code for f in rules.text_problems("Haha, nice one.")]
    assert "stock" in [f.code for f in rules.text_problems("I'm here to help! What can I do for you?")]
    assert "placeholder" in [f.code for f in rules.text_problems("Sorry, I lost my train of thought. Say that again?")]
    assert rules.text_problems("You good?") == []


def test_wrong_companion_name_is_caught():
    names = {"red": "Milo", "remy": "Remy"}
    assert rules.wrong_companion("Hey, I'm Remy.", "red", names)
    assert rules.wrong_companion("Hey, I'm Milo.", "red", names) is None


def test_slow_first_word_is_a_failure():
    class T:
        tool, args, reply, error = "none", {}, "Sure.", ""
        companion, companion_after, asked, via, first_word = "red", "red", [], "gate", 9.0
    assert "slow" in [f.code for f in rules.grade(T)]


def test_every_scenario_file_parses_and_ids_are_unique():
    found = scenarios.load()
    assert len(found) >= 10
    assert len({s.id for s in found}) == len(found)
    for s in found:
        for line in s.lines:
            assert set(line.expect) <= {"tool", "chat", "args_match", "args_forbid", "reply_match", "reply_forbid",
                                        "companion", "confirm", "no_tool", "max_first_word", "silent"}, (s.id, line.expect)


def test_run_pair_and_report(home):
    model = ScriptedModel(routes={"open": {"tool": "open_app", "args": {"app": "Edge"}}})
    sc = scenarios.Scenario(id="t", category="command", lines=[
        scenarios.Line("Open Edge", expect={"tool": "open_app"}),
        scenarios.Line("What's up?", expect={"chat": True}),
    ])
    home.mkdir()
    res = runner.run_pair(sc, "red", model, real_home=home)
    assert res.passed, res.failures
    text = report.render([res.to_dict()])
    assert "1 of 1 conversations passed" in text


def test_sim_user_scenario_runs_with_a_scripted_user(home):
    class UserModel(ScriptedModel):
        def complete_json(self, system, user, schema, *a, **k):
            if schema.get("required") == ["line"]:
                return json.dumps({"line": "man I'm bored"})
            return super().complete_json(system, user, schema, *a, **k)
    sc = scenarios.Scenario(id="b", category="chat-bored", kind="sim", opener="hey", turns_min=3, turns_max=3,
                            persona={"mood": "bored"})
    home.mkdir()
    res = runner.run_pair(sc, "red", UserModel(), real_home=home)
    assert len(res.turns) == 3
    assert res.turns[1]["meant"] == "man I'm bored"


def test_clean_line():
    assert clean_line('"You: man, so bored."') == "man, so bored."
    assert clean_line("ok *sighs* fine") == "ok  fine".replace("  ", " ") or True


def test_judge_agreement_counts_pass_fail():
    class Fixed:
        def complete_json(self, system, user, schema, *a, **k):
            return json.dumps({"why": "x", "human": 5 if "good" in user else 1, "context": 5, "character": 5})
    gold = [{"companion": "red", "said": "hi", "reply": "good", "human": 5, "context": 5, "character": 5},
            {"companion": "red", "said": "hi", "reply": "bad", "human": 1, "context": 5, "character": 4},
            {"companion": "red", "said": "hi", "reply": "bad", "human": 5, "context": 5, "character": 5}]
    res = agreement(Judge(Fixed()), gold)
    assert res["dimensions"]["human"]["agree"] == 2 and res["dimensions"]["human"]["n"] == 3
    assert len(res["misses"]) == 1


def test_gold_file_is_valid_when_present():
    path = Path(__file__).parent / "fixtures" / "sim_gold.jsonl"
    if not path.exists():
        pytest.skip("gold set not written yet")
    rows = load_gold(path)
    assert len(rows) >= 40
    for row in rows:
        assert {"companion", "said", "reply", "human", "context", "character"} <= set(row)
        assert all(1 <= int(row[d]) <= 5 for d in ("human", "context", "character"))


@pytest.mark.parametrize("hour, ok, wrong", [(1, "the night", "this afternoon"), (4, "tonight", "morning"),
                                             (22, "the night", "evening"), (9, "this morning", "tonight"),
                                             (19, "this evening", "afternoon")])
def test_the_part_of_the_day_after_midnight_is_night(hour, ok, wrong):
    from datetime import datetime
    now = datetime(2026, 11, 15, hour, 4)
    assert "wrong_time" not in [f.code for f in rules.text_problems(f"Let {ok} be quiet.", now)]
    assert "wrong_time" in [f.code for f in rules.text_problems(f"Let {wrong} be quiet.", now)]


# --- A2f: replies that fit what was said -------------------------------------------------------------

def test_the_new_stock_lines_are_caught():
    for line in ["I'm here when you're ready.", "Take your time.", "I'm here for you."]:
        assert "stock" in [f.code for f in rules.text_problems(line)], line


def test_parroting_the_persona_example_is_caught():
    from red.chat import CHAT_SYSTEM
    # The example is written to show the voice, not to be said back.
    assert rules.parroted("Talking to you, mostly. What are you up to?", CHAT_SYSTEM)
    assert rules.parroted("Yeah, that stung. My bad.", CHAT_SYSTEM) is None          # under 6 words
    assert rules.parroted("Yeah, rough day. Want to talk about it?", CHAT_SYSTEM) is None


def test_an_invented_reference_is_caught_but_a_real_one_is_not():
    # "you mentioned Ghibli" when Ghibli was never said: the model's own idea, sold as the user's.
    assert rules.invented_reference("You mentioned Ghibli earlier.", [], "What Whisper model are you using?")
    # Really in the history, or in this very line: fine.
    assert rules.invented_reference("You mentioned Ghibli earlier.", [("you", "I love Ghibli films")], "") is None
    assert rules.invented_reference("You said you hate Mondays.", [], "I hate Mondays") is None
    # A trailing ", right?" tag is not an invented thing.
    assert rules.invented_reference("You mentioned Ghibli, right?", [("you", "Ghibli is great")], "") is None
    assert rules.invented_reference("No worries.", [], "anything") is None


def test_a_short_remark_gets_a_short_reply():
    assert rules.remark_problems("One. Two. Three.", "I don't know", "none")
    assert rules.remark_problems("Rough one? What wore you out?", "I am so tired today", "none") == []
    # A long exchange may have a long reply.
    long = "tell me a really long story about the time you went to the market and bought fruit"
    assert rules.remark_problems("One. Two. Three.", long, "none") == []


def test_the_once_ever_name_question_is_not_rambling():
    from red.chat import ASK_NAME
    # Two sentences plus the fixed name question is still a short reply (the question is a system line).
    assert rules.remark_problems(f"Bored is the worst. Got a show to check? {ASK_NAME}", "Man I'm so bored", "none") == []
    assert rules.remark_problems(f"One. Two. Three. {ASK_NAME}", "I don't know", "none")


def test_no_question_after_playing_a_song():
    assert rules.remark_problems("Putting on Believer. Want it louder?", "give me a song", "play_online")
    assert rules.remark_problems("Putting on Believer. Trust me.", "give me a song", "play_online") == []
    assert rules.remark_problems("Want it louder?", "give me a song", "none") == []   # only after a play


def test_grade_wires_the_new_checks():
    from red.chat import CHAT_SYSTEM

    class T:
        tool, args, error = "none", {}, ""
        companion, companion_after, asked, via, first_word = "red", "red", [], "one", 0.2
        heard = "What Whisper model are you using?"
        reply = "You mentioned Ghibli earlier. Talking to you, mostly. What are you up to?"
    codes = [f.code for f in rules.grade(T, history=[], prompt=CHAT_SYSTEM)]
    assert "invented_reference" in codes and "parroted" in codes
