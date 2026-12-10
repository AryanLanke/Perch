"""The listening half of VoiceApp: who a sentence is for, recording, the cut-off take-back, doubt."""

from __future__ import annotations

import dataclasses
import logging
import re
import time
from . import companions
from .conversation import ECHO_GUARD_SECONDS, addressed_elsewhere, dictation_like, foreground_title, is_echo
from .smalltalk import is_check_in, sounds_finished
from .transcript import clean_transcript
from .unsure import Heard, keep_label, settle


log = logging.getLogger("red")


# In a debate the user needs longer to think of their reply than for "anything else?".
DEBATE_FOLLOW_UP_SECONDS = 15.0
CHECK_IN_FOLLOW_UP_SECONDS = 20.0


# "Remy, switch to Perch" heard by the wake check (A-4): the caller's own switch waits for the command.
_SWITCH_WORD = re.compile(r"\b(?:switch\w*|swap\w*|change\w*|talk to|bring\w*)", re.IGNORECASE)


# --------------------------------------------------------------------------
# Voice mode
# --------------------------------------------------------------------------

# One or two words ("Hope.") might be the start of more: wait this long instead of the quick pause.
SHORT_REPLY_SILENCE = 0.8


# An answer to "Did you say ...?" (red/unsure.py) counts only this soon after the question.
UNSURE_ANSWER_SECONDS = 30.0


# Perch's last line helps Whisper hear the answer (red/stt.py context_prompt) when it ended this soon
# before: a follow-up, conversation mode, an answer to a question. A command minutes later is new.
CONTEXT_SECONDS = 60.0


