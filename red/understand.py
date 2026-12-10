"""One call: the model either talks or picks a tool, in one streamed reply (docs/archive/plan-v1.md §1 stage 4, A2).

Before, a sentence that might be a command went to the router (one model call with its own
4,100-token prompt), and when that said "none", to the chat (a second call, another prompt).
On 2026-11-14 the route call alone took 1.2 to 1.9 s before Milo said a word.

Here the companion's chat rules, the tools and who it is are one fixed system prompt, and the
conversation goes to the model as real turns that are only ever added to. The model writes
either {"say": "..."}, which is spoken sentence by sentence as it arrives, or
{"tool": ..., "args": ...}, which goes through Router.parse() and the Executor exactly like
a routed call: the same schema checks, the same confirmations.

Why the conversation is only ever added to (measured on this PC, Qwen3.5 4B on Ollama 0.40.11,
RTX 4050): Ollama keeps the last prompt it read. A prompt that only adds to it reads the new part
alone: 0.12 to 0.16 s for a 4,900-token prompt. A change anywhere before the end (a different
system prompt, the conversation pasted into the user message again) costs 0.7 to 0.8 s, and
a different prompt altogether reads all of it again: 3.5 s. The router and the chat used to take
turns in that one cache, so every chat reply after a route read its whole prompt again.

So: the system prompt is the same every turn; what happened outside this call (a tool's result,
a fast-path command, a small-talk reply) goes into the *next* user message as a note; and the
model's own reply is put back exactly as it wrote it. When the conversation grows past its share
of the context, half of it is dropped at once, so the cache is missed once, not every turn.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field

from . import speech as _speech
from .llm import complete
from .router import NONE_TOOL, Route, RouteError, is_multi_turn, split_commands
from .tool_lines import lines as short_tool_lines

log = logging.getLogger(__name__)

SAY = "say"
MAX_SAY = 600
CHARS_PER_TOKEN = 3.7          # measured 3.8 on the one-call prompt (21,200 characters = 5,526 tokens)
REPLY_ROOM = 500               # tokens kept free for the new message and the reply (600 characters at most)
CONVERSATION_TOKENS = 1_500    # the conversation's share of the context, beyond the system prompt
PROMPT_ALLOWANCE = 2_500       # characters for the persona, the user's tuning and the profile (1,550 here)
# With the short tool lines (A2c3) that makes 6,144 tokens here (8,192 before; the router's own prompt,
# 4,150 tokens, fits too). red/sim/ollama.py and every session send context_size(): any other size
# makes Ollama load the model again (13 s), for the user's Perch too.
CONTEXT_STEP = 2_048
TOOL_TEMPERATURE = 0.2         # it may be a command: a steadier pick than talk's 0.75
# The per-turn notes are short, and NOTES_PART (in the cached system prompt) says what each means: the
# Lite model on a 4-core CPU reads a short new piece at about 25 tokens a second, and the long wording
# (a 25-token tool reminder, an 18-token header on a thought) cost 0.5-0.8 s every turn (2026-11-14).
TOOL_HINT = "Tool if asked."
SONG_HINT = "A song and its artist: play it."
NOTE_CHARS = 400               # a note quotes at most this much of what was said

# Shortened for A2c3 (4,400 -> about 2,900 characters): the rules the short tool lines no longer
# carry stay here once; what only repeated a tool's own line went.
TOOLS_PART = """
You can also do things on this PC, with these tools (* = needed):
{tools}

