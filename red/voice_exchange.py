"""The talking half of VoiceApp: one exchange (route, run, speak) and its follow-up steps."""

from __future__ import annotations

import logging
import re
import threading
import time
from . import companions, events
from .conversation import asks_red, end_phrase, for_me_answer, same_request, without_repeat
from .executor import run_later
from .llm import LLMError
from .router import RouteError, Router
from .smalltalk import dismissal_reply, is_check_in, is_filler, is_goodbye, normalize, quick_reply
from .speech import SpeechStream, speaking_to
from .typed_mode import steps_reply
from .unsure import doubt
from .voice_common import CONTEXT_LINES, Timing, asks_back, talk_only


log = logging.getLogger("red")


# Tools that tell you something. After their answer Perch asks if you want
# more and keeps listening; after an action it goes quiet.
INFO_TOOLS = frozenset({"answer", "look_up", "weather", "news", "describe_screen"})


# The user's own wording first. Taken in turn, so the same one never comes twice in a row.
FOLLOW_UP_QUESTIONS = (
    "Anything more you want to know about it?",
    "Want to know more?",
    "Anything else you want to know about it?",
    "Should I go into more detail?",
)


# In conversation mode these answer a question; they don't end the conversation.
_JUST_NO = re.compile(r"(?:no|nope|nah|not really|no thanks|no thank you)[.!?]*")


PRIME_EVERY_SECONDS = 60.0          # the chat prompt is read ahead when Perch wakes, at most this often


