"""Talking with Perch like a friend, not a help desk.

When something you say isn't a command ("what's going on in your mind?",
"I had a rough day", "should I take the job?"), the router's stock reply is
replaced by a real conversation turn: the local model, with Perch's
personality and the last few things you both said, answers like a person
would. Perch keeps a short memory of the conversation and forgets it after a
quiet spell, so an old chat doesn't leak into a new one.
"""

from __future__ import annotations

import json
import logging
import random
import re
import time
from collections import deque
from datetime import datetime
from typing import Callable

from . import emotion as _emotion
from . import replyfit as _fit
from . import speech as _speech
from .llm import complete
from .tools.assistant import spoken

from .chat_prompts import (  # noqa: F401 - still read from here by the tests and other modules
    ASK_NAME, CHAT_SCHEMA, CHAT_SYSTEM, DEBATE_START, DEBATE_SYSTEM, DEFLECT, LEVELS, MAX_REPLY, MAX_SENTENCES,
    YOUR_TURN, _DEBATE_END_PHRASE, _DEBATE_END_SHORT, _DEBATE_TOPIC, _QUIZ_TOPIC, debate_topic_from, with_your_turn
)
from .persona import (  # noqa: F401 - still read from here by the tests and other modules
    MAX_PERSONALITY, persona_prompt, personality_path, read_personality, with_persona, with_personality,
    write_personality
)
from .humanize import (  # noqa: F401 - still read from here by the tests and other modules
    _INVENTED_LIFE, _LAUGHTER, _TIME_TALK, human, invented_life, written_laughter
)


log = logging.getLogger(__name__)

MAX_TURNS = 12                 # remembered lines (yours and Perch's)
FORGET_AFTER = 10 * 60.0       # seconds of quiet before Perch starts a fresh conversation
CHAT_TEMPERATURE = 0.75        # some life in it; routing stays at 0


