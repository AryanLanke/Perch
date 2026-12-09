"""The one call (red/understand.py): talk or a tool in one streamed reply, the conversation as turns."""

import json
import re

import pytest

from red import llm as llm_mod
from red.chat import Chat
from red.config import load_settings
from red.router import Router, RouteError
from red.speech import FIRST_CLAUSE, sentences, speaking_to
from red.tool_lines import BRIEF
from red.tools.base import Tool, ToolRegistry
from red.understand import (OneCall, SAY, TOOL_HINT, handles, reserve_context, rules_part,
                            say_option)
from test_voice_app import log_lines, make_app, world  # noqa: F401  (a fixture)


class OpenUrl(Tool):
    name = "open_url"
    description = "Open a website."
    args_schema = {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"],
                   "additionalProperties": False}

    def run(self, url):
        return f"Opening {url}."


class PlayOnline(Tool):
    name = "play_online"
    description = "Play a song or video on YouTube."
    args_schema = {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"],
                   "additionalProperties": False}

    def run(self, query):
        return f"Playing {query}."


class OneLLM:
    """Answers the one call: maps the sentence after "The user says: " to what the model writes.

    Records every call (system, user, schema, history), and counts requests like the real clients.
    """

    def __init__(self, script, *, pieces=4, stream=True):
        self.script = script
        self.calls = []
        self.requests = 0
        self.options = {"num_ctx": 8192}
        self._pieces = pieces
        if not stream:
            self.stream_json = None
            del self.stream_json

    def _written(self, system, user, schema, history):
        self.requests += 1
        self.calls.append({"system": system, "user": user, "schema": schema, "history": list(history or [])})
        m = re.search(r"The user says: (.*?)(?:\n\(|$)", user, re.S)
        said = m.group(1).strip() if m else user
        reply = self.script.get(said, {SAY: "Hm."})
        return reply if isinstance(reply, str) else json.dumps(reply)

    def complete_json(self, system, user, schema, temperature=0.0, max_tokens=None, history=None):
        return self._written(system, user, schema, history)

    def stream_json(self, system, user, schema, temperature=0.0, max_tokens=None, history=None):
        text = self._written(system, user, schema, history)
        size = max(1, len(text) // self._pieces)
        for i in range(0, len(text), size):
            yield text[i:i + size]


class Stream:
    def __init__(self):
        self.said, self.cancelled = [], False

    def say(self, text):
        self.said.append(text)


def make_one(script, **kwargs):
    llm = OneLLM(script, **kwargs)
    router = Router(ToolRegistry([OpenUrl(), PlayOnline()]), llm)
    chat = Chat(llm)
    return chat.bind_router(router), chat, llm


# --- the prompt and the schema -------------------------------------------------------------

def test_the_schema_is_say_or_a_real_tool_never_none():
    one, _, _ = make_one({})
    names = [o["properties"].get("tool", {}).get("const") for o in one.full_schema["anyOf"]]
    assert names == [None, "open_url", "play_online"]
    assert one.full_schema["anyOf"][0] == say_option()
    assert one.say_schema == say_option()


def test_the_system_prompt_has_the_chat_rules_then_the_tools_and_no_reply_json_line():
    from red.chat import CHAT_SYSTEM
    one, chat, _ = make_one({})
    system = one.system()
    assert "Reply with JSON only" not in system
    assert system.startswith(rules_part(CHAT_SYSTEM))
    assert system.rstrip().endswith('{"say": "Rough one? What wore you out?"}')
    # The short line (red/tool_lines.py), not the router's: the long ones are 4,000 tokens read cold
    assert f"- open_url: {BRIEF['open_url']} args: url*" in system
    assert "args: url* (string)" not in system
    assert one.system() == system            # the same text every turn: Ollama keeps it cached


# --- talk ------------------------------------------------------------------------------------

def test_talk_is_spoken_as_it_is_written_and_remembered():
    one, chat, llm = make_one({"What are you up to?": {SAY: "[happy] Talking to you, mostly. What about you?"}})
    stream = Stream()
    with speaking_to(stream):
        got = one.understand("What are you up to?", tools=False)
    assert got.is_talk and got.streamed
    assert stream.said == ["Talking to you, mostly.", "What about you?"]
    assert got.text == "Talking to you, mostly. What about you?"
    assert list(chat.turns)[-2:] == [("User", "What are you up to?"), ("Milo", got.text)]
    assert llm.calls[0]["schema"] == say_option()          # the gate said talk: only talk allowed
    assert TOOL_HINT not in llm.calls[0]["user"]


def test_talk_without_a_stream_is_returned_for_the_caller_to_say():
    one, _, _ = make_one({"hi": {SAY: "[happy] Hey. What's up?"}}, stream=False)
    got = one.understand("hi")
    assert got.is_talk and not got.streamed
    assert got.text == "Hey. What's up?"


def test_a_server_that_ignores_the_schema_and_writes_none_still_talks():
    one, _, _ = make_one({"hi": {"tool": "none", "args": {"reply": "Hey there."}}}, stream=False)
    got = one.understand("hi")
    assert got.is_talk and got.text == "Hey there."


# --- tools -----------------------------------------------------------------------------------

def test_a_tool_call_is_parsed_and_checked_and_nothing_is_spoken():
    one, _, llm = make_one({"play some lofi": {"tool": "play_online", "args": {"query": "lofi"}}})
    stream = Stream()
    with speaking_to(stream):
        got = one.understand("play some lofi")
    assert got.route.tool == "play_online" and got.route.args == {"query": "lofi"}
    assert stream.said == []
    assert llm.calls[0]["schema"] == one.full_schema
    assert llm.calls[0]["user"].endswith(f"The user says: play some lofi\n({TOOL_HINT})")


def test_a_bare_song_by_its_artist_gets_the_play_hint_and_talk_about_a_book_does_not():
    from red.understand import SONG_HINT
    one, _, llm = make_one({})
    with speaking_to(Stream()):
        one.understand("Blink Crazy by Lisa Raffin")
        one.understand("I just finished The Hobbit by Tolkien")
    assert llm.calls[0]["user"].endswith(f"\n({SONG_HINT})")
    assert llm.calls[1]["user"].endswith(f"\n({TOOL_HINT})")
    assert llm.calls[0]["system"] == llm.calls[1]["system"]      # the hint never touches the cached prompt


def test_the_turn_message_is_the_sentence_then_short_notes_the_system_prompt_explains(monkeypatch):
    one, chat, llm = make_one({})
    monkeypatch.setattr(chat, "_facts", lambda said: ["My cat is called Miso."])
    monkeypatch.setattr(chat, "_now", lambda: __import__("datetime").datetime(2026, 11, 14, 20, 5))
    with speaking_to(Stream()):
        one.understand("what time is it, and how's my cat", tools=True)
    user = llm.calls[0]["user"]
    assert user == ("The user says: what time is it, and how's my cat\n(They told you: My cat is called Miso.)\n"
                    "(It's Saturday 8:05 PM for them.)\n(Tool if asked.)")
    system = one.system()
    for note in ("(Tool if asked.)", "(They told you: ...)", "(A thought of yours: ...)", "for them.)"):
        assert note in system


def test_a_feeling_tag_never_reaches_a_tools_args():
    one, _, _ = make_one({"play lofi": {"tool": "play_online", "args": {"query": "[happy] lofi"}}})
    assert one.understand("play lofi").route.args == {"query": "lofi"}


def test_an_unknown_tool_or_bad_args_raise_route_error():
    one, _, _ = make_one({"x": {"tool": "shutdown", "args": {}}, "y": {"tool": "open_url", "args": {}}})
    with pytest.raises(RouteError):
        one.understand("x")
    with pytest.raises(RouteError):
        one.understand("y")


# --- the conversation as turns ---------------------------------------------------------------

def test_each_turn_only_adds_to_the_last_so_the_cache_stays_good():
    script = {"hi": {SAY: "Hey. What's up?"}, "play lofi": {"tool": "play_online", "args": {"query": "lofi"}},
              "thanks": {SAY: "Any time."}}
    one, chat, llm = make_one(script)
    with speaking_to(Stream()):
        one.understand("hi")
        one.understand("play lofi")
    chat.remember("play lofi", "Playing lofi.")             # what VoiceApp does after the tool ran
    with speaking_to(Stream()):
        one.understand("thanks")
    first, second, third = llm.calls
    sent = lambda call: call["history"] + [{"role": "user", "content": call["user"]}]   # noqa: E731
    assert second["history"][:1] == sent(first)            # the first turn, exactly as sent
    assert second["history"][1]["role"] == "assistant"
    assert second["history"][1]["content"] == json.dumps({SAY: "Hey. What's up?"})   # exactly as written
    assert third["history"][:3] == sent(second)
    assert third["system"] == first["system"]
    assert third["user"].startswith('Since your last reply: the tool ran and you said: "Playing lofi."')
    assert one.notes == []


def test_things_said_outside_the_call_become_a_note_for_the_next_turn():
    one, chat, llm = make_one({"hi": {SAY: "Hey."}})
    chat.remember("what time is it", "It's 3 PM.")             # the fast path answered this one
    with speaking_to(Stream()):
        one.understand("hi")
    assert llm.calls[0]["user"].startswith(
        'Since your last reply: they said "what time is it" and you answered "It\'s 3 PM.".')


def test_the_model_never_sees_its_own_talk_twice():
    one, chat, llm = make_one({"hi": {SAY: "Hey."}, "ok": {SAY: "Cool."}})
    with speaking_to(Stream()):
        one.understand("hi")
        one.understand("ok")
    assert "Since your last reply" not in llm.calls[1]["user"]


def test_a_quiet_spell_starts_a_fresh_conversation():
    now = [0.0]
    llm = OneLLM({"hi": {SAY: "Hey."}})
    chat = Chat(llm, clock=lambda: now[0])
    one = chat.bind_router(Router(ToolRegistry([OpenUrl()]), llm))
    with speaking_to(Stream()):
        one.understand("hi")
    now[0] = 11 * 60
    chat.remember("later", "Hi again.")
    assert one.thread == []


def test_a_long_conversation_drops_its_older_half_at_once():
    one, _, llm = make_one({})
    from red.understand import CHARS_PER_TOKEN, REPLY_ROOM
    llm.options["num_ctx"] = 4096
    system_tokens = len(one.system()) / CHARS_PER_TOKEN
    room = 4096 - REPLY_ROOM - system_tokens
    turns = int(room * CHARS_PER_TOKEN / 400) + 4
    for i in range(turns):
        one.thread += [{"role": "user", "content": "u" * 200}, {"role": "assistant", "content": "a" * 200}]
    before = len(one.thread)
    with speaking_to(Stream()):
        one.understand("hi")
    kept = len(llm.calls[0]["history"])
    assert 0 < kept < before * 0.7 and kept % 2 == 0
    assert llm.calls[0]["history"] == one.thread[:kept]      # the newest turns, unchanged


def test_a_client_without_history_gets_the_conversation_folded_in():
    class OldLLM:
        def __init__(self):
            self.users = []

        def complete_json(self, system, user, schema):
            self.users.append(user)
            return json.dumps({SAY: "Sure."})
    old = OldLLM()
    chat = Chat(old)
    one = chat.bind_router(Router(ToolRegistry([OpenUrl()]), old))
    one.understand("hi")
    one.understand("again")
    assert old.users[1].startswith("Conversation so far:\nUser: ")
    assert 'You: {"say": "Sure."}' in old.users[1]


# --- keeping the cache -----------------------------------------------------------------------

def test_prime_reads_the_prompt_only_when_another_prompt_replaced_it():
    one, _, llm = make_one({"hi": {SAY: "Hey."}})
    assert one.prime() is True                 # never read yet
    assert llm.calls[-1]["schema"] == say_option()
    assert one.prime() is False                # it still holds ours
    with speaking_to(Stream()):
        one.understand("hi")
    assert one.warm()
    llm.requests += 1                          # a tool's own call, or the memory learner
    assert not one.warm()
    assert one.prime() is True
    assert one.warm()


def test_after_an_unload_the_prime_reads_the_prompt_although_no_other_prompt_went_out():
    one, _, llm = make_one({"hi": {SAY: "Hey."}})
    with speaking_to(Stream()):
        one.understand("hi")
    assert one.warm() and one.prime() is False
    sent = len(llm.calls)
    assert one.prime(reloaded=True) is True    # the unload emptied Ollama's cache
    assert len(llm.calls) == sent + 1 and one.warm()


def test_reserve_context_grows_ollamas_context_once_before_the_model_loads():
    llm = OneLLM({})
    llm.options = {"num_ctx": 4096}
    router = Router(ToolRegistry([OpenUrl(), PlayOnline()]), llm)
    size = reserve_context(llm, router)
    assert size is not None and size % 2048 == 0 and llm.options["num_ctx"] == size
    assert reserve_context(llm, router) is None          # already big enough
    assert reserve_context(object(), router) is None     # not Ollama


def test_the_clients_send_the_conversation_as_turns():
    msgs = llm_mod._messages("S", "now", [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"},
                                          {"role": "system", "content": "ignored"}])
    assert msgs == [{"role": "system", "content": "S"}, {"role": "user", "content": "a"},
                    {"role": "assistant", "content": "b"}, {"role": "user", "content": "now"}]
    client = llm_mod.OllamaClient("http://127.0.0.1:1", "m")
    body = client._body("S", "now", {}, 0.0, None, None, stream=True, history=[{"role": "user", "content": "a"}])
    assert [m["content"] for m in body["messages"]] == ["S", "a", "now"]
    assert client.requests == 1


# --- which sentences go to it ---------------------------------------------------------------

def test_debates_and_several_commands_keep_their_own_paths():
    chat = Chat(None)
    assert handles("open my downloads", chat)
    assert not handles("let's have a debate about pizza", chat)
    assert not handles("mute and lock the PC", chat)
    chat.begin_debate("debate")
    assert not handles("pineapple belongs on pizza", chat)


# --- the first spoken piece ------------------------------------------------------------------

def test_the_first_piece_may_end_at_a_comma_so_the_voice_starts_sooner():
    pieces = ["Honestly, I'd rather have the bassline", ", and the drums. Then more."]
    assert list(sentences(pieces, first_clause=FIRST_CLAUSE)) == [
        "Honestly, I'd rather have the bassline,", "and the drums.", "Then more."]
    assert list(sentences(pieces)) == ["Honestly, I'd rather have the bassline, and the drums.", "Then more."]
    # Short ones aren't chopped ("Talking to you," / "mostly." would sound broken); a tag doesn't count.
    assert list(sentences(["Ouch, what? Fine."], first_clause=FIRST_CLAUSE)) == ["Ouch, what?", "Fine."]
    assert list(sentences(["[happy] Talking to you, mostly. Hi."], first_clause=FIRST_CLAUSE)) == [
        "[happy] Talking to you, mostly.", "Hi."]
    assert list(sentences(["Everest is 8,848 metres high, give or take a bit."], first_clause=FIRST_CLAUSE)) == [
        "Everest is 8,848 metres high,", "give or take a bit."]


# --- through the real turn loop --------------------------------------------------------------

def one_call_app(world, monkeypatch, script, *texts):  # noqa: F811
    monkeypatch.setenv("RED_ONE_CALL", "on")
    llm = OneLLM(script)
    world["llm"] = llm
    app, speaker, overlay, asked, out = make_app(world, *texts, settings=load_settings(world["home"]))
    return app, speaker, llm


def test_talk_takes_one_model_call_and_no_route_call(world, monkeypatch):  # noqa: F811
    app, speaker, llm = one_call_app(world, monkeypatch, {"Banana.": {SAY: "Banana? What about it?"}}, "Banana.")
    app.handle("hotkey")
    assert speaker.said == ["Banana?", "What about it?"]
    assert len(llm.calls) == 1 and "The user says: Banana." in llm.calls[0]["user"]
    entry = log_lines(world)[-1]
    assert entry["tool"] == "none" and entry["result"] == "Banana? What about it?"


def test_a_command_from_the_one_call_runs_through_the_executor(world, monkeypatch):  # noqa: F811
    said = "Could you pop my downloads up for me?"           # not a form the fast path knows
    script = {said: {"tool": "open_folder", "args": {"folder": "Downloads"}}}
    app, speaker, llm = one_call_app(world, monkeypatch, script, said)
    app.handle("hotkey")
    assert speaker.said == ["Opening Downloads."]
    assert world["start"].calls
    assert len(llm.calls) == 1
    assert log_lines(world)[-1]["tool"] == "open_folder"
    # The next turn hears what the tool did.
    assert app.chat.one.notes == ['the tool ran and you said: "Opening Downloads."']


def test_a_destructive_tool_from_the_one_call_still_asks(world, monkeypatch):  # noqa: F811
    script = {"Turn the PC off in 2 hours.": {"tool": "shutdown", "args": {"minutes": 120}}}
    app, speaker, llm = one_call_app(world, monkeypatch, script, "Turn the PC off in 2 hours.")
    app.handle("hotkey")
    assert world["runner"].calls == []              # FakeAsk said "no"
    assert log_lines(world)[-1]["status"] == "cancelled"


def test_the_fast_path_still_skips_the_model(world, monkeypatch):  # noqa: F811
    app, speaker, llm = one_call_app(world, monkeypatch, {}, "Open my downloads.")
    app.handle("hotkey")
    assert speaker.said == ["Opening Downloads."]
    assert llm.calls == []


def test_a_bad_tool_call_gets_a_plain_sorry(world, monkeypatch):  # noqa: F811
    script = {"Do the thing.": {"tool": "nope", "args": {}}}
    app, speaker, llm = one_call_app(world, monkeypatch, script, "Do the thing.")
    app.handle("hotkey")
    assert speaker.said == ["Sorry, I didn't understand that. Could you say it another way?"]


# --- A2g: rolling back a half answer the user talked over ---------------------------

def test_drop_last_undoes_the_last_call_turn():
    one, chat, llm = make_one({"Tell me a joke.": {SAY: "Why did the chicken cross the road?"}})
    one.understand("Tell me a joke.", tools=False)
    assert len(one.thread) == 2
    assert one.drop_last() is True
    assert one.thread == []
    assert one.drop_last() is False              # nothing left to undo


def test_drop_last_keeps_earlier_turns():
    one, chat, llm = make_one({"First.": {SAY: "One."}, "Second.": {SAY: "Two."}})
    one.understand("First.", tools=False)
    one.understand("Second.", tools=False)
    assert one.drop_last() is True
    assert len(one.thread) == 2
    assert "First." in one.thread[0]["content"]


def test_chat_drop_last_removes_the_exchange_and_its_note():
    one, chat, llm = make_one({})
    chat.remember("Open my downloads.", "Opening Downloads.")
    assert chat.drop_last() is True
    assert list(chat.turns) == []
    assert one.notes == []
    assert chat.drop_last() is False


def test_chat_drop_last_removes_a_tool_note_too():
    one, chat, llm = make_one({})
    one._tool_said = "Open my downloads."
    chat.remember("Open my downloads.", "Opening Downloads.")
    assert one.notes == ['the tool ran and you said: "Opening Downloads."']
    assert chat.drop_last() is True
    assert one.notes == []


def test_drop_note_leaves_other_notes_alone():
    one, chat, llm = make_one({})
    one.note("Earlier.", "An earlier answer.")
    chat.remember("Open my downloads.", "Opening Downloads.")
    chat.drop_last()
    assert one.notes == ['they said "Earlier." and you answered "An earlier answer.".']


def test_rolling_back_a_talk_turn_clears_both_histories():
    one, chat, llm = make_one({"Tell me a joke.": {SAY: "A good one."}})
    one.understand("Tell me a joke.", tools=False)
    assert chat.drop_last() is True
    assert one.drop_last() is True
    assert list(chat.turns) == [] and one.thread == [] and one.notes == []