class ExchangeMixin:
    """The talking half of VoiceApp."""

    def _exchange(self, tool, *, follow_up: bool, prefix=None, conversation: bool = False, rejoin=None):
        """Listen once and answer. Returns (last reply, tool, whether to keep listening).

        `prefix`: "Hey Perch, open..." said in one breath. You're already talking, so no chime:
        the recording carries on from it, and "Hey Perch" is taken off the transcript.
        `conversation`: conversation mode. No chime each turn (the rising one said it), no "I didn't hear
        anything", and a sentence that isn't for Perch is let go quietly.
        `rejoin`: audio of a whole thought whose first half was cut off (A2g). Answer it without
        recording again, and without another take-back watch: one rejoin at most.

        The turn runs in four steps, each its own method; a step that has settled the turn returns the
        result, and None means "carry on": _transcribe, _screen, _shortcuts, then _route_and_act.
        """
        mic_pauses = self.conversation.mic_pauses
        if self.conversation.paused:
            return "", tool, False
        if rejoin is None:
            self._state("listening", "Listening...")
            if not follow_up:
                self._prime_chat()
            if prefix is None and not conversation:
                self.voice.chime()
            if follow_up or conversation:
                self._echo_guard()
        timer = Timing(self.settings)
        done, heard, text = self._transcribe(tool, timer, follow_up=follow_up, prefix=prefix,
                                             conversation=conversation, rejoin=rejoin, mic_pauses=mic_pauses)
        if done is not None:
            return done
        done, text, settled = self._screen(text, tool, follow_up=follow_up, conversation=conversation)
        if done is not None:
            return done
        done = self._shortcuts(text, heard, settled, tool, follow_up=follow_up, conversation=conversation)
        if done is not None:
            return done
        return self._route_and_act(text, tool, timer, follow_up=follow_up, prefix=prefix,
                                   conversation=conversation, mic_pauses=mic_pauses)

    def _transcribe(self, tool, timer, *, follow_up, prefix, conversation, rejoin, mic_pauses):
        """Record (or take the rejoined audio) and turn it into text: (result or None, heard, text)."""
        conv = self.conversation
        if rejoin is not None:
            audio, early, stats = rejoin, None, {}
        else:
            audio, early, stats = self._record(follow_up, prefix, conversation)
        timer.recorded(quick=early is not None, stats=stats)
        if conv.mic_pauses != mic_pauses:
            return ("", tool, False), None, ""
        if getattr(audio, "size", 0) == 0:
            if conversation and not conv.stop.is_set():
                conv.end("idle")                       # the 60 s of silence ran out: chime and zip
            if conversation or conv.stop.is_set():
                return ("", tool, False), None, ""     # silence, or zipped: no words
            if follow_up:
                if self.chat.is_debate:
                    self.chat.end_debate()   # they stopped answering: the debate is over
                return ("", tool, False), None, ""     # nothing more to do: just go quiet
            last = "I didn't hear anything. Could you say it again?"
            self._say(last)
            return (last, tool, True), None, ""
        if rejoin is None:
            self._start_resume_watch(audio)
        self.mic_level.heard(audio)
        self._state("thinking", "")
        heard = early if early is not None else self._hear(audio)
        if conv.mic_pauses != mic_pauses:
            return ("", tool, False), None, ""
        text = self._clean(heard.text)
        timer.mark("transcribe")
        if prefix is not None:
            from .wakeword import strip_wake_phrase
            text = strip_wake_phrase(text, getattr(self.listener, "wake_personal", frozenset()))
            if not text:
                # Only "Hey Perch" after all: ask for the command the usual way.
                return self._exchange(tool, follow_up=follow_up), None, ""
        if self._called:
            self._settle_called(text)
        if not text:
            if conversation or conv.stop.is_set():
                return ("", tool, conversation), None, ""
            last = "Sorry, I didn't catch that. Could you say it again?"
            self._say(last)
            return (last, tool, True), None, ""
        return None, heard, text

    def _screen(self, text, tool, *, follow_up, conversation):
        """Is this sentence for Perch? (result or None, the text to use, whether the user settled a doubt)."""
        commands_log = logging.getLogger("red.commands")
        held, self._held = self._held, ""
        for_red = False
        if held:
            # The answer to "For me?": yes runs the held sentence, saying it again runs it, no lets it go.
            answer = for_me_answer(text)
            if answer is False:
                commands_log.info("%r -> not for me (said so)", held)
                return ("", tool, conversation), text, False
            if answer is True:
                commands_log.info("%r -> for me (said yes)", held)
                text, for_red = held, True
            elif same_request(text, held):
                for_red = True
        text, settled, reply = self._settle_doubt(text)
        if reply is not None:
            self._say(reply)
            return (reply, tool, True), text, settled
        if settled:
            for_red = True                         # the answer to "Did you say ...?" is for Perch
        settled = settled or bool(held)
        if asks_red(text, self._who()[0]):
            for_red = True
        text = without_repeat(text)                # "I said write a code..." -> "Write a code..."
        if follow_up or conversation:
            why = self._not_for_me(text, conversation)
            if why == "dictation" and for_red:
                why = ""                           # "for me", "can you", "I said...": for Perch after all
            if why == "dictation":
                # Only a guess: never drop it silently (docs/archive/plan-v1.md 1, stage 2). Ask, and keep the sentence.
                commands_log.info("%r -> for me? (sounds like dictation)", text)
                self._held = text
                last = "For me?"
                self._say(last)
                return (last, tool, True), text, settled
            if why:
                # Perch's own echo, "Claude, ...", or dictation into the editor in front: let it go.
                commands_log.info("%r -> not for me (%s)", text, why)
                if why != "echo":
                    events.emit("not_for_me", text=text, reason=why)
                return ("", tool, conversation), text, settled
        return None, text, settled

    def _shortcuts(self, text, heard, settled, tool, *, follow_up, conversation):
        """Things answered without the router: zip, filler, "did you say", goodbye, name, small talk.

        Returns (last reply, tool, keep listening) when one applied, else None.
        """
        commands_log = logging.getLogger("red.commands")
        conv = self.conversation
        kind = end_phrase(text)
        if kind == "zip" or (kind == "end" and conversation):
            # "Zip it", "not now", "that's all": the falling chime and the zipped mouth, no words.
            commands_log.info("%r -> %s", text, "zip" if kind == "zip" else "end of the conversation")
            events.emit("heard", text=text)
            conv.zip("said")
            return "", tool, False
        if conversation:
            conv.heard()
        self.out(f"You said: {text}")
        events.emit("heard", text=text)            # the bubble shows the user's words (docs/archive/plan-v1.md 0.1 item 11)
        if is_filler(text):
            # "you know", "hmm": nothing to do. Said first, you're probably
            # still thinking, so listen once more; in a follow-up, go quiet.
            commands_log.info("%r -> filler, ignored", text)
            return "", tool, not follow_up
        unsure = None if settled else doubt(heard, text, names=self._expected_names())
        if unsure is not None:
            # Never silently wrong (docs/archive/plan-v1.md 4b step 6): a word that matters is unsure and the beam had
            # another word there. Ask, and keep the sentence for the answer.
            commands_log.info("%r -> did you say %r or %r? (p %.2f)", text, unsure.word, unsure.alternative,
                              unsure.probability)
            self._unsure = (unsure, time.monotonic())
            last = unsure.question()
            self._say(last)
            return last, tool, True
        if self.chat.debate_ends(text):
            # "stop", "you win", "I give up": Chat closes the debate in its own words.
            last = self.chat.reply(text)
            self._say(last)
            return last, tool, False
        if follow_up and is_goodbye(text):
            just_no = _JUST_NO.fullmatch(text.strip().lower()) is not None
            if just_no and is_check_in(self._last_said):
                commands_log.info("%r -> declined check-in, still listening", text)
                return "", tool, True
            self.chat.end_debate()
            if conversation and not just_no:
                commands_log.info("%r -> end of the conversation", text)
                conv.zip("said")                   # "stop", "nothing else", "I'm done": the zip
                return "", tool, False
            last = "Okay."
            self._say(last)
            return last, tool, False
        bye = dismissal_reply(text)
        if bye is not None:
            commands_log.info("%r -> dismissed", text)
            self._say(bye)
            conv.end("said")
            return bye, tool, False
        # After every reply Perch keeps listening for a follow-up (RED_FOLLOW_UP_SECONDS), even after an
        # action, so a follow-up said right away is never lost (2026-11-14: 23 of 40 replies lost one).
        named = self.chat.take_name(text)          # "call me Ari" (red/memory.py)
        if named is not None:
            commands_log.info("%r -> name", text)
            self._say(named)
            return named, tool, True
        stopped = self._stop_own_song(text)
        if stopped is not None:                    # "stop" after a song Perch put on by itself
            commands_log.info("%r -> stop the idle song", text)
            self._say(stopped)
            return stopped, tool, False
        switched = companions.handle_switch(text, self.settings.home)   # "switch to Remy"
        if switched is not None:
            commands_log.info("%r -> switch companion", text)
            self.chat.remember(text, switched)
            self._say(switched)
            return switched, tool, True
        quick = quick_reply(text, name=self.chat.user_name())
        if ((follow_up or conversation) and is_check_in(self._last_said)
                and normalize(text) in ("i'm not funny", "i am not funny")):
            # Whisper heard "not fine" as "not funny" during a check-in. Ask to confirm.
            quick = "Did you say you're not doing okay?"
        if quick is not None:
            commands_log.info("%r -> small talk", text)
            self.chat.remember(text, quick)
            self._say(quick)
            return quick, tool, True
        return None

    def _route_and_act(self, text, tool, timer, *, follow_up, prefix, conversation, mic_pauses):
        """Work out which tool the sentence means (or that it is plain talk), then run it and speak."""
        self._state("thinking", f"“{text}”")
        one = self._one_call(text)
        talk = self._talk
        called_one = False              # did this turn go through the one call (its thread to roll back)?
        try:
            plain = talk_only(text, tool, self.settings)
            if one is not None:
                # One call (red/understand.py): a command the fast path knows runs at once; anything
                # else is understood below, inside the speech stream, so talk is spoken as it's written.
                fast = self.router.fast_route(text, context=self.chat.history(CONTEXT_LINES))
                steps = [(text, fast)] if fast is not None else None
                timer.mark("route" if fast is not None else "gate")
            elif plain:
                # Plain talk: straight to the chat, no router call first (red/gate.py).
                steps = [(text, Router.talk_route())]
                timer.mark("gate")
            else:
                steps = self.router.route_many(text, context=self.chat.history(CONTEXT_LINES))
                timer.mark("route")
        except (RouteError, LLMError) as e:
            log.warning("Couldn't route %r: %s", text, e)
            last = "Sorry, I didn't understand that. Could you say it another way?"
            self._say(last)
            return last, tool, True
        if self.conversation.mic_pauses != mic_pauses:
            return "", tool, False
        if self._cut_off():
            # You carried on talking while Perch was thinking: nothing said or remembered yet.
            return self._rejoin(tool, follow_up=follow_up, prefix=prefix, conversation=conversation)
        if steps is not None and len(steps) > 1:
            return self._run_steps(text, steps, timer)
        # Answers and chat are spoken sentence by sentence while the model
        # writes them (red/speech.py); actions just return their reply.
        stream = SpeechStream(self.voice.speaker, on_text=self._speaking)
        self._stream = stream
        if steps is None:
            try:
                with speaking_to(stream):
                    called_one = True
                    understood = one.understand(text, tools=not plain)
            except (RouteError, LLMError) as e:
                log.warning("Couldn't understand %r: %s", text, e)
                self._stream = None
                stream.cancel()
                last = "Sorry, I didn't understand that. Could you say it another way?"
                self._say(last)
                return last, tool, True
            timer.mark("understand")
            if self.conversation.mic_pauses != mic_pauses:
                stream.cancel()
                self._stream = None
                return "", tool, False
            if self._cut_off():
                # The half answer may already be streaming: roll it out of both histories.
                return self._rejoin(tool, follow_up=follow_up, prefix=prefix, conversation=conversation,
                                    drop_chat=understood.is_talk, drop_one=True)
            if understood.is_talk:
                said_it = understood.text
                steps = [(text, Router.talk_route())]
                talk = lambda _said, _fallback: said_it      # noqa: E731 - already said (and remembered)
            else:
                steps = [(text, understood.route)]
        return self._act(text, steps[0][1], stream, talk, called_one, timer, follow_up=follow_up,
                         prefix=prefix, conversation=conversation)

    def _act(self, text, route, stream, talk, called_one, timer, *, follow_up, prefix, conversation):
        """Run one routed command (or the chat), speak the reply and say whether to keep listening."""
        logging.getLogger("red.commands").info("%r -> %s", text, route.to_json())
        tool = route.tool
        if tool == "check_repos":
            self._state("thinking", "Checking your repos...")
        try:
            with speaking_to(stream):
                last = self.executor.execute(text, route, talk=talk)
            question = ""
            if route.is_none:
                timer.mark("chat")
                again = True
            else:
                timer.mark("act")
                self.chat.remember(text, last)
                if tool in INFO_TOOLS and self.executor.last_status == "ok":
                    # An answer: ask if they want more, and listen for it.
                    question = self._follow_up_question(last)
                    last = f"{last.rstrip()} {question}" if question else last
                    again = True
                else:
                    # After an action too: "open Spotify" ... "and play something" must not be lost.
                    again = True
            if stream.used:
                self._finish_stream(stream, last, question, timer)
            else:
                timer.first_word()
                self._say(last, self.executor.last_details, meanwhile=self.executor.last_later)
        finally:
            self._allow_interrupt(False)
            self._stream = None
        if self._cut_off():
            # You talked over the reply: roll the half exchange back and answer the whole thought.
            return self._rejoin(tool, follow_up=follow_up, prefix=prefix, conversation=conversation,
                                drop_chat=True, drop_one=called_one)
        self.executor.last_later = None
        timer.mark("speak")
        timer.log(text, route.tool)
        advice = None if self._interrupted else self.mic_level.advice()
        if advice:
            self._say(advice)                   # once a week at most (red/mic_level.py)
        if self._interrupted:
            # Cut off by "Hey Perch": listen for what you say next, right away.
            self._interrupted = False
            again = True
        return last, tool, again

    def _run_steps(self, text: str, steps, timer):
        """Several commands in one sentence: each in order, checked and confirmed like one.

        Stops at the first one that fails or that you say no to, and says which.
        """
        done: list[tuple[str, str, str]] = []
        laters = []
        for part, route in steps:
            logging.getLogger("red.commands").info("%r -> %s", part, route.to_json())
            self._state("thinking", f"“{part}”")
            reply = self.executor.execute(part, route, talk=self._talk)
            status = self.executor.last_status
            if self.executor.last_later is not None:
                laters.append(self.executor.last_later)
                self.executor.last_later = None
            done.append((part, reply, status))
            if status in ("error", "cancelled"):
                break
            self.chat.remember(part, reply)
        timer.mark("act")
        last = steps_reply(done, len(steps))
        tools = [route.tool for _, route in steps[:len(done)]]
        failed = done[-1][2] == "error"
        again = True                      # keep listening for a follow-up, as after one command
        if not failed and done[-1][2] != "cancelled" and any(t in INFO_TOOLS for t in tools):
            question = self._follow_up_question(last)
            last = f"{last} {question}" if question else last
            again = True

        def meanwhile():
            for later in laters:          # bring each opened window to the front, in order
                run_later(later)
        timer.first_word()
        self._say(last, self.executor.last_details, meanwhile=meanwhile if laters else None)
        timer.mark("speak")
        timer.log(text, "+".join(tools))
        return last, tools[-1], again

    # --- helpers -------------------------------------------------------------

    def _one_call(self, text: str):
        """The OneCall for this sentence (red/understand.py), or None for the old two-call path."""
        if not getattr(self.settings, "one_call", False) or self.chat is None or self.chat.llm is None:
            return None
        one = self.chat.one or self.chat.bind_router(self.router)
        from .understand import handles
        return one if handles(text, self.chat) else None

    def _stop_own_song(self, text: str) -> str | None:
        idle = getattr(self, "idle", None)
        if idle is None:
            return None
        return idle.stop_reply(text, lambda: self.executor.registry.get("stop_music").run())

    def _prime_chat(self) -> None:
        """Perch just woke: let the model read the chat prompt (and load, if it was unloaded)
        while you talk, so the reply only has your words left to read. At most once a minute."""
        if not getattr(self.settings, "chat_first", False) or self.chat is None:
            return
        now = time.monotonic()
        if now - getattr(self, "_primed_at", -PRIME_EVERY_SECONDS) < PRIME_EVERY_SECONDS:
            return
        self._primed_at = now
        threading.Thread(target=self.chat.prime, name="red-prime", daemon=True).start()

    def _follow_up_question(self, answer: str) -> str:
        """Offer more detail at conversational chattiness levels."""
        if (self.chat.level() == "quiet" or asks_back(answer)
                or self.settings.follow_up_seconds <= 0 or self.chat.is_debate):
            return ""
        question = FOLLOW_UP_QUESTIONS[self._next_question % len(FOLLOW_UP_QUESTIONS)]
        self._next_question += 1
        return question