class Chat:
    """A conversation with memory. `reply()` answers; `remember()` records any exchange."""

    def __init__(self, llm, clock: Callable[[], float] = time.monotonic,
                 max_turns: int = MAX_TURNS, forget_after: float = FORGET_AFTER,
                 now: Callable[[], datetime] = datetime.now,
                 personality: Callable[[], str] | None = None, memory=None, learner=None,
                 persona: Callable[[], object] | None = None,
                 chattiness: Callable[[], str] | None = None, rng: random.Random | None = None,
                 also_called: Callable[[], str] | None = None):
        self.llm = llm
        self.also_called = also_called or (lambda: "")   # the user's own name for the assistant (A-5)
        self._clock = clock
        self._now = now
        self._personality = personality or (lambda: "")
        self.persona = persona            # -> red.companions.Companion: who is on duty (None: Perch as written)
        self.chattiness = chattiness      # -> "quiet" | "friendly" | "chatty" | "companion" (None: the pack's)
        self._rng = rng or random.Random()
        self.memory = memory              # red.memory.Memory: the profile and facts
        self.learner = learner            # red.memory.Learner: facts from chats, when idle
        self._awaiting_name = False       # Perch just asked "what should I call you?"
        self._forget_after = forget_after
        self.turns: deque[tuple[str, str]] = deque(maxlen=max_turns)
        self._last = clock()
        self.is_debate = False
        self.debate_topic = ""
        self._dropped = False             # the last reply had lines human() dropped
        self.turn_said = ""               # what the user said this turn (how long the reply may be, A2f)
        self.one = None                   # red.understand.OneCall, once bind_router() is called

    def bind_router(self, router):
        """Talk and tools in one model call from now on (red/understand.py). Returns the OneCall."""
        from .understand import OneCall
        self.one = OneCall(self, router)
        return self.one

    def _expire(self) -> None:
        if self._clock() - self._last > self._forget_after:
            self.turns.clear()
            self.end_debate()                 # a quiet spell ends the debate too
            if self.one is not None:
                self.one.clear()

    # --- debate and back-and-forth -------------------------------------------------

    def begin_debate(self, said: str = "") -> None:
        self.is_debate = True
        self.debate_topic = debate_topic_from(said)

    def end_debate(self) -> None:
        self.is_debate = False
        self.debate_topic = ""

    def debate_ends(self, said: str) -> bool:
        """'stop', 'you win', 'I give up': the user is done with the debate."""
        text = " ".join(said.lower().split()).strip()
        return bool(self.is_debate and (_DEBATE_END_SHORT.fullmatch(text)
                                        or _DEBATE_END_PHRASE.search(text)))

    def _debate_prompt(self, said: str) -> str:
        topic = (f"The debate topic is: {self.debate_topic}." if self.debate_topic
                 else ("The user didn't name a topic: pick a fun, everyday one, "
                       "say what it is, and take a side."))
        return (f"{topic}\n{self.prompt(said)}\n\n"
                f"(Keep it going: answer their last point, then end with \"{YOUR_TURN}\")")

    def remember(self, said: str, reply: str, *, note: bool = True) -> None:
        """Keep an exchange (a command and its answer too), so later chat has the context.

        `note`: also tell the one call (red/understand.py) next turn; False when it made the reply.
        """
        self._expire()
        self.turns.append(("User", " ".join(said.split())))
        self.turns.append(("Perch", " ".join(reply.split())))
        self._last = self._clock()
        if note and self.one is not None:
            self.one.note(said, reply)

    def drop_last(self) -> bool:
        """Undo the last remembered exchange — a half answer the user talked over (A2g)."""
        if len(self.turns) < 2 or self.turns[-1][0] != "Perch" or self.turns[-2][0] != "User":
            return False
        _, reply = self.turns.pop()
        _, said = self.turns.pop()
        if self.one is not None:
            self.one.drop_note(said, reply)
        return True

    def turn_context(self, said: str, *, taste: bool = True) -> str:
        """What this sentence brings into the prompt: the saved facts and the companion's taste that
        fit it, and the time when they talk about time."""
        clock = ""
        if _TIME_TALK.search(said):
            # Only when they talk about time: otherwise the model brings up "Friday" unasked.
            when = self._now().strftime("%A %I:%M %p").replace(" 0", " ")
            clock = f"It's {when} for the user.\n"
        return f"{self._remembered(said)}{self._taste(said) if taste else ''}{clock}"

    def turn_notes(self, said: str, *, taste: bool = True) -> list[str]:
        """turn_context in short, for the one call: one bracketed note per kind, worded the way its
        system prompt explains them (red/understand.py NOTES_PART).

        Every token here is read again each turn, and the Lite model on a 4-core CPU reads a short new
        piece at about 25 tokens a second: the long headers cost 0.5-0.8 s a turn (2026-11-14)."""
        notes = []
        facts = self._facts(said)
        if facts:
            notes.append("(They told you: " + "; ".join(f.rstrip(".") for f in facts) + ".)")
        if taste and not self.is_debate:
            try:
                from . import taste as _taste
                kind, lines = _taste.picks(self.companion(), said, self._rng)
            except Exception:  # noqa: BLE001 - a reply without taste beats no reply
                log.exception("Couldn't read the companion's taste")
                kind, lines = "", []
            if lines:
                label = "Your taste" if kind == _taste.FITS else "A thought of yours"
                notes.append(f"({label}: " + "; ".join(x.rstrip(".") for x in lines) + ".)")
        if _TIME_TALK.search(said):
            when = self._now().strftime("%A %I:%M %p").replace(" 0", " ")
            notes.append(f"(It's {when} for them.)")
        return notes

    def prompt(self, said: str) -> str:
        me = self.my_name()
        lines = [f"{me if who == 'Perch' else who}: {text}" for who, text in self.turns]
        history = "\n".join(lines) if lines else "(this is the start of the conversation)"
        return (f"{self.turn_context(said)}Conversation so far:\n{history}\n\n"
                f"The user now says: {said}")

    def _taste(self, said: str) -> str:
        """3-5 of the companion's own opinions and songs that fit this turn (red/taste.py)."""
        if self.is_debate:
            return ""
        try:
            from . import taste
            text = taste.for_prompt(self.companion(), said, self._rng)
        except Exception:  # noqa: BLE001 - a reply without taste beats no reply
            log.exception("Couldn't read the companion's taste")
            return ""
        return f"{text}\n\n" if text else ""

    def level(self) -> str:
        """How much to say: the user's RED_CHATTINESS when they set it, else the companion's own."""
        if self.chattiness is not None:
            try:
                value = self.chattiness()
                if value in LEVELS:
                    return value
            except Exception:  # noqa: BLE001
                log.exception("Couldn't read the chattiness")
        c = self.companion()
        value = getattr(c, "chattiness", "friendly") if c is not None else "friendly"
        return value if value in LEVELS else "friendly"

    def max_sentences(self) -> int:
        """The most sentences this reply says: the level's, and two to a short remark (A2f)."""
        if self.is_debate:
            return 4
        most = MAX_SENTENCES[self.level()]
        return min(most, _fit.SHORT_SENTENCES) if _fit.short_remark(self.turn_said) else most

    def unfit(self, sentence: str) -> str:
        """Why a sentence of a talk reply mustn't be said ("" when it may): a stock line, telling them what
        they "really need", or "the X you mentioned" when they never said X (A2f, 2026-11-15)."""
        if _fit.STOCK.search(sentence):
            return "stock line"
        if _fit.lecture(sentence):
            return "lecture"
        said = [text for who, text in self.turns if who == "User"] + [self.turn_said]
        if _fit.invented_reference(sentence, said):
            try:
                said += self._facts(self.turn_said)          # what they told Perch before counts too
            except Exception:  # noqa: BLE001
                log.exception("Couldn't read the saved facts")
            if _fit.invented_reference(sentence, said):
                return "invented reference"
        return ""

    # --- long-term memory ---------------------------------------------------------

    def _facts(self, said: str) -> list[str]:
        """The saved facts that match what they just said (and the last turns), in their own words."""
        if self.memory is None or self.is_debate:
            return []
        try:
            facts = self.memory.relevant(" ".join([said] + [t for _, t in list(self.turns)[-2:]]))
        except Exception:  # noqa: BLE001 - a reply without memories beats no reply
            log.exception("Couldn't read the memory")
            return []
        return [f.text for f in facts or ()]

    def _remembered(self, said: str) -> str:
        """The saved facts that match what they just said, in their own words."""
        facts = self._facts(said)
        if not facts:
            return ""
        lines = "\n".join(f"- {f}" for f in facts)
        return f"Things they told you before (in their words; bring up only what fits):\n{lines}\n\n"

    def _profile(self) -> str:
        if self.memory is None:
            return ""
        try:
            profile = self.memory.profile_for_prompt()
            name = self.memory.name()
        except Exception:  # noqa: BLE001
            log.exception("Couldn't read the profile")
            return ""
        if not profile:
            return ""
        text = f"\nWhat you know about them (from your memory; use it naturally, never recite it):\n{profile}"
        if name:
            text += (f"\nTheir name is {name}. Use it like a friend would: in a greeting and now "
                     "and then, not in every sentence.")
        return text

    def user_name(self) -> str | None:
        if self.memory is None:
            return None
        try:
            return self.memory.name()
        except Exception:  # noqa: BLE001
            return None

    def quiet_for(self) -> float:
        """Seconds since the last exchange (the memory learner waits for quiet)."""
        return self._clock() - self._last

    def take_name(self, said: str) -> str | None:
        """'call me Ari' (or the answer to "what should I call you?"): save it, and the reply.

        None when `said` isn't a name, so it goes on to the router as usual.
        """
        if self.memory is None:
            return None
        from .memory import name_said
        answering, self._awaiting_name = self._awaiting_name, False
        name = name_said(said, answering=answering)
        if not name:
            return None
        old = self.user_name()
        try:
            self.memory.set_name(name)
            self.memory.mark_asked_name()
        except OSError:
            log.exception("Couldn't save the name")
            return "I couldn't save that, sorry. My memory folder isn't writable."
        text = (f"{name} it is." if old and old != name
                else f"{name}. Got it, nice to meet you properly.")
        self.remember(said, text)
        return text

    def _ask_name(self) -> str:
        """Once, ever: "What should I call you?" when Perch doesn't know the name yet."""
        if self.memory is None or self.is_debate or self.level() == "quiet" or self.user_name():
            return ""
        try:
            if self.memory.asked_name():
                return ""
            self.memory.mark_asked_name()
        except OSError:
            return ""
        self._awaiting_name = True
        return ASK_NAME

    def history(self, max_lines: int = 6) -> str:
        """The last few lines of the conversation ("User: ...", "Perch: ..."), or "" if it's new.

        Tools and the router use it to understand "that series" or "tell me more".
        """
        self._expire()
        lines = list(self.turns)[-max_lines:]
        return "\n".join(f"{who}: {text[:400]}" for who, text in lines)

    def companion(self):
        """The companion on duty (red.companions), or None."""
        if self.persona is None:
            return None
        try:
            return self.persona()
        except Exception:  # noqa: BLE001 - Perch as written beats no reply
            log.exception("Couldn't read the companion pack")
            return None

    def my_name(self) -> str:
        c = self.companion()
        return c.name if c is not None else "Perch"

    def system(self, base: str | None = None) -> str:
        """The system prompt: the fixed rules first (`base`, CHAT_SYSTEM by default; the one call
        adds its tools), then the companion's character, then the user's own tuning, then what Perch
        knows about them."""
        if self.is_debate and base is None:
            name = self.my_name()
            return DEBATE_SYSTEM if name == "Perch" else DEBATE_SYSTEM.replace("You are Perch,", f"You are {name},", 1)
        try:
            personality = self._personality() or ""
        except Exception:  # noqa: BLE001 - Perch without the tuning beats no reply
            log.exception("Couldn't read the custom personality")
            personality = ""
        companion = self.companion()
        level = self.level() if companion is not None else None
        called = self.also_called()
        also = f"\nThe user may also call you {called}: that's you, answer to it." if called else ""
        return (with_personality(with_persona(base or CHAT_SYSTEM, companion, level), personality)
                + also + self._profile())

    def prime(self) -> None:
        """Have the model read the chat prompt now, while the user is still talking.

        Called when Perch wakes. Ollama keeps the prompt it last read, so the real reply
        only reads the new words: the first sentence came 1.4 s after the transcript
        when the router's prompt was the one cached, about 0.3 s when the chat's was.
        One token, thrown away; it also loads the model if it was unloaded. With the one
        call, only when another prompt has replaced its own (OneCall.prime).
        """
        if self.llm is None:
            return
        if self.one is not None:
            self.one.prime()
            return
        try:
            complete(self.llm, self.system(), self.prompt("hi"), CHAT_SCHEMA,
                     temperature=CHAT_TEMPERATURE, max_tokens=1)
        except Exception as e:  # noqa: BLE001 - only a head start
            log.debug("Chat prime failed: %s", e)

    def _ask(self, said: str) -> str:
        system = self.system()
        prompt = self._debate_prompt(said) if self.is_debate else self.prompt(said)
        return complete(self.llm, system, prompt, CHAT_SCHEMA, temperature=CHAT_TEMPERATURE)

    def speak_sentences(self, pieces, stream, said_back: list[str] | None = None) -> list[str]:
        """Say each sentence of a streamed reply as soon as it is written; returns what was said
        (also appended to `said_back` as it goes, so a stream that breaks keeps what was said).

        Feeling tags move the face and are never read aloud, a line that narrates an invented life
        is dropped, and it stops after max_sentences() or when the stream is cut off.
        """
        said_back = [] if said_back is None else said_back
        self._dropped = False
        tag, felt = None, False
        speaker = getattr(stream, "speaker", None)
        first_clause = 0 if getattr(speaker, "keep_phrases", False) else _speech.FIRST_CLAUSE
        for sentence in _speech.sentences(pieces, first_clause=first_clause):
            sentence, found = _emotion.split_tag(sentence)
            tag = found or tag
            text = human(spoken(sentence, max_sentences=50, max_chars=MAX_REPLY))
            why = self.unfit(text) if text else ""
            if why:
                log.info("Dropped a line (%s): %r", why, text[:120])
            if not text or why:
                self._dropped = True
                continue
            if tag or not felt:               # the face changes before the words do
                _emotion.emit(*_emotion.resolve(text, tag))
                tag, felt = None, True
            stream.say(text)
            said_back.append(text)
            whole = sum(1 for s in said_back if not s.rstrip().endswith((",", ";", ":", "-", "–", "—")))
            if whole >= self.max_sentences() or stream.cancelled:      # a first clause isn't a sentence
                break
        return said_back

    def clean_talk(self, raw: str) -> str:
        """A whole reply (not streamed) as Perch would say it: no tags, no invented life, not too long."""
        kept = [human(s) for s in _speech.sentences([raw])]
        for i, s in enumerate(kept):
            why = self.unfit(s) if s else ""
            if why:
                log.info("Dropped a line (%s): %r", why, s[:120])
                kept[i] = ""
        self._dropped = not any(kept)
        text = " ".join(filter(None, kept))
        if text:
            _emotion.emit(*_emotion.resolve(text, _emotion.split_tag(raw)[1]))
        return spoken(text, max_sentences=self.max_sentences())

    def finish_talk(self, said: str, text: str, *, streamed: bool, stream=None, fallback: str = "",
                    note: bool = False) -> str:
        """The end of every talk turn: a dodge when the model only invented a life, the one-time
        "what should I call you?", the memory learner, and remembering the exchange (`note`: tell
        the one call too; False when it made this reply itself)."""
        if self.is_debate:
            text = with_your_turn(text) if text else text
        if not text and self._dropped and not fallback:
            text = DEFLECT                       # the model only said what a person wouldn't: dodge, don't stall
        text = text or fallback or "Sorry, I lost my train of thought. Say that again?"
        if not text.rstrip().endswith("?"):           # one question at a time
            question = self._ask_name()
            if question:
                if streamed and stream is not None and not stream.cancelled:
                    stream.say(question)
                text = f"{text} {question}"
        if self.learner is not None and not self.is_debate:
            self.learner.note(said)
        self.remember(said, text, note=note)
        return text

    def _reply_streaming(self, said: str, stream) -> str:
        """Speak each sentence of the reply as soon as the model has written it."""
        said_back: list[str] = []
        system = self.system()
        prompt = self._debate_prompt(said) if self.is_debate else self.prompt(said)
        pieces = _speech.stream_field(self.llm, system, prompt, CHAT_SCHEMA, "reply",
                                      temperature=CHAT_TEMPERATURE)
        try:
            self.speak_sentences(pieces, stream, said_back)
            if self.is_debate and not stream.cancelled:
                last = " ".join(said_back)
                if not re.search(r"your turn\.?$", last, re.IGNORECASE):
                    stream.say(YOUR_TURN)
                    said_back.append(YOUR_TURN)
        except Exception as e:  # noqa: BLE001 - a dull reply beats no reply
            log.warning("Chat reply failed: %s", e)
        finally:
            close = getattr(pieces, "close", None)
            if close:
                close()
        return " ".join(said_back)

    def reply(self, said: str, fallback: str = "") -> str:
        """Perch's answer to `said`, remembered. Falls back to `fallback` if the model fails."""
        self._expire()
        said = " ".join(said.split())
        self.turn_said = said
        if self.debate_ends(said):
            won = re.search(r"\b(?:you win|you won|i concede|i give up|give up)\b", said, re.I)
            text = ("You win. Good debate." if won else "Fair enough. Good debate.")
            self.end_debate()
            self.remember(said, text)
            return text
        if not self.is_debate and DEBATE_START.search(said):
            self.begin_debate(said)
        text = ""
        self._dropped = False
        streamed = False
        stream = _speech.current()
        if self.llm is not None and stream is not None and hasattr(self.llm, "stream_json"):
            text = self._reply_streaming(said, stream)
            streamed = bool(text)
        elif self.llm is not None:
            try:
                text = self.clean_talk(str(json.loads(self._ask(said))["reply"]))
            except Exception as e:  # noqa: BLE001 - a dull reply beats no reply
                log.warning("Chat reply failed: %s", e)
        return self.finish_talk(said, text, streamed=streamed, stream=stream, fallback=fallback, note=True)


def make_chat(llm, settings, *, learn: bool = True) -> Chat:
    """The Chat the voice and typed loops use: Perch's character, the user's own tuning,
    and long-term memory (red/memory.py), learning from chats while Perch is idle."""
    from .memory import Learner, Memory
    home = settings.home
    memory = Memory(home)
    import os

    from . import companions

    def chattiness() -> str:
        # The user's own RED_CHATTINESS wins (as for idle life, red/idle.py); else the companion's level.
        if os.environ.get("RED_CHATTINESS", "").strip():
            return getattr(settings, "chattiness", "friendly")
        return companions.active(home).chattiness
    chat = Chat(llm, personality=lambda: read_personality(home), memory=memory,
                persona=lambda: companions.active(home), chattiness=chattiness,
                also_called=lambda: getattr(settings, "assistant_name", ""))
    chat.learner = Learner(memory, llm, quiet=chat.quiet_for)
    if learn:
        chat.learner.start()
    return chat