class EarsMixin:
    """The listening half of VoiceApp."""

    def _stop_talking(self) -> None:
        if not self._interruptible and self._stream is None:
            return
        stream = self._stream
        if stream is not None:
            stream.cancel()
        try:
            self.voice.speaker.stop()
        except Exception:  # noqa: BLE001
            log.exception("Couldn't stop speaking")

    def _wait_while_paused(self) -> bool:
        """Another app has the microphone: conversation mode waits (the idle clock stops). False when it
        ended meanwhile."""
        conv = self.conversation
        if conv.paused:
            self._state("idle", "Paused: another app is using the microphone.")
        while conv.active:
            if conv.resume_recording():
                return True
            time.sleep(0.25)
        return False

    def _switch_to_called(self) -> None:
        """Woken as "Hey Asha" (or "Remy, ..."): that companion takes over.

        "Remy, switch to Perch" (A-4): the wake heard a switch word after the name, so the caller waits
        until the command is heard (`_settle_called`); the command's own switch is then the only handover."""
        name = getattr(self.listener, "wake_name", "") or ""
        self._called = ""
        if not name:
            return
        if _SWITCH_WORD.search(getattr(self.listener, "wake_text", "") or ""):
            self._called = name
            return
        self._become(name)

    def _settle_called(self, text: str) -> None:
        """The command after "Remy, ..." is heard: Remy takes over unless the command switches anyway."""
        name, self._called = self._called, ""
        if name and companions.switch_target(text, self.settings.home) is None:
            self._become(name)

    def _become(self, name: str) -> None:
        if name == "assistant":                     # the user's own name for the assistant (A-5): no switch
            return
        try:
            if name != companions.active_id(self.settings.home):
                companions.set_active(name, self.settings.home)
                log.info("Woken by name: %s takes over", name)
        except Exception:  # noqa: BLE001 - an unknown name: whoever is on duty answers
            log.warning("Couldn't switch to %r", name, exc_info=True)

    def _who(self) -> tuple[list[str], list[str]]:
        """(the companions' names, the contacts' names), read once."""
        if self._names is None:
            own = ["perch"]
            if self.settings.assistant_name:
                own.append(self.settings.assistant_name.lower())     # A-5: "Nova, ..." is for Perch too
            contacts: list[str] = []
            try:
                own += [c.name.lower() for c in companions.load_all(self.settings.home).values()]
            except Exception:  # noqa: BLE001
                log.debug("No companion names for the addressee check", exc_info=True)
            try:
                from .tools.mail import load_contacts
                contacts = list(load_contacts(self.settings.contacts_path))
            except Exception:  # noqa: BLE001
                log.debug("No contacts for the addressee check", exc_info=True)
            self._names = (sorted(set(own)), contacts)
        return self._names

    def _not_for_me(self, text: str, conversation: bool) -> str:
        """Why `text` isn't for Perch ("echo", "for claude", "dictation"), or "" when it is."""
        if self._last_said and is_echo(text, self._last_said):
            return "echo"
        own, contacts = self._who()
        who = addressed_elsewhere(text, contacts=contacts, own_names=own)
        if who:
            return f"for {who}"
        if dictation_like(text, foreground_title(), own_names=own):
            return "dictation"
        return ""

    def _echo_guard(self) -> None:
        """Open the microphone a moment after Perch stops talking, so the room's echo isn't heard."""
        wait = self._spoke_at + ECHO_GUARD_SECONDS - time.monotonic()
        if 0 < wait <= ECHO_GUARD_SECONDS:
            time.sleep(wait)

    def _record(self, follow_up: bool, prefix=None, conversation: bool = False):
        """Record one command. `prefix`: speech heard with the wake word, to carry on from.
        In conversation mode it waits for speech as long as the conversation has left (60 s).

        Returns (audio, its transcript (a red.unsure.Heard) if a pause check already made one, what the
        recording measured: how long the pause was, and when the text was ready).
        """
        heard: dict = {}
        stats: dict = {}
        if self._resume_watch is not None:
            self._resume_watch.expire()     # the previous turn's watch: this recording owns the mic now
            self._resume_watch = None
        # A2g: an unfinished thought waits longer than a finished sentence — the user's own learned
        # pause (red/pauses.py) when there are enough samples, else RED_UNFINISHED_WAIT.
        unfinished_wait = self.pauses.wait or self.settings.unfinished_wait_seconds

        def is_complete(audio):
            # A short pause: if what you said so far is a whole sentence,
            # stop now and keep this transcript instead of making another.
            start = time.perf_counter()
            words = self._hear(audio)
            text = words.text
            heard.update(size=getattr(audio, "size", None), text=words,
                         seconds=time.perf_counter() - start)
            if not sounds_finished(text):
                return unfinished_wait      # "open Edge and...": wait the longer spell, transcript ready
            # "Hope." or "Yes." may be the start of more: a little longer for one or two words.
            return True if len(text.split()) >= 3 else max(SHORT_REPLY_SILENCE, 0.0)

        kwargs: dict = {"stats": stats}
        if follow_up:
            timeout = self.settings.follow_up_seconds
            if self.chat.is_debate:
                timeout = max(timeout, DEBATE_FOLLOW_UP_SECONDS)
            elif timeout > 0 and is_check_in(self._last_said):
                timeout = max(timeout, CHECK_IN_FOLLOW_UP_SECONDS)
                kwargs["max_seconds"] = timeout + self.settings.max_command_seconds
            kwargs["start_timeout"] = timeout
        if conversation:
            wait = max(1.0, self.conversation.idle_left())
            kwargs["start_timeout"] = wait
            # The command's own limit counts from when you start talking, not from the wait.
            kwargs["max_seconds"] = wait + self.settings.max_command_seconds
        kwargs["stop_event"] = self.conversation.stop      # the mic button (zip) stops it at once
        if self.settings.mic_mode == "button":
            # Only the second tap ends it, never a pause: no speculative ending, and the quiet spell
            # is longer than the recording itself, so the endpointer can't cut in.
            kwargs["silence_seconds"] = kwargs.get("max_seconds", self.settings.max_command_seconds) + 1.0
        elif self.settings.quick_end_silence_seconds > 0:
            kwargs["is_complete"] = is_complete
            # The endpointer's full wait must reach the unfinished spell, or it would cut in first.
            kwargs["silence_seconds"] = max(self.settings.end_silence_seconds, unfinished_wait)
            if self.settings.pause_learning:
                kwargs["on_pause"] = self.pauses.learn      # measure the pauses you talk through
        if prefix is not None:
            kwargs["prefix"] = prefix
        self._recording = True
        try:
            audio = self.voice.record(**kwargs)
        finally:
            self._recording = False
        if heard and heard["size"] == getattr(audio, "size", None):
            return audio, heard["text"], stats
        return audio, None, stats

    # --- the take-back watch (A2g) ---------------------------------------------

    def _start_resume_watch(self, audio) -> None:
        """Hold the mic open a moment after the cut: the pause may have been only a breath mid-thought."""
        self._resume_watch = None
        s = self.settings
        mic_factory = getattr(self.voice, "mic_factory", None)
        if mic_factory is None or s.mic_mode == "button" or s.take_back_seconds <= 0 or s.cut_log_seconds <= 0:
            return                              # button mode: the cut is your own tap, nothing to take back
        from .audio import ResumeWatch
        try:
            self._resume_watch = ResumeWatch(
                audio, mic=mic_factory(), take_back=s.take_back_seconds, hold=s.cut_log_seconds,
                silence_seconds=s.end_silence_seconds, max_seconds=s.max_command_seconds,
                on_resume=self._take_back,
                speaking=self._reply_started,
                stop_event=self.conversation.stop).start()
        except Exception:  # noqa: BLE001 - the turn answers without the watch
            log.exception("Couldn't start the take-back watch")

    def _reply_started(self) -> bool:
        stream = self._stream
        return (
            (stream is not None and stream.first_word_at is not None)
            or bool(getattr(self.voice.speaker, "speaking", False))
        )

    def _take_back(self) -> None:
        """You carried on talking: stop the half reply. Called on the watch's thread, like interrupt()."""
        stream = self._stream
        if stream is not None:
            stream.cancel()
        try:
            self.voice.speaker.stop()
        except Exception:  # noqa: BLE001
            log.exception("Couldn't stop the half reply")

    def _cut_off(self) -> bool:
        watch = self._resume_watch
        return watch is not None and watch.resumed

    def _rejoin(self, tool, *, follow_up: bool, prefix, conversation: bool,
                drop_chat: bool = False, drop_one: bool = False):
        """Answer the whole thought, once: wait for the continuation, roll the half exchange out of
        the histories it reached, and run the turn again on both parts joined. No new watch starts
        on the rejoin, so this happens at most once."""
        watch, self._resume_watch = self._resume_watch, None
        watch.wait(timeout=watch.max_seconds + watch.hold + 2.0)
        watch.expire()
        if self.conversation.paused or self.conversation.stop.is_set():
            return "", tool, False
        if drop_chat:
            self.chat.drop_last()
        if drop_one and self.chat.one is not None:
            self.chat.one.drop_last()
        audio = watch.joined()
        if audio is None:
            audio = watch.first         # the continuation never came: the first part, answered fresh
        logging.getLogger("red.commands").info("Cut-off: answering both parts joined (%d samples)",
                                               getattr(audio, "size", 0))
        return self._exchange(tool, follow_up=follow_up, prefix=prefix, conversation=conversation,
                              rejoin=audio)

    def _hear(self, audio) -> Heard:
        """The transcript with Whisper's word confidence when the transcriber gives it (hear()), so Perch
        can ask about a word it isn't sure of (red/unsure.py); plain text from one that doesn't."""
        transcriber = self.voice.transcriber
        context = self._context()
        extra = {"context": context} if context else {}
        hear = getattr(transcriber, "hear", None)
        if callable(hear) and getattr(self.settings, "ask_when_unsure", True):
            heard = hear(audio, **extra)
            return dataclasses.replace(heard, text=(heard.text or "").strip())
        return Heard((transcriber.transcribe(audio, **extra) or "").strip())

    def _context(self) -> str:
        """What Perch said a moment ago, for Whisper to hear the answer in context (red/stt.py), or ""."""
        if not getattr(self.settings, "hear_in_context", True) or not self._last_said:
            return ""
        if time.monotonic() - self._spoke_at > CONTEXT_SECONDS:
            return ""
        return self._last_said

    def _expected_names(self) -> frozenset[str]:
        """The names Whisper was told to expect (its hotwords): never asked about (red/unsure.py)."""
        words = getattr(self.voice.transcriber, "hotwords_text", None)
        try:
            text = words() if callable(words) else ""
        except Exception:  # noqa: BLE001
            text = ""
        return frozenset(w for n in (text or "").split(",") for w in n.split() if w)

    def _settle_doubt(self, text: str):
        """The answer to "Did you say ...?". Returns (the sentence to go on with, settled, a reply to say
        instead of going on)."""
        pending, self._unsure = self._unsure, None
        again, self._asked_again = self._asked_again, False
        if again:
            return text, True, None                   # said once more after a plain "no": as heard
        if pending is None:
            return text, False, None
        d, asked_at = pending
        if time.monotonic() - asked_at > UNSURE_ANSWER_SECONDS:
            return text, False, None                   # long ago: a new sentence, not an answer
        commands_log = logging.getLogger("red.commands")
        kind, sentence = settle(d, text)
        if kind == "again":
            commands_log.info("%r -> did you say %r? no", d.text, d.word)
            self._asked_again = True
            return text, True, "Say it once more?"
        if kind == "drop" or sentence is None:
            return text, False, None
        commands_log.info("%r -> %r (asked about %r)", d.text, sentence, d.word)
        keep_label(self.settings.logs_dir / "heard-fixes.jsonl", d.text, sentence, d.word, d.probability)
        return sentence, True, None

    def _clean(self, text: str) -> str:
        """Fillers and self-corrections out, the way Wispr Flow does it (red/transcript.py)."""
        cleaned = clean_transcript(text)
        if cleaned != text:
            log.info("Heard %r, understood %r", text, cleaned)
        return cleaned