How you reply: JSON only, one of these two.
- {{"say": "<what you say out loud>"}} to talk or to answer.
- {{"tool": "<tool name>", "args": {{...}}}} to do something a tool does. Its result comes back at the start of the next message; don't describe it before it has run.
When to say and when to use a tool:
- Talk, feelings, opinions, jokes, anything about you or them: say.
- What you know (facts, how things work, maths, advice, explanations of coding concepts): say the answer, short and right. The answer tool only for a long explanation they asked for ("in detail", "the whole story", "a big summary").
- look_up for what may have changed or you don't know: news, prices, scores, products, apps or gadgets that may be new (2024 on), the last, latest or next game, race, match, election or release, "compare" questions, a name you don't recognise, "look up X", anything "and tell me". Never guess a fact or say you can't check. web_search only opens results in the browser ("google X", "search YouTube for X", "show me pictures of X").
- Asked to do something a tool does, even mid-chat and even as a question ("can you...?", "will you do that?"): call the tool. For example, open an app with the app tool and create requested code with write_code. Report only what the tool confirms. A repeated or corrected request ("I told you to open YouTube", "I said ...") is a command too.
- Missing something the tool needs (when? which file?): say a short question. A vague play request ("give me a song", "play something") is complete: play_online, never ask which song. A lone word with no request in it ("banana"): ask what they mean.
- "Play X", "put on X", "give me a song", "recommend a song", "a song for this mood", "open a podcast/video", "shuffle my songs" or just "music": play_online. A title and its artist alone ("Clocks by Coldplay") means play it.
- A browser they name ("in Edge") only fills the browser argument. Waiting for something to finish is notify_when_done, not set_reminder. Settings pages are open_settings; find, locate or where is goes to find_file.
- Durations in the tool's unit (3 hours is 180 minutes). Only these tools and their arguments.
- How you feel, in brackets, goes only at the start of what you say, never into args.
- A message may start "Since your last reply:" and what happened meanwhile (a tool's result, something said elsewhere). Take it in; never read it back.
- Notes in brackets after what they say are for you; never read them out:
  (Tool if asked.) It may be a request: if they ask for something a tool does, call it; else say your reply.
  (A song and its artist: play it.) They named a song and nothing else: call play_online.
  (They told you: ...) Things they told you before. Bring up only what fits.
  (Your taste: ...) or (A thought of yours: ...) Your own opinions, never things you did. Only if it fits, in your own words.
  (It's <day and time> for them.) The time, because they talked about time.
Examples, from other people (never reuse their words):
"search online for the mars rover and tell me about it" -> {{"tool": "look_up", "args": {{"topic": "mars rover"}}}}
"find the folder named taxes" -> {{"tool": "find_file", "args": {{"name": "taxes", "kind": "folder"}}}}
"Open YouTube." -> {{"tool": "open_url", "args": {{"url": "https://www.youtube.com"}}}}
"Can you just read my screen? What's going on?" -> {{"tool": "describe_screen", "args": {{"question": "What's going on on my screen?"}}}}
"who won the last world cup final?" -> {{"tool": "look_up", "args": {{"topic": "last world cup final winner"}}}}
"what's the capital of Japan?" -> {{"say": "Tokyo. Thinking of going?"}}
"I'm so tired today." -> {{"say": "Rough one? What wore you out?"}}"""


def say_option() -> dict:
    return {"type": "object",
            "properties": {SAY: {"type": "string", "minLength": 1, "maxLength": MAX_SAY}},
            "required": [SAY], "additionalProperties": False}


def rules_part(chat_system: str) -> str:
    """The chat rules without their own "Reply with JSON only" line (TOOLS_PART says how to reply)."""
    lines = chat_system.rstrip().splitlines()
    if lines and lines[-1].lower().startswith("reply with json"):
        lines = lines[:-1]
    return "\n".join(lines)


def reserve_context(llm, router, extra_chars: int = PROMPT_ALLOWANCE) -> int | None:
    """Make Ollama's context big enough for the one call before the model is loaded.

    Every call shares one client, and a new num_ctx makes Ollama load the model again (13 s
    here), so this runs before keep_model_warm(). Returns the new size, if it grew.
    """
    from .chat import CHAT_SYSTEM
    options = getattr(llm, "options", None)
    if not isinstance(options, dict):
        return None
    text = rules_part(CHAT_SYSTEM) + TOOLS_PART.format(tools=short_tool_lines(router.registry))
    need = int((len(text) + extra_chars) / CHARS_PER_TOKEN) + CONVERSATION_TOKENS + REPLY_ROOM
    have = int(options.get("num_ctx", 4096))
    if need <= have:
        return None
    size = -(-need // CONTEXT_STEP) * CONTEXT_STEP
    options["num_ctx"] = size
    log.info("The one-call prompt needs about %d tokens; the model's context is now %d (was %d)",
             need, size, have)
    return size


def context_size(registry=None) -> int:
    """The num_ctx the voice loop ends up with for these tools: Ollama's 4,096, grown by the router's
    prompt (Router's fit_context), then by the one call's (reserve_context), as run_voice does."""
    from .router import Router, fit_context
    from .tools import default_registry

    class _Sizes:                          # only what fit_context and reserve_context look at
        def __init__(self):
            self.options = {"num_ctx": 4096}
    sizes = _Sizes()
    router = Router(registry if registry is not None else default_registry(), None)
    fit_context(sizes, router.system_prompt)
    reserve_context(sizes, router)
    return int(sizes.options["num_ctx"])


def handles(text: str, chat) -> bool:
    """True when this sentence goes to the one call (not a debate, and one command at most).

    Debates keep their own prompt (Chat.reply), and "mute and lock the PC" is routed part by part.
    """
    from .chat import DEBATE_START
    if chat.is_debate or is_multi_turn(text) or DEBATE_START.search(text):
        return False
    return len(split_commands(text)) == 1


@dataclass
class Understood:
    """What the one call made of a sentence: a tool call to run, or what Perch said (already spoken
    when there was a stream)."""
    route: Route | None = None
    text: str = ""
    streamed: bool = False
    raw: str = ""
    notes: list[str] = field(default_factory=list)

    @property
    def is_talk(self) -> bool:
        return self.route is None


class OneCall:
    """The one call, and the conversation it keeps as real turns (see the module docstring)."""

    def __init__(self, chat, router):
        self.chat = chat
        self.router = router
        self.thread: list[dict] = []       # user and assistant turns, exactly as sent and written
        self.notes: list[str] = []         # what happened outside the call since the last one
        self._tool_said = ""               # the sentence whose tool call is running now
        self._mine: int | None = None      # the client's request count right after our last call
        self.tool_lines = short_tool_lines(router.registry)   # red/tool_lines.py: not the router's long ones
        self.full_schema = {"anyOf": [say_option(), *router.tool_options()]}
        self.say_schema = say_option()

    @property
    def llm(self):
        return self.chat.llm

    # --- the prompt -------------------------------------------------------------------

    def system(self) -> str:
        """The chat's system prompt with the tools and how to reply put in after its rules. The
        same text every turn while the companion, the user's tuning and the profile stay the same."""
        from .chat import CHAT_SYSTEM
        # The tools come last, after who the companion is: with them first, the 4B model talked
        # about its taste instead of opening the folder it was asked to (3 of 4 commands, 2026-11-14).
        return (self.chat.system(base=rules_part(CHAT_SYSTEM))
                + TOOLS_PART.format(tools=self.tool_lines))

    def _user(self, said: str, tools: bool = True) -> str:
        """This turn's message: what happened meanwhile, the sentence, then short notes (the facts
        and, for talk, the taste that fit). Taste lines pull a command into talk, so a possible
        command gets a reminder instead, last, nearest the reply."""
        head = ""
        if self.notes:
            head = "Since your last reply: " + " ".join(self.notes) + "\n\n"
        notes = self.chat.turn_notes(said, taste=not tools)
        if tools:
            notes.append(f"({_hint(said)})")
        return f"{head}The user says: {said}" + "".join(f"\n{n}" for n in notes)

    def note(self, said: str, reply: str) -> None:
        """Something that happened outside the call (Chat.remember): told to the model next turn."""
        said, reply = " ".join(said.split()), " ".join(reply.split())
        if not reply:
            return
        if said and said == self._tool_said:
            self.notes.append(f"the tool ran and you said: \"{reply[:NOTE_CHARS]}\"")
            self._tool_said = ""
        elif said:
            self.notes.append(f"they said \"{said[:NOTE_CHARS]}\" and you answered \"{reply[:NOTE_CHARS]}\".")
        else:
            self.notes.append(f"you said \"{reply[:NOTE_CHARS]}\".")
        del self.notes[:-4]                # the last few are plenty

    def drop_last(self) -> bool:
        """Undo the last call's turn: its answer was cut off and will be made again (A2g)."""
        if (len(self.thread) >= 2 and self.thread[-1]["role"] == "assistant"
                and self.thread[-2]["role"] == "user"):
            del self.thread[-2:]
            return True
        return False

    def drop_note(self, said: str, reply: str) -> None:
        """Forget the note about an exchange Chat dropped (the half answer), so the rejoin
        isn't told about a reply that never finished."""
        said, reply = " ".join(said.split()), " ".join(reply.split())
        for note in (f"they said \"{said[:NOTE_CHARS]}\" and you answered \"{reply[:NOTE_CHARS]}\".",
                     f"the tool ran and you said: \"{reply[:NOTE_CHARS]}\""):
            if self.notes and self.notes[-1] == note:
                self.notes.pop()
                return

    def clear(self) -> None:
        """A fresh conversation (Chat forgets after a quiet spell)."""
        self.thread.clear()
        self.notes.clear()
        self._tool_said = ""

    def _context_tokens(self) -> int:
        options = getattr(self.llm, "options", None)
        if isinstance(options, dict) and options.get("num_ctx"):
            return int(options["num_ctx"])
        return 16_384                      # not Ollama: the server sizes its own context

    def _fit(self, system: str, user: str) -> None:
        """Drop the oldest half of the conversation when it no longer fits (one cache miss)."""
        limit = self._context_tokens() - REPLY_ROOM
        fixed = (len(system) + len(user)) / CHARS_PER_TOKEN
        talk = sum(len(m["content"]) for m in self.thread) / CHARS_PER_TOKEN
        if fixed + talk <= limit:
            return
        keep = max(0.0, (limit - fixed) / 2)
        while self.thread and sum(len(m["content"]) for m in self.thread) / CHARS_PER_TOKEN > keep:
            del self.thread[:2]
        log.info("The conversation was too long for the context: kept the last %d turns", len(self.thread) // 2)

    # --- the cache ----------------------------------------------------------------------

    def warm(self) -> bool:
        """True when the model's cache still holds this conversation (no other prompt since)."""
        count = getattr(self.llm, "requests", None)
        return self._mine is not None and isinstance(count, int) and count == self._mine

    def _mark(self) -> None:
        count = getattr(self.llm, "requests", None)
        self._mine = count if isinstance(count, int) else None

    def prime(self, *, reloaded: bool = False) -> bool:
        """Have the model read the prompt now (one token, thrown away), unless it already holds it.

        After another prompt (a tool's own call, the memory learner) the next turn would read all
        of it again (3.5 s); primed, it only reads back to the last point Ollama kept (about 0.75 s).
        `reloaded`: the model was unloaded and loaded again, so its cache is empty although no other
        prompt went out (an unload isn't one); without this the wake's load skipped the prime and the
        first turn read the whole prompt cold (A2c3, ollama.log). Returns True when it primed.
        """
        if reloaded:
            self._mine = None
        if self.llm is None or self.warm():
            return False
        system = self.system()
        user = self._user("hi")
        self._fit(system, user)
        try:
            _call(self.llm, system, user, self.say_schema, history=self.thread, max_tokens=1,
                  temperature=TOOL_TEMPERATURE)
        except Exception as e:  # noqa: BLE001 - only a head start
            log.debug("One-call prime failed: %s", e)
            return False
        self._mark()
        return True

    # --- one turn -----------------------------------------------------------------------

    def understand(self, said: str, *, tools: bool = True) -> Understood:
        """Talk or a tool call for `said`. Talk is spoken on the current SpeechStream as it is written.

        `tools=False` (the gate says it's plain talk) only lets the model talk, on the same prompt.
        Raises RouteError when the model wrote neither.
        """
        said = " ".join(said.split())
        system = self.system()
        user = self._user(said, tools)
        self._fit(system, user)
        schema = self.full_schema if tools else self.say_schema
        temperature = TOOL_TEMPERATURE if tools else _chat_temperature()
        self.chat.turn_said = " ".join(said.split())     # the talk filters (chat.unfit, A2f) read it
        stream = _speech.current()
        notes, self.notes = self.notes, []
        raw: list[str] = []
        text: str | None = None
        try:
            if stream is not None and hasattr(self.llm, "stream_json"):
                text = self._speak_as_written(system, user, schema, temperature, stream, raw)
            else:
                raw.append(_call(self.llm, system, user, schema, history=self.thread, temperature=temperature))
        finally:
            self._mark()
            written = "".join(raw)
            if written.strip():
                self.thread += [{"role": "user", "content": user}, {"role": "assistant", "content": written}]
            else:
                self.notes = notes + self.notes      # nothing was written: tell it next time
        streamed = bool(text)
        if text is None:
            text = self._talk_from(written)
            if text is None:                         # a tool call
                route = self._route_from(written)
                self._tool_said = said
                log.info("%r -> one call: %s", said, route.to_json())
                return Understood(route=route, raw=written, notes=notes)
            # Not streamed (typed mode, or a client without streaming): the caller says it.
            text = self.chat.clean_talk(text)
        text = self.chat.finish_talk(said, text, streamed=streamed, stream=stream)
        log.info("%r -> one call: talk", said)
        return Understood(text=text, streamed=streamed, raw=written, notes=notes)

    def _speak_as_written(self, system, user, schema, temperature, stream, raw) -> str | None:
        """Stream the reply. Talk is said sentence by sentence; a tool call is only collected.

        Returns what was said (maybe "" when every line was dropped), or None for a tool call.
        """
        reader = _speech.JsonFieldReader(SAY)
        pieces = _open_stream(self.llm, system, user, schema, self.thread, temperature)

        def said_pieces():
            for piece in pieces:
                raw.append(piece)
                text = reader.feed(piece)
                if text:
                    yield text
                # After the closing quote keep reading: the model's whole reply goes back into the
                # conversation exactly as written (two more tokens), so the cache stays good.

        try:
            said_back = self.chat.speak_sentences(said_pieces(), stream)
        finally:
            close = getattr(pieces, "close", None)
            if close:
                close()
        return " ".join(said_back) if reader.started else None

    @staticmethod
    def _talk_from(written: str) -> str | None:
        """What it said, when the reply is talk ({"say": ...}, or the router's "none"); else None."""
        try:
            data, _end = json.JSONDecoder().raw_decode(written.strip())
        except (json.JSONDecodeError, TypeError, ValueError):
            m = re.match(r'\s*\{\s*"say"\s*:\s*"(.*)', written, re.S)   # cut off part way
            if m:
                reader = _speech.JsonFieldReader(SAY)
                return reader.feed(written)
            return None
        if not isinstance(data, dict):
            return None
        if isinstance(data.get(SAY), str):
            return data[SAY]
        if data.get("tool") == NONE_TOOL and isinstance(data.get("args"), dict):
            return str(data["args"].get("reply") or "")
        return None

    def _route_from(self, written: str) -> Route:
        route = self.router.parse(written)          # the same checks as any routed call
        if route.is_none:
            raise RouteError("The one call wrote 'none' with nothing to say")
        args = {k: _untagged(v) for k, v in route.args.items()}
        if args != route.args:
            route = self.router.parse(json.dumps({"tool": route.tool, "args": args}))   # checked again
        return route


_TAG = re.compile(r"^\s*\[[a-z]{2,12}\]\s*", re.IGNORECASE)


def _hint(said: str) -> str:
    """The reminder after a possible command. Only in the user message, so the cached system
    prompt stays the same."""
    from .gate import is_song_by
    return SONG_HINT if is_song_by(said) else TOOL_HINT


def _untagged(value):
    """A feeling tag ("[happy] ") belongs to what Perch says, never to a tool's argument."""
    return _TAG.sub("", value) if isinstance(value, str) else value


def _chat_temperature() -> float:
    from .chat import CHAT_TEMPERATURE
    return CHAT_TEMPERATURE


def _folded(user: str, history: list[dict]) -> str:
    """The conversation inside the user message, for a client that can't take turns."""
    if not history:
        return user
    lines = [f"{'User' if m['role'] == 'user' else 'You'}: {m['content']}" for m in history]
    return "Conversation so far:\n" + "\n".join(lines) + "\n\n" + user


def _call(llm, system: str, user: str, schema: dict, *, history: list[dict],
          temperature: float = 0.0, max_tokens: int | None = None) -> str:
    """complete_json with the conversation as turns, or folded into the message for a client
    (or test fake) that doesn't take `history`."""
    options = {"temperature": temperature, "max_tokens": max_tokens}
    options = {k: v for k, v in options.items() if v not in (None, 0.0)}
    try:
        return llm.complete_json(system, user, schema, history=list(history), **options)
    except TypeError as e:
        if "unexpected keyword" not in str(e):
            raise
    return complete(llm, system, _folded(user, history), schema, **options)


def _open_stream(llm, system, user, schema, history, temperature):
    """llm.stream_json with the conversation as turns, falling back to folding it in."""
    try:
        pieces = llm.stream_json(system, user, schema, temperature=temperature, history=list(history))
        first = next(pieces, None)
    except TypeError as e:
        if "unexpected keyword" not in str(e):
            raise
        pieces = llm.stream_json(system, _folded(user, history), schema, temperature=temperature)
        first = next(pieces, None)

    def chained():
        try:
            if first is not None:
                yield first
            yield from pieces
        finally:
            close = getattr(pieces, "close", None)
            if close:
                close()
    return chained()

