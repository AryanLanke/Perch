"""Entry point.

    python -m red                          voice: press Ctrl+Alt+R or say "Hey Red", then speak
    python -m red --typed                  type commands instead of speaking
    python -m red --dry-run                type commands, only show the tool calls
    python -m red setup                    download the LLM backend, the model and the voice models
    python -m red doctor                   check that everything Red needs is in place
    python -m red mcp                      an MCP server over stdio, for another app to use Red's tools
    python -m red app                      open the setup and settings window
    python -m red voice-setup              say "Hey Red" a few times so Red learns your voice
    python -m red wake-test                see what the wake word hears from your microphone
    python -m red wake-test --record       record your own "Hey Red" takes (about 5 minutes)
    python -m red wake-test --replay       score the wake word on those recordings, offline
    python -m red wake-test --learn        learn how Whisper hears your "Hey Red" from them
    python -m red background               run Red with no window (closing PowerShell won't stop it)
    python -m red hotkey                   watch Ctrl+Alt+R and start Red when it isn't running
    python -m red stop                     stop the hidden Red; status says whether it runs
    python -m red startup on|off           start Red when you sign in, or stop doing that
    python -m red google-login             optional: let Red use your Gmail, Calendar and Contacts
    python -m red google-logout            sign Red out of Google again
    python -m red route "open Downloads"   show the tool call for one command (never runs it)
    python -m red run "open Downloads"     run one typed command

Destructive actions (shutdown, restart) always ask first: aloud in voice
mode, typed in typed mode.
"""

from __future__ import annotations

import argparse
import dataclasses
import functools
import logging
import os
import re
import shutil
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import companions, events
from .allowlist import AllowlistError, load_allowlist
from .confirm import Ask, typed_ask, with_fallback
from .config import Settings, load_settings
from .executor import Executor, run_later
from .llm import LLMError, connect, keep_ollama_alive
from .router import RouteError, Router
from .chat import Chat, make_chat
from .conversation import (ECHO_GUARD_SECONDS, Conversation, OtherAppGuard, addressed_elsewhere, asks_red,
                           dictation_like, end_phrase, for_me_answer, foreground_title, is_echo, same_request,
                           without_repeat)
from .smalltalk import dismissal_reply, is_filler, is_goodbye, quick_reply, sounds_finished
from .transcript import clean_transcript
from .unsure import Heard, doubt, keep_label, settle
from .speech import SpeechStream, speaking_to
from .tools import default_registry

log = logging.getLogger("red")
STARTED = time.perf_counter()      # for the "Startup:" lines in red.log (plan.md task 2.3)


def since_start() -> float:
    return time.perf_counter() - STARTED

# How long to wait for you to start talking after the beep.
START_TIMEOUT_SECONDS = 8.0
# After chat, a reply that asks you something, or a failure, Red keeps
# listening (without "Anything else?": the chime says it's listening), up to
# this many follow-ups in a row, so it can never loop forever. After an
# action it just goes quiet.
MAX_FOLLOW_UPS = 6
# In a debate the user needs longer to think of their reply than for "anything else?".
DEBATE_FOLLOW_UP_SECONDS = 15.0
# How long the spoken reply may wait for a tool's follow-through work.
LATER_WAIT_SECONDS = 6.0
# Ollama unloads an idle model after keep_alive (5 minutes by default), and
# loading it again takes 10 seconds or more. While Red runs in voice mode it
# asks Ollama to keep the model loaded a little more often than that.
KEEP_WARM_SECONDS = 240.0

REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLE_ALLOWLIST = REPO_ROOT / "allowlist.example.toml"
EXAMPLE_REPOS = REPO_ROOT / "repos.example.toml"
EXAMPLE_CONTACTS = REPO_ROOT / "contacts.example.toml"

# Lines of the conversation the router sees, to understand "that series".
CONTEXT_LINES = 4

# "Remy, switch to Red" heard by the wake check (A-4): the caller's own switch waits for the command.
_SWITCH_WORD = re.compile(r"\b(?:switch\w*|swap\w*|change\w*|talk to|bring\w*)", re.IGNORECASE)

# Tools that tell you something. After their answer Red asks if you want
# more and keeps listening; after an action it goes quiet.
INFO_TOOLS = frozenset({"answer", "look_up", "weather", "news", "describe_screen"})
# The user's own wording first. Taken in turn, so the same one never comes twice in a row.
FOLLOW_UP_QUESTIONS = (
    "Anything more you want to know about it?",
    "Want to know more?",
    "Anything else you want to know about it?",
    "Should I go into more detail?",
)
VOICE_HELP = ("Voice needs the voice packages. Install them with "
              "'pip install -r requirements.txt', or use 'python -m red --typed'.")


# --------------------------------------------------------------------------
# Typed mode
# --------------------------------------------------------------------------

def _show(router: Router, command: str) -> None:
    try:
        route = router.route(command)
    except (RouteError, LLMError) as e:
        print(f"  error: {e}")
        return
    print(f"  {route.to_json()}")
    if route.destructive:
        print("  (destructive: will ask for confirmation)")
    logging.getLogger("red.commands").info("%r -> %s", command, route.to_json())


def _run(router: Router, executor: Executor, command: str, chat: Chat | None = None) -> None:
    if is_filler(command):
        print("  (nothing to do)")
        return
    named = chat.take_name(command) if chat is not None else None   # "call me Ari" (red/memory.py)
    if named is not None:
        print(f"  Red: {named}")
        return
    switched = companions.handle_switch(command)           # "switch to Remy"
    if switched is not None:
        print(f"  {switched}")
        if chat is not None:
            chat.remember(command, switched)
        return
    quick = dismissal_reply(command) or quick_reply(command, name=chat.user_name() if chat else None)
    if quick is not None:
        logging.getLogger("red.commands").info("%r -> small talk", command)
        print(f"  Red: {quick}")
        if chat is not None:
            chat.remember(command, quick)
        return
    try:
        steps = router.route_many(command, context=chat.history(CONTEXT_LINES) if chat else "")
    except (RouteError, LLMError) as e:
        print(f"  Sorry, I didn't get that. ({e})")
        return
    if len(steps) > 1:
        replies = []
        for part, step in steps:
            logging.getLogger("red.commands").info("%r -> %s", part, step.to_json())
            print(f"  -> {step.to_json()}")
            replies.append((part, executor.execute(part, step), executor.last_status))
            executor.finish()
            if replies[-1][2] in ("error", "cancelled"):
                break
        print(f"  Red: {steps_reply(replies, len(steps))}")
        return
    route = steps[0][1]
    logging.getLogger("red.commands").info("%r -> %s", command, route.to_json())
    if not route.is_none:
        print(f"  -> {route.to_json()}")
    talk = (lambda said, fallback: chat.reply(said, fallback=fallback)) if chat else None
    reply = executor.execute(command, route, talk=talk)
    executor.finish()
    if chat is not None and not route.is_none:
        chat.remember(command, reply)
    print(f"  Red: {reply}")
    if executor.last_details:
        for line in executor.last_details.splitlines():
            print(f"       {line}")


def steps_reply(done: list[tuple[str, str, str]], total: int) -> str:
    """One reply for several commands: each step's reply, or where it stopped and why.

    done is [(the words, the reply, the status)] for the steps that ran, in order.
    """
    said = [reply.strip() for _, reply, status in done if status not in ("error", "cancelled")]
    if done and done[-1][2] in ("error", "cancelled"):
        part, reply, status = done[-1]
        step = len(done)
        if status == "cancelled":
            said.append(f"I stopped at step {step}, {part}, so I didn't do the rest."
                        if step < total else f"I didn't do step {step}, {part}.")
        else:
            rest = " I stopped there." if step < total else ""
            said.append(f"Step {step}, {part}, didn't work: {reply.strip()}{rest}")
    return " ".join(s if s.endswith((".", "!", "?")) else s + "." for s in said)


def bind_conversation(registry, chat: Chat) -> None:
    """Give tools that answer questions the conversation, so "it" and "that" make sense."""
    for tool in registry:
        bind = getattr(tool, "bind_context", None)
        if callable(bind):
            bind(chat.history)
        bind = getattr(tool, "bind_memory", None)        # remember, what_you_know, forget
        if callable(bind) and getattr(chat, "memory", None) is not None:
            bind(chat.memory)


def _typed_loop(handle: Callable[[str], None], banner: str) -> None:
    print(banner)
    while True:
        try:
            command = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if command.lower() in {"quit", "exit"}:
            break
        if command:
            handle(command)


# --------------------------------------------------------------------------
# Voice mode
# --------------------------------------------------------------------------

# One or two words ("Hope.") might be the start of more: wait this long instead of the quick pause.
SHORT_REPLY_SILENCE = 0.8
# An answer to "Did you say ...?" (red/unsure.py) counts only this soon after the question.
UNSURE_ANSWER_SECONDS = 30.0
# Red's last line helps Whisper hear the answer (red/stt.py context_prompt) when it ended this soon
# before: a follow-up, conversation mode, an answer to a question. A command minutes later is new.
CONTEXT_SECONDS = 60.0
# In conversation mode these answer a question; they don't end the conversation.
_JUST_NO = re.compile(r"(?:no|nope|nah|not really|no thanks|no thank you)[.!?]*")


@dataclass
class Voice:
    """The voice parts, so tests can pass fakes instead of a microphone and models."""

    transcriber: object                        # stt.Transcriber
    speaker: object                            # tts.Speaker
    record: Callable[[], object]               # audio.record_command
    chime: Callable[[], None]                  # audio.chime
    listener_factory: Callable[..., object]    # listener.Listener
    make_ask: Callable[..., Ask]               # voice_confirm.spoken_ask
    mute_sound: Callable[[bool], None] | None = None   # audio.soft_chime: "microphone off/on"
    # red.conversation.play_sound: "start" (rising chime), "end" (falling chime and the zipper), "zip"
    conversation_sound: Callable[[str], None] | None = None
    # A fresh microphone for the take-back watch (A2g). None (the tests' fakes): no watch.
    mic_factory: Callable[[], object] | None = None


def load_voice(settings: Settings) -> Voice:
    """The real voice parts. Raises ImportError if the voice packages are missing."""
    from .audio import Microphone, chime, record_command, soft_chime
    from .listener import Listener
    from .stt import Transcriber, default_beam, hear_first_model
    from .voice_confirm import spoken_ask

    models = settings.models_dir
    # Hear at once (A2h): the small stand-in hears first when the big model has one and its files are here;
    # SpeechLoad swaps the big model in once it has loaded (Transcriber.upgrade_to).
    big = settings.whisper_model
    first = hear_first_model(big, models / "whisper") if getattr(settings, "hear_at_once", True) else None
    # The beam per model (red/stt.py default_beam): greedy for base.en and tiny.en, which heard as well
    # that way on test voices; beam 5 for small.en and the large-v3 family, which heard the user's own
    # voice best with it (A2e). 8 threads on a PC with the cores (scripts/voice_bench.py).
    transcriber = Transcriber(models / "whisper", first or big, settings.whisper_device,
                              beam_size=default_beam(first or big),
                              cpu_threads=8 if (os.cpu_count() or 0) >= 12 else 0,
                              hotwords=vocabulary(settings),
                              vocabulary_file=settings.vocabulary_path)
    transcriber.upgrade_target = big if first else None
    return Voice(
        transcriber=transcriber,
        speaker=make_speaker(settings),
        record=functools.partial(record_command,
                                 max_seconds=settings.max_command_seconds,
                                 silence_seconds=settings.end_silence_seconds,
                                 quick_silence=settings.quick_end_silence_seconds,
                                 speculate_after=settings.speculate_after_seconds,
                                 start_timeout=START_TIMEOUT_SECONDS),
        chime=chime,
        listener_factory=Listener,
        make_ask=spoken_ask,
        mute_sound=soft_chime,
        conversation_sound=functools.partial(_conversation_sound, settings.home),
        mic_factory=Microphone,
    )


def _conversation_sound(home: Path, kind: str) -> None:
    """The conversation chimes and the zipper, from the active companion's sound pack when it has one."""
    from .conversation import play_sound
    try:
        pack = companions.active(home).sounds
    except Exception:  # noqa: BLE001 - no pack: the made zipper
        pack = None
    play_sound(kind, pack, home)


def make_speaker(settings: Settings):
    """Kokoro (natural) with Piper behind it, or Piper alone (RED_TTS=piper)."""
    from .tts_kokoro import make_speaker as make
    return make(settings)


def vocabulary(settings: Settings) -> str:
    """Whisper's hotwords: the user's name, the companions' names, assistant and browser names, the
    folders and apps you can name, and your contacts (the most useful first; the list is kept short)."""
    from .stt import command_vocabulary

    names: list[str] = []
    first: list[str] = []
    try:
        from .memory import Memory
        who = Memory(settings.home).name()
        if who:
            first.append(who)
    except Exception:  # noqa: BLE001 - no memory yet is fine
        log.debug("No name for Whisper's vocabulary", exc_info=True)
    try:
        from . import companions
        first += [c.name for c in companions.load_all(settings.home).values()]
    except Exception:  # noqa: BLE001
        log.warning("Couldn't read the companions for Whisper's vocabulary", exc_info=True)
    try:
        from .allowlist import load_allowlist
        from .known_folders import FOLDER_IDS
        allow = load_allowlist(settings.allowlist_path)
        names += [n.title() for n in FOLDER_IDS] + [n.title() for n in allow.folders]
        names += [n.title() for n in allow.app_names()]
    except Exception:  # noqa: BLE001 - a broken allowlist.toml must not stop the voice
        log.warning("Couldn't read the allowlist for Whisper's vocabulary", exc_info=True)
    try:
        from .tools.mail import load_contacts
        names += [n.title() for n in load_contacts(settings.contacts_path)]
    except Exception:  # noqa: BLE001
        log.warning("Couldn't read the contacts for Whisper's vocabulary", exc_info=True)
    return command_vocabulary(*names, first=tuple(first))


def pretty_hotkey(hotkey: str) -> str:
    """"<ctrl>+<alt>+r" -> "Ctrl+Alt+R"."""
    return "+".join(p.strip("<>").capitalize() if len(p) > 1 else p.upper()
                    for p in hotkey.split("+"))


def pretty_wakeword(wakeword: str) -> str:
    """"hey_red" -> "Hey Red"; a model path -> its file name."""
    return Path(wakeword).stem.replace("_", " ").split(" v0")[0].title()


class VoiceApp:
    """Hotkey or wake word -> listen -> transcribe -> route -> confirm aloud -> run -> answer aloud."""

    def __init__(self, settings: Settings, router: Router, registry, voice: Voice, overlay, *,
                 typed_fallback: Ask = typed_ask,
                 log_path: Path | None = None, out: Callable[[str], None] = print,
                 attach: Callable[[Callable[[str], None]], object] | None = None):
        self.settings = settings
        self.router = router
        self.voice = voice
        self.overlay = overlay
        self.out = out
        self._attach = attach  # None: attach_reminders, looked up when run() starts
        spoken = voice.make_ask(voice.speaker, voice.transcriber)

        def ask(question: str, timeout: float) -> str | None:
            self._state("confirm", question)
            self.out(f"  Red asks: {question}")
            return spoken(question, timeout)

        self.executor = Executor(registry, ask=with_fallback(ask, typed_fallback), log_path=log_path)
        self.chat = make_chat(router.llm, settings)      # conversation with memory, for anything that isn't a command
        if getattr(settings, "one_call", False) and router.llm is not None:
            from .understand import reserve_context
            reserve_context(router.llm, router)          # already done before the model loaded (run_voice)
            self.chat.bind_router(router)                # talk and tools in one call (red/understand.py)
        bind_conversation(registry, self.chat)
        for tool in registry:
            bind = getattr(tool, "bind_announce", None)
            if callable(bind):
                bind(self.announce)         # notify_when_done speaks when the app finishes
        from . import sounds
        sounds.watch_voice(lambda: bool(getattr(voice.speaker, "speaking", False)))   # no reaction over Red's voice
        self.listener = None
        self.notice = ""        # why the wake word is off, if it is
        self.reminders = None   # red.scheduler's Scheduler, when it exists
        self._turn = threading.RLock()  # one command or reminder at a time
        self._next_question = 0         # which FOLLOW_UP_QUESTIONS comes next
        self._stream: SpeechStream | None = None   # what Red is saying right now, if streamed
        self._resume_watch = None       # A2g: listening on after a cut, in case you carry on talking
        self._called = ""                # A-4: who "Remy, switch to Red" called, until the command is heard
        self._interrupted = False       # "Hey Red" (or the hotkey) while Red was talking
        self._interruptible = False
        # Conversation mode and the zipped mouth (red/conversation.py), shared with the mic button.
        self.conversation = Conversation(settings.cache_dir / "mic.json",
                                         idle_seconds=getattr(settings, "conversation_idle_seconds", 60.0),
                                         sound=getattr(voice, "conversation_sound", None))
        self.mic_guard: OtherAppGuard | None = None
        self._toggle_lock = threading.Lock()
        self._in_turn = False           # a trigger is being handled (the button then waits for it)
        self._recording = False         # the microphone is recording a command right now
        self._last_said = ""            # Red's last reply, to catch its own echo
        from .mic_level import MicLevel
        cache = getattr(settings, "cache_dir", None)
        self.mic_level = MicLevel(cache / "mic-level.json" if cache else None)   # "your microphone is quiet"
        from .pauses import Pauses
        self.pauses = Pauses(cache / "pauses.json" if cache else None,
                             enabled=getattr(settings, "pause_learning", True))   # A2g: the user's own pauses
        self._spoke_at = 0.0            # when Red last stopped talking (time.monotonic)
        self._names: tuple[list[str], list[str]] | None = None   # (companion names, contacts), read once
        self._held = ""                 # a sentence Red asked "For me?" about, waiting for the answer
        self._unsure = None             # (Doubt, when asked): "Did you say 'date', or 'tell'?" (red/unsure.py)
        self._asked_again = False       # a plain "no" to it: the next sentence is taken as said
        # When the model leaves memory and comes back (red/light.py ModelHold); None: always loaded.
        self.model_hold = None
        self._ears_out = False      # Whisper went with the model's memory (free_ears)
        self._typed_turns = 0           # chat-window messages running now (red/chat_window.py)

    # --- starting and stopping ------------------------------------------------

    def start_listener(self):
        """Start the hotkey and the wake word. If the wake word can't start, use the hotkey only.
        Button mode (RED_MIC_MODE=button): no wake word at all — the hotkey and the mic button talk."""
        s = self.settings
        model_dir = s.models_dir / "wakeword"
        wakeword = None if s.mic_mode == "button" else s.wakeword
        if wakeword:
            try:
                listener = self.voice.listener_factory(self.handle, s.hotkey, wakeword,
                                                       model_dir=model_dir,
                                                       threshold=s.wakeword_threshold,
                                                       **self._mic_kwargs())
                listener.start()
                self.listener = listener
                self._wire_interrupt(listener)
                log.info("Startup: listening for \"Hey Red\", %.1f s after Red started", since_start())
                return listener
            except Exception as e:  # noqa: BLE001 - unknown name, missing model, no microphone
                log.warning("Wake word %r unavailable: %s", s.wakeword, e)
                # The details (which can name other models) go to red.log only.
                self.notice = (f"The wake word \"{pretty_wakeword(s.wakeword)}\" isn't available, "
                               "so only the hotkey works. Details are in red.log.")
        if not s.hotkey and s.mic_mode != "button":
            raise RuntimeError("The hotkey is off and the wake word isn't available, "
                               "so nothing can start Red. Set RED_HOTKEY in .env.")
        listener = self.voice.listener_factory(self.handle, s.hotkey, None, model_dir=model_dir,
                                               threshold=s.wakeword_threshold, **self._mic_kwargs())
        listener.start()
        self.listener = listener
        self._wire_interrupt(listener)
        if s.mic_mode == "button":
            log.info("Startup: button mode — tap to talk, tap again when done (%.1f s after Red started)",
                     since_start())
        return listener

    def _mic_kwargs(self) -> dict:
        """Microphone off: its shortcut, where it is remembered, and the soft chime (not words)."""
        s = self.settings
        return {"mute_hotkey": getattr(s, "mic_hotkey", None), "mic_state": s.cache_dir / "mic.json",
                "mute_sound": self.voice.mute_sound}

    def _wire_interrupt(self, listener) -> None:
        if hasattr(listener, "on_interrupt"):
            listener.on_interrupt = self.interrupt
        self._keep_own_voice_out(listener)
        if hasattr(listener, "on_hotkey"):
            listener.on_hotkey = lambda: self.toggle_conversation("hotkey")   # like the mic button

    def _keep_own_voice_out(self, listener) -> None:
        """While Red talks, a wake clip that is only Red's own voice through the speakers never goes to
        Whisper (red/echo.py): the wake detector compares it with what the speaker is playing."""
        detector = getattr(listener, "detector", None)
        if detector is None or not hasattr(detector, "own_voice"):
            return
        try:
            from .echo import EchoCheck, tap_speaker
            tap = tap_speaker(self.voice.speaker)
            if tap is not None:
                detector.own_voice = EchoCheck(tap)
        except Exception:  # noqa: BLE001 - the wake word works without it
            log.warning("Couldn't keep Red's own voice out of the wake check", exc_info=True)

    def interrupt(self) -> None:
        """Hey Red (or the hotkey) while Red is talking: stop talking and listen."""
        if not self._interruptible:
            return
        log.info("Interrupted while speaking")
        self._interrupted = True
        stream = self._stream
        if stream is not None:
            stream.cancel()
        try:
            self.voice.speaker.stop()
        except Exception:  # noqa: BLE001
            log.exception("Couldn't stop speaking")

    def _allow_interrupt(self, on: bool) -> None:
        """While Red talks, the wake word listens again, so you can cut in."""
        if on == self._interruptible:
            return
        self._interruptible = on
        allow = getattr(self.listener, "allow_interrupt", None)
        if allow is not None:
            try:
                allow(on)
            except Exception:  # noqa: BLE001 - only a nicety; Red still answers
                log.exception("Couldn't change the wake word while speaking")

    def ready_text(self) -> str:
        if self.settings.mic_mode == "button":
            ways = []
            if self.listener is not None and getattr(self.listener, "hotkey", None):
                ways.append(f"press {pretty_hotkey(self.listener.hotkey)}")
            ways.append("click the microphone button")
            text = " or ".join(ways)
            return f"{text[0].upper()}{text[1:]} to talk, and again when you're done."
        ways = []
        if self.listener is not None and getattr(self.listener, "hotkey", None):
            ways.append(f"press {pretty_hotkey(self.listener.hotkey)}")
        if self.listener is not None and getattr(self.listener, "wakeword", None):
            ways.append(f"say \"{pretty_wakeword(self.listener.wakeword)}\"")
        text = " or ".join(ways) or "nothing is listening"
        return f"{text[0].upper()}{text[1:]}, then speak."

    def announce(self, text: str, label: str = "reminder") -> None:
        """Say a due reminder. Called by the scheduler from its own thread.

        Waits for a command in progress to finish, and pauses the wake word
        while speaking so Red doesn't hear itself.
        """
        with self._turn:
            try:
                self.out(f"Red ({label}): {text}")
                self._state("speaking", text)
                paused = getattr(self.listener, "paused_while", None)
                if paused is not None:
                    with paused():
                        self._speak(text)
                else:
                    self._speak(text)
            finally:
                self._state("idle", text)

    def greet(self, text: str) -> bool:
        """A hello from red/greeter.py: said only when Red is free, never queued behind a command."""
        if not self._turn.acquire(blocking=False):
            return False
        try:
            self.announce(text, label="hello")
        finally:
            self._turn.release()
        return True

    def shutdown(self) -> None:
        if self._resume_watch is not None:
            self._resume_watch.expire()
            self._resume_watch = None
        if self.mic_guard is not None:
            self.mic_guard.stop()
        greeter = getattr(self, "greeter", None)
        if greeter is not None:
            greeter.stop()
        idle = getattr(self, "idle", None)
        if idle is not None:
            idle.stop()
        key = getattr(self, "dictation_key", None)
        if key is not None:
            try:
                key.stop()
            except Exception:  # noqa: BLE001 - best effort while quitting
                log.exception("Couldn't stop the dictation key")
        hotkey = getattr(getattr(self, "chat_window", None), "hotkey", None)
        if hotkey is not None:
            try:
                hotkey.stop()
            except Exception:  # noqa: BLE001 - best effort while quitting
                log.exception("Couldn't stop the chat window hotkey")
        if self.reminders is not None and getattr(self.reminders, "on_due", None) == self.announce:
            self.reminders.on_due = None
        for part in (self.listener, self.voice.speaker):
            try:
                if part is not None:
                    part.stop()
            except Exception:  # noqa: BLE001 - best effort while quitting
                log.exception("Error while stopping %r", part)

    def run(self, stop: threading.Event) -> None:
        """Start listening and block until `stop` is set (or Ctrl+C)."""
        self.start_listener()
        listener = self.listener
        if getattr(self.settings, "mic_guard", False) and hasattr(listener, "pause") and hasattr(listener, "resume"):
            # Another app has the microphone (Wispr Flow, voice typing, a call): don't listen in.
            self.mic_guard = OtherAppGuard(self.conversation, listener.pause, listener.resume).start()
        self.reminders = (self._attach or attach_reminders)(self.announce)
        if self.notice:
            self.out(self.notice)
        ready = self.ready_text()
        self.out(f"Ready. {ready} Ctrl+C quits.")
        self._state("idle", f"Red is ready. {ready}")
        from .greeter import attach_greeter
        self.greeter = attach_greeter(self)     # hello, never a briefing (RED_CHATTINESS)
        from . import actions
        actions.bind(self)                      # the companion menu's back end (red/actions.py)
        from .idle import attach_idle
        self.idle = attach_idle(self)           # looks around, grumbles, plays a song (red/idle.py)
        from . import chat_window
        self.chat_window = chat_window.attach_chat_window(self)   # Ctrl+Alt+Space or "open chat"
        from . import dictation
        self.dictation_key = dictation.attach_dictation(self)      # hold Ctrl+Win and talk: typed, not answered
        self._keep_cache(stop)
        try:
            while not stop.wait(0.25):
                pass
        finally:
            self.shutdown()

    def _keep_cache(self, stop: threading.Event):
        """Keep the one call's prompt in the model's cache (red/understand.py).

        Another prompt (a tool's own call, the memory learner, a debate) replaces it, and the next
        sentence would read all of it again: 3.5 s on this PC. Between turns, this reads it again
        in the background (once, at startup, too). Returns the thread, or None without the one call.
        """
        one = getattr(self.chat, "one", None)
        if one is None:
            return None

        def loop() -> None:
            while not stop.wait(CACHE_CHECK_SECONDS):
                if self._in_turn or one.warm() or not self.model_wanted():
                    continue
                try:
                    if one.prime():
                        log.info("The conversation prompt is back in the model's cache")
                except Exception:  # noqa: BLE001 - only a head start
                    log.exception("Couldn't prime the conversation prompt")
        thread = threading.Thread(target=loop, name="red-keep-cache", daemon=True)
        thread.start()
        return thread

    # --- the model in memory (red/light.py) -----------------------------------

    def use_hold(self, hold) -> None:
        """Let a ModelHold give the model's memory back between turns, and load it on the wake."""
        self.model_hold = hold
        hold.busy = self.model_busy
        hold.load = self.reload_model
        unload_model = hold.unload

        def unload() -> None:
            unload_model()
            self.free_ears()
        hold.unload = unload
        learner = getattr(self.chat, "learner", None)
        if learner is not None:
            learner.allowed = hold.wanted       # learning from the chat would load the model again

    def model_wanted(self) -> bool:
        hold = self.model_hold
        return hold is None or hold.wanted()

    def model_busy(self) -> bool:
        return self._in_turn or self._typed_turns > 0

    def wake_model(self) -> None:
        """The user called Red: if the model was unloaded, it loads now, while they're still talking."""
        hold = self.model_hold
        if hold is not None:
            try:
                hold.wake()
            except Exception:  # noqa: BLE001 - the turn's own request loads it anyway
                log.exception("Couldn't start loading the model")

    def free_ears(self) -> bool:
        """A Whisper on the GPU (large-v3-turbo, 1.15 GB) goes with the model's memory (A2e): an idle Red
        holds no VRAM. On the CPU it stays (0.31 GB, and the next sentence would wait for it)."""
        transcriber = getattr(self.voice, "transcriber", None)
        if transcriber is None or not getattr(transcriber, "on_gpu", False):
            return False
        transcriber.unload()
        self._ears_out = True
        log.info("Gave Whisper's VRAM back with the model's")
        return True

    def let_go(self) -> None:
        """Windows is about to shut down or restart (red/power.py, A2h): no CUDA work may be under way
        while it unloads the drivers. The model leaves the GPU (whoever's Ollama it is: the PC is going
        down) and so does a Whisper there; quitting then stops Red's own Ollama and SearXNG."""
        unload = getattr(self.router.llm, "unload", None)
        if unload is not None:
            try:
                unload()
            except Exception:  # noqa: BLE001 - the shutdown goes ahead regardless
                log.exception("Couldn't unload the model before the shutdown")
        hold = self.model_hold
        if hold is not None:
            hold.loaded = False                   # keep-warm and the learner leave it alone now
        try:
            self.free_ears()
        except Exception:  # noqa: BLE001
            log.exception("Couldn't free Whisper before the shutdown")

    def reload_model(self) -> None:
        """Load the model, then read the one call's prompt into its cache (2 s on the GPU here).
        A Whisper that went with it loads at the same time (3-6 s), on its own thread."""
        if getattr(self, "_ears_out", False):
            self._ears_out = False
            transcriber = self.voice.transcriber
            threading.Thread(target=transcriber.load, name="red-whisper-load", daemon=True).start()
        llm = self.router.llm
        before = getattr(llm, "requests", None)
        warm = getattr(llm, "warm", None)
        if warm is not None:
            warm()
        one = getattr(self.chat, "one", None)
        # The turn may have asked already (its own request reads the prompt): priming would only wait.
        if one is not None and getattr(llm, "requests", None) == before:
            one.prime(reloaded=True)

    # --- one command ---------------------------------------------------------

    def handle(self, source: str) -> None:
        """Called by the listener (on its own thread) for each hotkey press or wake word."""
        self.wake_model()               # before the lock: a reminder being spoken mustn't delay the load
        with self._turn:
            self._handle(source)

    def _handle(self, source: str) -> None:
        """One trigger. If the mic button was clicked while it ran, conversation mode follows at once."""
        conv = self.conversation
        with self._toggle_lock:
            self._in_turn = True
        try:
            while True:
                self._session(source)
                with self._toggle_lock:
                    if conv.start_requested and not conv.active:
                        source = "conversation"
                        continue
                    self._in_turn = False
                    return
        finally:
            with self._toggle_lock:
                self._in_turn = False

    def _session(self, source: str) -> None:
        """One conversation: a command, then follow-ups until you say you're done. In conversation mode
        (the mic button), every sentence is for Red, turn after turn, until it ends."""
        conv = self.conversation
        conv.stop.clear()
        if source == "conversation":
            conv.begin("button")
        elif source in ("wakeword", "hotkey"):
            conv.unzip()                               # "Hey Red" opens a zipped mouth
        if source == "wakeword":
            self._switch_to_called()                   # "Hey Asha" brings Asha
        tool = None
        last = ""
        take = getattr(self.listener, "take_wake_audio", None)
        prefix = take() if source == "wakeword" and take is not None else None
        try:
            turn = 0
            while True:
                talking = conv.active
                last, tool, again = self._exchange(tool, follow_up=bool(turn) or talking,
                                                   prefix=None if turn else prefix, conversation=talking)
                turn += 1
                if conv.start_requested and not conv.active:
                    conv.begin("button")               # clicked while Red answered: carry on talking
                    continue
                if conv.active:
                    if not self._wait_while_paused():
                        break
                    if conv.idle_left() <= 0:
                        conv.end("idle")
                        break
                    continue
                if conv.stop.is_set():                 # zipped, or another app took the microphone
                    break
                # A debate keeps listening even with follow-ups off: that's the whole point.
                if not again or not (self.settings.follow_up_seconds > 0 or self.chat.is_debate):
                    break
                if turn > MAX_FOLLOW_UPS:
                    break
        except Exception as e:  # noqa: BLE001 - one bad command must not stop Red
            log.exception("Command failed")
            conv.end("error", zip_mouth=False)
            last = "Sorry, something went wrong."
            self._state("error", f"{last} ({e})")
            self._speak(last)
        finally:
            self._state("idle", last)

    # --- conversation mode (the mic button, like Copilot) -------------------------------------

    def toggle_conversation(self, source: str = "button") -> bool:
        """The companion's mic button, the hotkey or "Talk to me".

        Off: conversation mode starts (a rising chime; every sentence is for Red). On, or while Red is
        listening: Red zips its mouth (a falling chime and the zipper). Returns True when conversation
        mode is starting, False when it zipped.
        """
        conv = self.conversation
        if conv.active or self._recording:
            conv.zip(source)                           # ends conversation mode, or this listening turn
            self._stop_talking()
            return False
        listener = self.listener
        if getattr(listener, "muted", False) and callable(getattr(listener, "mute", None)):
            listener.mute(False)                       # the button is a clear "listen to me"
        with self._toggle_lock:
            busy = self._in_turn
            if busy:
                conv.request_start()                   # the turn running now hands over to it
                started = True
            else:
                trigger = getattr(listener, "trigger", None)
                started = bool(trigger is not None and trigger("conversation"))
        if busy:
            self._stop_talking()                       # Red was answering: stop, and listen
        if not started:
            log.warning("Couldn't start conversation mode: Red isn't listening yet")
        return started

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
        if not conv.paused:
            return True
        self._state("idle", "Paused: another app is using the microphone.")
        while conv.paused and conv.active:
            time.sleep(0.25)
        if conv.active:
            conv.stop.clear()
            conv.heard()
        return conv.active

    def _switch_to_called(self) -> None:
        """Woken as "Hey Asha" (or "Remy, ..."): that companion takes over.

        "Remy, switch to Red" (A-4): the wake heard a switch word after the name, so the caller waits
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
            own = ["red"]
            if self.settings.assistant_name:
                own.append(self.settings.assistant_name.lower())     # A-5: "Nova, ..." is for Red too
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
        """Why `text` isn't for Red ("echo", "for claude", "dictation"), or "" when it is."""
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
        """Open the microphone a moment after Red stops talking, so the room's echo isn't heard."""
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
                speaking=lambda: bool(getattr(self.voice.speaker, "speaking", False)),
                stop_event=self.conversation.stop).start()
        except Exception:  # noqa: BLE001 - the turn answers without the watch
            log.exception("Couldn't start the take-back watch")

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
        """The transcript with Whisper's word confidence when the transcriber gives it (hear()), so Red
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
        """What Red said a moment ago, for Whisper to hear the answer in context (red/stt.py), or ""."""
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

    def _exchange(self, tool, *, follow_up: bool, prefix=None, conversation: bool = False, rejoin=None):
        """Listen once and answer. Returns (last reply, tool, whether to keep listening).

        `prefix`: "Hey Red, open..." said in one breath. You're already talking, so no chime:
        the recording carries on from it, and "Hey Red" is taken off the transcript.
        `conversation`: conversation mode. No chime each turn (the rising one said it), no "I didn't hear
        anything", and a sentence that isn't for Red is let go quietly.
        `rejoin`: audio of a whole thought whose first half was cut off (A2g). Answer it without
        recording again, and without another take-back watch: one rejoin at most.
        """
        conv = self.conversation
        if rejoin is None:
            self._state("listening", "Listening...")
            if not follow_up:
                self._prime_chat()
            if prefix is None and not conversation:
                self.voice.chime()
            if follow_up or conversation:
                self._echo_guard()
        timer = Timing(self.settings)
        if rejoin is not None:
            audio, early, stats = rejoin, None, {}
        else:
            audio, early, stats = self._record(follow_up, prefix, conversation)
        timer.recorded(quick=early is not None, stats=stats)
        if getattr(audio, "size", 0) == 0:
            if conversation and not conv.stop.is_set():
                conv.end("idle")                       # the 60 s of silence ran out: chime and zip
            if conversation or conv.stop.is_set():
                return "", tool, False                 # silence, or zipped: no words
            if follow_up:
                if self.chat.is_debate:
                    self.chat.end_debate()   # they stopped answering: the debate is over
                return "", tool, False       # nothing more to do: just go quiet
            last = "I didn't hear anything. Could you say it again?"
            self._say(last)
            return last, tool, True
        if rejoin is None:
            self._start_resume_watch(audio)
        self.mic_level.heard(audio)
        self._state("thinking", "")
        heard = early if early is not None else self._hear(audio)
        text = self._clean(heard.text)
        timer.mark("transcribe")
        if prefix is not None:
            from .wakeword import strip_wake_phrase
            text = strip_wake_phrase(text, getattr(self.listener, "wake_personal", frozenset()))
            if not text:
                # Only "Hey Red" after all: ask for the command the usual way.
                return self._exchange(tool, follow_up=follow_up)
        if self._called:
            self._settle_called(text)
        if not text:
            if conversation or conv.stop.is_set():
                return "", tool, conversation
            last = "Sorry, I didn't catch that. Could you say it again?"
            self._say(last)
            return last, tool, True
        commands_log = logging.getLogger("red.commands")
        held, self._held = self._held, ""
        for_red = False
        if held:
            # The answer to "For me?": yes runs the held sentence, saying it again runs it, no lets it go.
            answer = for_me_answer(text)
            if answer is False:
                commands_log.info("%r -> not for me (said so)", held)
                return "", tool, conversation
            if answer is True:
                commands_log.info("%r -> for me (said yes)", held)
                text, for_red = held, True
            elif same_request(text, held):
                for_red = True
        text, settled, reply = self._settle_doubt(text)
        if reply is not None:
            self._say(reply)
            return reply, tool, True
        if settled:
            for_red = True                         # the answer to "Did you say ...?" is for Red
        settled = settled or bool(held)
        if asks_red(text, self._who()[0]):
            for_red = True
        text = without_repeat(text)                # "I said write a code..." -> "Write a code..."
        if follow_up or conversation:
            why = self._not_for_me(text, conversation)
            if why == "dictation" and for_red:
                why = ""                           # "for me", "can you", "I said...": for Red after all
            if why == "dictation":
                # Only a guess: never drop it silently (plan.md 1, stage 2). Ask, and keep the sentence.
                commands_log.info("%r -> for me? (sounds like dictation)", text)
                self._held = text
                last = "For me?"
                self._say(last)
                return last, tool, True
            if why:
                # Red's own echo, "Claude, ...", or dictation into the editor in front: let it go.
                commands_log.info("%r -> not for me (%s)", text, why)
                if why != "echo":
                    events.emit("not_for_me", text=text, reason=why)
                return "", tool, conversation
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
        events.emit("heard", text=text)            # the bubble shows the user's words (plan.md 0.1 item 11)
        if is_filler(text):
            # "you know", "hmm": nothing to do. Said first, you're probably
            # still thinking, so listen once more; in a follow-up, go quiet.
            logging.getLogger("red.commands").info("%r -> filler, ignored", text)
            return "", tool, not follow_up
        unsure = None if settled else doubt(heard, text, names=self._expected_names())
        if unsure is not None:
            # Never silently wrong (plan.md 4b step 6): a word that matters is unsure and the beam had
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
            self.chat.end_debate()
            if conversation and not _JUST_NO.fullmatch(text.strip().lower()):
                commands_log.info("%r -> end of the conversation", text)
                conv.zip("said")                   # "stop", "nothing else", "I'm done": the zip
                return "", tool, False
            last = "Okay."
            self._say(last)
            return last, tool, False
        bye = dismissal_reply(text)
        if bye is not None:
            logging.getLogger("red.commands").info("%r -> dismissed", text)
            self._say(bye)
            conv.end("said")
            return bye, tool, False
        # After every reply Red keeps listening for a follow-up (RED_FOLLOW_UP_SECONDS), even after an
        # action, so a follow-up said right away is never lost (2026-11-14: 23 of 40 replies lost one).
        named = self.chat.take_name(text)          # "call me Ari" (red/memory.py)
        if named is not None:
            logging.getLogger("red.commands").info("%r -> name", text)
            self._say(named)
            return named, tool, True
        stopped = self._stop_own_song(text)
        if stopped is not None:                    # "stop" after a song Red put on by itself
            logging.getLogger("red.commands").info("%r -> stop the idle song", text)
            self._say(stopped)
            return stopped, tool, False
        switched = companions.handle_switch(text, self.settings.home)   # "switch to Remy"
        if switched is not None:
            logging.getLogger("red.commands").info("%r -> switch companion", text)
            self.chat.remember(text, switched)
            self._say(switched)
            return switched, tool, True
        quick = quick_reply(text, name=self.chat.user_name())
        if quick is not None:
            logging.getLogger("red.commands").info("%r -> small talk", text)
            self.chat.remember(text, quick)
            self._say(quick)
            return quick, tool, True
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
        if self._cut_off():
            # You carried on talking while Red was thinking: nothing said or remembered yet.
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
        route = steps[0][1]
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
            # Cut off by "Hey Red": listen for what you say next, right away.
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
        """Red just woke: let the model read the chat prompt (and load, if it was unloaded)
        while you talk, so the reply only has your words left to read. At most once a minute."""
        if not getattr(self.settings, "chat_first", False) or self.chat is None:
            return
        now = time.monotonic()
        if now - getattr(self, "_primed_at", -PRIME_EVERY_SECONDS) < PRIME_EVERY_SECONDS:
            return
        self._primed_at = now
        threading.Thread(target=self.chat.prime, name="red-prime", daemon=True).start()

    def _follow_up_question(self, answer: str) -> str:
        """'Anything more you want to know about it?', or "" when the answer already asks something."""
        if asks_back(answer) or self.settings.follow_up_seconds <= 0 or self.chat.is_debate:
            return ""
        question = FOLLOW_UP_QUESTIONS[self._next_question % len(FOLLOW_UP_QUESTIONS)]
        self._next_question += 1
        return question

    def _speaking(self, text: str) -> None:
        """The first streamed sentence is on its way: show it, and let you cut in."""
        self._allow_interrupt(True)
        self._state("speaking", text)

    def _finish_stream(self, stream: SpeechStream, last: str, question: str, timer) -> None:
        """The answer is (being) spoken already: add the follow-up question, then wait."""
        self.out(f"Red: {last}")
        for line in self.executor.last_details.splitlines():
            self.out(f"     {line}")
        if self.executor.last_status == "error" and not stream.cancelled:
            stream.say(last)                  # it broke off part way: say why
        elif question and not stream.cancelled:
            stream.say(question)
        self._state("speaking", f"{last}\n{self.executor.last_details}".strip())
        try:
            stream.finish(timeout=120)
        finally:
            self._last_said = f"{last} {question}".strip()
            self._spoke_at = time.monotonic()
        timer.first_word(stream.first_word_at)

    def _talk(self, said: str, fallback: str) -> str:
        """Not a command: talk like a friend instead of the router's stock line."""
        self._state("thinking", "")
        return self.chat.reply(said, fallback=fallback)

    def _state(self, state: str, text: str = "") -> None:
        try:
            self.overlay.set_state(state, text)
        except Exception:  # noqa: BLE001 - the overlay is only a display
            log.exception("Overlay update failed")
        events.emit("state", name=state, text=text)

    def _speak(self, text: str, interruptible: bool = False) -> None:
        if interruptible:
            self._allow_interrupt(True)
        try:
            events.emit("said", text=text)          # a whole reply: shown as it starts
            self.voice.speaker.say(text, block=True)
        except Exception:  # noqa: BLE001 - no speakers: the text is still shown
            log.exception("Couldn't speak")
        finally:
            self._last_said = text                  # to catch its own echo (red/conversation.py)
            self._spoke_at = time.monotonic()
            if interruptible:
                self._allow_interrupt(False)

    def _say(self, reply: str, details: str = "", meanwhile: Callable[[], object] | None = None) -> None:
        """Show and speak `reply`. `meanwhile` (a tool's follow-through) runs while Red speaks."""
        self.out(f"Red: {reply}")
        for line in details.splitlines():
            self.out(f"     {line}")
        self._state("speaking", f"{reply}\n{details}".strip())
        worker = None
        if meanwhile is not None:
            worker = threading.Thread(target=run_later, args=(meanwhile,), name="red-later", daemon=True)
            worker.start()
        self._speak(reply, interruptible=True)
        if worker is not None:
            worker.join(LATER_WAIT_SECONDS)



class Timing:
    """How long each step of one command took, for red.log (task: make Red faster).

    "After you stopped" counts from the end of your speech: the pause Red
    waited (and the pause check, if one ran) is taken off the recording time.
    """

    def __init__(self, settings: Settings, clock: Callable[[], float] = time.perf_counter):
        self._settings, self._clock = settings, clock
        self.start = self._last = clock()
        self.speech_end = self.start
        self.pause = 0.0
        self.text_ready: float | None = None      # seconds after you stopped that the text was ready
        self.steps: list[tuple[str, float]] = []
        self.done_at: dict[str, float] = {}

    def recorded(self, quick: bool, check_seconds: float = 0.0, stats: dict | None = None) -> None:
        """The recording ended. `stats` (from record_command) has the pause it really waited."""
        now = self._clock()
        s = self._settings
        self.pause = (s.quick_end_silence_seconds + check_seconds) if quick else s.end_silence_seconds
        if stats and stats.get("quiet"):
            self.pause = stats["quiet"]
        self.text_ready = stats.get("ready") if stats else None
        self.speech_end = max(self.start, now - self.pause)
        self.steps.append(("listen", now - self.start))
        self._last = now

    def mark(self, step: str) -> None:
        now = self._clock()
        self.steps.append((step, now - self._last))
        self.done_at[step] = now - self.speech_end
        self._last = now

    def first_word(self, at: float | None = None) -> None:
        """When Red started speaking (a streamed answer's first sentence, or the reply)."""
        at = self._clock() if at is None else at
        self.done_at["first word"] = at - self.speech_end

    def summary(self, text: str, tool: str) -> str:
        steps = ", ".join(f"{name} {secs:.2f} s" for name, secs in self.steps)
        done = self.done_at.get("act", self.done_at.get("chat"))
        tail = f"; done {done:.2f} s after you stopped" if done is not None else ""
        first = self.done_at.get("first word")
        tail += f", first word at {first:.2f} s" if first is not None else ""
        spoken = self.done_at.get("speak")
        tail += f", reply spoken by {spoken:.2f} s" if spoken is not None else ""
        ready = f", text ready {self.text_ready:.2f} s after you stopped" if self.text_ready is not None else ""
        return f"Timing {text[:60]!r} -> {tool}: {steps} (pause waited {self.pause:.2f} s{ready}){tail}"

    def log(self, text: str, tool: str) -> None:
        log.info(self.summary(text, tool))


def talk_only(text: str, last_tool: str | None, settings: Settings) -> bool:
    """True when `text` is plain talk that can skip the router (red/gate.py).

    Not right after a tool: "Blink Crazy by Lisa" after "which song?" or a spelled
    name after "call me ..." are answers to it, and only the router knows that.
    """
    if not getattr(settings, "chat_first", False) or last_tool not in (None, "none"):
        return False
    from .gate import needs_router
    return not needs_router(text)


def asks_back(reply: str) -> bool:
    """True when Red's reply asks the user something, so Red should listen for the answer."""
    return reply.rstrip().rstrip("\"'”’)").endswith("?")


def attach_reminders(on_due: Callable[[str], None]):
    """Send due reminders to `on_due`. Returns the scheduler, or None without red.scheduler."""
    try:
        from .scheduler import default_scheduler
    except ImportError:
        return None
    try:
        scheduler = default_scheduler()
        scheduler.on_due = on_due
    except Exception:  # noqa: BLE001 - reminders are optional; Red still works
        log.exception("Couldn't start reminders")
        return None
    return scheduler


def _print_reminder(text: str) -> None:
    print(f"\n  Red (reminder): {text}\n> ", end="", flush=True)


def _keep_alive_is_zero(keep_alive: str) -> bool:
    """RED_LLM_KEEP_ALIVE=0 means "unload right away", so don't keep the model warm."""
    return keep_alive.strip().lower() in {"0", "0s", "0m", "0h"}


RESUME_CHECK_SECONDS = 15.0
PRIME_EVERY_SECONDS = 60.0          # the chat prompt is read ahead when Red wakes, at most this often
CACHE_CHECK_SECONDS = 3.0           # how often the one call's cache is checked between turns


def keep_model_warm(llm, stop: threading.Event, every: float = KEEP_WARM_SECONDS,
                    prime: Callable[[], object] | None = None,
                    wanted: Callable[[], bool] | None = None):
    """Load the model now, then keep it loaded until `stop` is set.

    `prime`, if given, runs once after the first load: routing a throwaway
    command makes the model read Red's long tool list now, so the first real
    command doesn't pay for it. `wanted()` False (red/light.py gave the model's
    memory back) skips the ping until it's True again. Returns the background
    thread, or None when the client can't do this (your own OpenAI-compatible
    server manages its own models). If Red crashes, Ollama still unloads the
    model after keep_alive.
    """
    warm = getattr(llm, "warm", None)
    if warm is None:
        return None

    def loop() -> None:
        primed = prime is None
        while True:
            try:
                if wanted is None or wanted():
                    warm()
                if not primed:
                    primed = True
                    prime()
                    log.info("Startup: the model is loaded and warm, %.1f s after Red started",
                             since_start())
            except Exception as e:  # noqa: BLE001 - a slow first command is the only cost
                log.warning("Couldn't load the model ahead of time: %s", e)
            # Wait by the wall clock, in short steps: after the laptop sleeps, Ollama has
            # unloaded the model (its keep_alive ran out) while a plain wait(every) could
            # still have minutes to go. On 2026-11-13 the first "You're crazy!" after a
            # sleep spent 23 s loading. Now the model is back within RESUME_CHECK seconds.
            due = time.time() + every
            while time.time() < due:
                if stop.wait(min(RESUME_CHECK_SECONDS, every)):
                    return
            if time.time() - due > RESUME_CHECK_SECONDS * 2:
                log.info("Woke up after %.0f s away: loading the model again", time.time() - due)

    thread = threading.Thread(target=loop, name="red-keep-warm", daemon=True)
    thread.start()
    return thread


def _model_hold(settings: Settings, llm, light):
    """The unload rules (red/light.py ModelHold) for Red's own Ollama, ticked on `light`'s thread."""
    if light is None or not hasattr(llm, "unload"):
        return None
    try:
        from .light import make_hold
        hold = make_hold(settings, llm, getattr(light, "runner_trim", None))
    except Exception:  # noqa: BLE001 - Red still works; the model just stays loaded
        log.exception("Couldn't set up the unload rules")
        return None
    light.hold = hold
    return hold


class SpeechLoad:
    """The speech models load while Ollama starts, Whisper and the voice at the same time (A2h step 2).

    On 2026-11-20 they loaded one after another after Ollama answered: Ollama 3.8 s, then Whisper 7.5 s,
    then the voice 1.6 s, "listening" 17.8 s after start. `main()` starts this before `connect()`, and
    `_voice_mode` waits for it."""

    def __init__(self, settings: Settings, load: Callable[[Settings], "Voice"] | None = None):
        self._settings = settings
        self._load = load or load_voice
        self.voice: Voice | None = None
        self.error: BaseException | None = None
        self.times: dict[str, float] = {}
        self._thread = threading.Thread(target=self._run, name="red-speech-load", daemon=True)

    def start(self) -> "SpeechLoad":
        self._thread.start()
        return self

    def _timed(self, name: str, fn: Callable[[], object]) -> None:
        start = time.perf_counter()
        try:
            fn()
        except BaseException as e:  # noqa: BLE001 - reported by result()
            self.error = self.error or e
        self.times[name] = time.perf_counter() - start

    def _run(self) -> None:
        try:
            voice = self._load(self._settings)
        except BaseException as e:  # noqa: BLE001 - ImportError: the voice packages aren't installed
            self.error = e
            return
        speaker = threading.Thread(target=self._timed, args=("voice", voice.speaker.load),
                                   name="red-voice-load", daemon=True)
        speaker.start()
        self._timed("whisper", voice.transcriber.load)
        speaker.join()
        if self.error is None:
            self.voice = voice
            target = getattr(voice.transcriber, "upgrade_target", None)
            if target:
                # Hear at once (A2h): the stand-in hears now; the big model loads beside it and takes over.
                threading.Thread(target=self._upgrade, args=(voice.transcriber, target),
                                 name="red-ears-upgrade", daemon=True).start()

    def _upgrade(self, transcriber, target: str) -> None:
        start = time.perf_counter()
        try:
            transcriber.upgrade_to(target)
            log.info("Whisper %s is loaded and hears from now on (%.1f s to load, %.1f s after Red started)",
                     target, time.perf_counter() - start, since_start())
        except BaseException:  # noqa: BLE001 - the stand-in keeps hearing
            log.exception("Couldn't load Whisper %s; the stand-in keeps hearing", target)
        self.times["upgrade"] = time.perf_counter() - start

    def result(self) -> "Voice":
        """The loaded voice; raises what went wrong."""
        self._thread.join()
        if self.error is not None:
            raise self.error
        assert self.voice is not None
        return self.voice


def _voice_mode(settings: Settings, router: Router, registry, light=None,
                speech: SpeechLoad | None = None) -> int:
    from .overlay import run_with_overlay

    print("Loading speech models...", file=sys.stderr)
    speech = speech or SpeechLoad(settings).start()
    try:
        voice = speech.result()
        log.info("Startup: speech models loaded (Whisper %.1f s, voice %.1f s, side by side, with Ollama), "
                 "%.1f s after Red started", speech.times.get("whisper", 0.0), speech.times.get("voice", 0.0),
                 since_start())
    except ImportError as e:
        print(f"error: {VOICE_HELP} ({e})", file=sys.stderr)
        return 2
    except Exception as e:  # noqa: BLE001 - missing files, broken download
        print(f"error: couldn't load the voice models: {e}. Run 'python -m red setup'.",
              file=sys.stderr)
        return 2
    print(f"Whisper is on {voice.transcriber.device} ({voice.transcriber.compute_type}).",
          file=sys.stderr)

    stop = threading.Event()
    apps: list[VoiceApp] = []
    one_call = getattr(settings, "one_call", False)
    if one_call:
        from .understand import reserve_context
        reserve_context(router.llm, router)       # before the model loads: a new size would load it again
    hold = _model_hold(settings, router.llm, light)     # the model leaves memory when it isn't needed
    if not _keep_alive_is_zero(settings.llm_keep_alive):
        # With the one call, VoiceApp primes its own prompt (_keep_cache); the router's would only replace it.
        keep_model_warm(router.llm, stop, prime=None if one_call else (lambda: router.route("hello")),
                        wanted=hold.wanted if hold is not None else None)

    def worker(overlay) -> None:
        app = VoiceApp(settings, router, registry, voice, overlay,
                       log_path=settings.command_log_path)
        if hold is not None:
            app.use_hold(hold)
        apps.append(app)
        attach = getattr(overlay, "attach_speaker", None)      # the companion's mouth follows the voice
        if attach is not None:
            try:
                attach(voice.speaker)
                overlay.on_click = lambda: app.chat_window.show() if getattr(app, "chat_window", None) else None
                from .avatar import mic_control
                overlay.on_mic = mic_control(lambda: app.listener)       # "Microphone off" in the menu
                from .avatar.wiring import wire_menu
                wire_menu(overlay, app)                                  # talk, reminders, tasks, music...
            except Exception:  # noqa: BLE001 - the companion is only a display
                log.exception("Couldn't connect the companion to the voice")
        from . import power

        def let_go() -> None:            # before Windows shuts down (red/power.py, A2h)
            app.let_go()
            stop.set()                   # the worker returns, the window closes, Red quits on purpose
        power.let_go = let_go
        app.run(stop)

    from . import power
    try:
        code = run_with_overlay(worker, style=settings.overlay, settings=settings)
    except KeyboardInterrupt:
        code = 130
    finally:
        power.let_go = None
    if code in (0, 130):
        # "Quit Red" or Ctrl+C: on purpose, so the watchdog must not take it for a crash.
        from .background import release_pid
        try:
            release_pid(settings.home)
        except OSError:
            log.exception("Couldn't remove red.pid")
    stop.set()
    for app in apps:
        app.shutdown()
    print("\nBye.")
    return 0 if code in (0, 130) else code


# --------------------------------------------------------------------------
# Setup
# --------------------------------------------------------------------------

def _install_examples(settings: Settings) -> None:
    for example, target in ((EXAMPLE_ALLOWLIST, settings.allowlist_path),
                            (EXAMPLE_REPOS, settings.repos_path),
                            (EXAMPLE_CONTACTS, settings.contacts_path)):
        if not target.exists() and example.is_file():
            shutil.copyfile(example, target)
            print(f"Created {target}; edit it to add your own entries.")
    try:
        from .plugins import install_examples
        print(f"Example plugins are in {install_examples(settings.home)}.")
    except OSError as e:
        print(f"Couldn't copy the example plugins: {e}")


EXAMPLE_ENV = REPO_ROOT / ".env.example"


def with_settings(text: str, values: dict[str, str]) -> str:
    """.env text with each `KEY=` line set to values[KEY] (other lines untouched)."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        key = line.split("=", 1)[0].strip()
        if "=" in line and not line.lstrip().startswith("#") and key in values:
            lines[i] = f"{key}={values[key]}"
    return "\n".join(lines) + "\n"


def _setup_model(settings: Settings, detect: Callable | None = None) -> Settings:
    """Pick a starting model for this PC's GPU and RAM (red.hardware).

    A new RED_HOME\\config\\.env gets it written in. An existing .env is
    never changed: Red only says what it would pick.
    """
    from .hardware import detect as detect_hardware
    from .llm import MODELS

    choice = (detect or detect_hardware)()
    best = MODELS[choice.model].best_for if choice.model in MODELS else ""
    print(f"This PC has {choice.why}. Best fit: {choice.model} ({best}), "
          f"Whisper {choice.whisper_model} on the {choice.whisper_device.upper()}.")
    env = settings.config_dir / ".env"
    if env.exists() or not EXAMPLE_ENV.is_file():
        if settings.llm_model != choice.model:
            print(f"Your settings use {settings.llm_model}. To switch, set "
                  f"RED_LLM_MODEL={choice.model} in {env}.")
        return settings
    values = {"RED_LLM_MODEL": choice.model, "RED_WHISPER_MODEL": choice.whisper_model,
              "RED_WHISPER_DEVICE": choice.whisper_device}
    env.write_text(with_settings(EXAMPLE_ENV.read_text(encoding="utf-8"), values), encoding="utf-8")
    print(f"Created {env} with these. Change them there any time.")
    return load_settings(settings.home)


def _setup_voice(settings: Settings) -> int:
    """Download and verify the Whisper, Piper and wake word models."""
    try:
        from .listener import download_wakeword
        voice = load_voice(settings)
    except ImportError as e:
        print(f"Skipping the voice models: {VOICE_HELP} ({e})")
        return 1
    print(f"Voice models go in {settings.models_dir}")
    voice.transcriber.download(stand_in=True)      # turbo also gets small.en, for a GPU that can't run it
    voice.speaker.download()
    if settings.wakeword:
        try:
            download_wakeword(settings.models_dir / "wakeword", settings.wakeword)
        except Exception as e:  # noqa: BLE001 - e.g. a name this version doesn't know yet
            log.warning("Wake word %r unavailable: %s", settings.wakeword, e)
            print(f"The wake word \"{pretty_wakeword(settings.wakeword)}\" isn't available yet, "
                  "so Red will use the hotkey. Details are in red.log.")
    print("Voice models are downloaded and verified.")
    return 0


def _setup_web_search(settings: Settings) -> None:
    """Install Red's own SearXNG, so look_up can check web pages. Optional: a
    failure is reported and Red works without it (Wikipedia only)."""
    if not settings.web_search:
        print("Web search is off (RED_WEB_SEARCH=off), so SearXNG isn't installed.")
        return
    from subprocess import CalledProcessError

    from .downloads import DownloadError
    from .searxng import SearxngError, install
    try:
        install(settings)
    except (DownloadError, SearxngError, CalledProcessError, OSError) as e:
        log.warning("SearXNG install failed: %s", e)
        print(f"Web search couldn't be installed ({e}). Red works without it, answering from "
              "Wikipedia. Run python -m red setup again to retry.")


def _google_command(cmd: str, settings: Settings) -> int:
    from .google_auth import GoogleError, login, logout
    restart = "Restart Red to use it: python -m red stop, then python -m red background."
    try:
        if cmd == "google-login":
            path = login(settings.home)
            print(f"Signed in. The token is in {path} (only on this PC). {restart}")
        elif logout(settings.home):
            print(f"Signed out of Google, and the token is deleted. {restart}")
        else:
            print("Red wasn't signed in to Google.")
    except GoogleError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


def _check_allowlist(settings: Settings) -> None:
    try:
        load_allowlist(settings.allowlist_path)
    except AllowlistError as e:
        print(f"warning: {e}", file=sys.stderr)


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    given = sys.argv[1:] if argv is None else list(argv)
    if given[:1] == ["score"]:                 # the Red Score has options of its own (red/score.py)
        from .score import main as score_main
        return score_main(given[1:])
    if given[:1] == ["bench"]:                 # the tier benchmark has options of its own (red/bench.py)
        from .bench import main as bench_main
        return bench_main(given[1:])
    if given[:1] == ["footprint"]:             # what Red uses of the PC (red/footprint.py)
        from .footprint import main as footprint_main
        return footprint_main(given[1:])
    parser = argparse.ArgumentParser(prog="red")
    parser.add_argument("--home", metavar="FOLDER",
                        help="use this RED_HOME for this run (the sign-in shortcut uses it)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--typed", action="store_true", help="type commands instead of speaking")
    mode.add_argument("--dry-run", action="store_true",
                      help="type commands and only show the tool call for each, never run it")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("setup", help="download the LLM backend, the model and the voice models")
    sub.add_parser("doctor", help="check that everything Red needs is in place")
    sub.add_parser("mcp", help="an MCP server over stdio, for another app to use Red's tools (JSON-RPC on stdin/stdout)")
    sub.add_parser("app", help="open the setup and settings window")
    p_wake = sub.add_parser("wake-test", help="see what the wake word hears from your microphone")
    wake_mode = p_wake.add_mutually_exclusive_group()
    wake_mode.add_argument("--record", action="store_true",
                           help="record your own \"Hey Red\" takes and normal talk (about 5 minutes)")
    wake_mode.add_argument("--replay", action="store_true",
                           help="score the wake word on those recordings, offline")
    wake_mode.add_argument("--learn", action="store_true",
                           help="learn how Whisper hears your \"Hey Red\" from those recordings")
    sub.add_parser("voice-setup", help="say \"Hey Red\" a few times so Red learns your voice")
    sub.add_parser("google-login", help="optional: let Red use your Gmail, Calendar and Contacts")
    sub.add_parser("google-logout", help="sign Red out of Google")
    for name, text in (("background", "run Red with no window"),
                       ("hotkey", "watch for Ctrl+Alt+R and start Red when it isn't running"),
                       ("stop", "stop the hidden Red"), ("status", "is the hidden Red running?")):
        sub.add_parser(name, help=text)
    p_plugins = sub.add_parser("plugins", help="list plugins, or turn one on or off")
    p_plugins.add_argument("action", nargs="*", metavar="list | on NAME | off NAME")
    p_startup = sub.add_parser("startup", help="start Red when you sign in: on, off, or show")
    p_startup.add_argument("action", nargs="?", choices=("on", "off"))
    p_nightly = sub.add_parser("nightly", help="the nightly self-test: on, off, run, or show",
                               add_help=False)
    p_nightly.add_argument("rest", nargs=argparse.REMAINDER)
    p_route = sub.add_parser("route", help="show the tool call for one command")
    p_route.add_argument("text", nargs="+")
    p_run = sub.add_parser("run", help="run one typed command")
    p_run.add_argument("text", nargs="+")
    sub.add_parser("score", help="the Red Score: replay the real sentences and measure (--offline, --big, --persona)")
    sub.add_parser("bench", help="how fast this PC is, and Red's tier (--hide-gpu, --apply, --lite-run)")
    sub.add_parser("footprint", help="what Red uses of the PC now: RAM, committed memory, VRAM, CPU (--json)")
    args = parser.parse_args(argv)
    if args.home:
        os.environ["RED_HOME"] = args.home   # this process only

    if args.cmd == "doctor":
        from .doctor import main as doctor_main
        return doctor_main()        # only looks: starts nothing, records nothing

    if args.cmd == "mcp":
        from .mcp_server import main as mcp_main
        return mcp_main()           # stdout is the protocol: no model, no voice, no Qt

    if args.cmd == "app":
        from . import app as app_mod
        return app_mod.main(load_settings())

    settings = load_settings()
    settings.ensure_dirs()
    if args.cmd == "wake-test":
        logging.basicConfig(filename=settings.logs_dir / "red.log", level=logging.INFO,
                            format="%(asctime)s %(name)s %(levelname)s %(message)s")
        from .wake_test import main as wake_test_main
        return wake_test_main(settings, "record" if args.record else "replay" if args.replay
                              else "learn" if args.learn else "live")
    if args.cmd == "voice-setup":
        logging.basicConfig(filename=settings.logs_dir / "red.log", level=logging.INFO,
                            format="%(asctime)s %(name)s %(levelname)s %(message)s")
        from .voice_setup import main as voice_setup_main
        return voice_setup_main(settings)
    if args.cmd in ("background", "hotkey", "stop", "status"):
        if args.cmd == "hotkey":         # the watchdog's restarts go to red.log
            logging.basicConfig(filename=settings.logs_dir / "red.log", level=logging.INFO,
                                format="%(asctime)s %(name)s %(levelname)s %(message)s")
        from .background import main as background_main
        return background_main(args.cmd, settings.home, hotkey=settings.hotkey)
    if args.cmd == "plugins":
        from .plugins import main as plugins_main
        return plugins_main(settings.home, args.action)
    if args.cmd == "startup":
        from .startup import main as startup_main
        return startup_main(args.action, settings.home)
    if args.cmd == "nightly":
        from .nightly import main as nightly_main
        return nightly_main(args.rest, settings.home)
    if args.cmd in ("google-login", "google-logout"):
        return _google_command(args.cmd, settings)
    logging.basicConfig(filename=settings.logs_dir / "red.log", level=logging.INFO,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    if args.cmd == "setup":
        settings.ensure_dirs()
        settings = _setup_model(settings)
        _install_examples(settings)
    _check_allowlist(settings)

    speech = None
    if args.cmd is None and not args.dry_run and not args.typed:
        speech = SpeechLoad(settings).start()      # the voice mode's ears and voice load while Ollama starts
    print("Starting the local model...", file=sys.stderr)
    try:
        llm, server = connect(settings)
    except LLMError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    server = keep_ollama_alive(settings, llm, server)   # a stuck Ollama of Red's own starts again
    web = light_watch = None
    if args.cmd is None and not args.dry_run:
        # Light on the PC (red/light.py): the runner's copy of the model file goes back after a load.
        from .llm import OllamaKeeper
        if isinstance(server, OllamaKeeper):
            from .light import watch as light_on_the_pc
            light_watch = light_on_the_pc(server)
        # Voice, background and typed mode: Red's own SearXNG, started in the
        # background so it never slows Red's start (red/searxng.py).
        from .searxng import WebSearch
        web = WebSearch(settings)
        web.begin()
    try:
        if args.cmd == "setup":
            print(f"Ready: {type(llm).__name__} with model {settings.llm_model}")
            if server:
                server.stop()
                server = None
            code = _setup_voice(settings)
            _setup_web_search(settings)
            return code
        registry = default_registry()
        router = Router(registry, llm)
        if args.cmd == "route":
            _show(router, " ".join(args.text))
            return 0
        executor = Executor(registry, ask=typed_ask, log_path=settings.command_log_path)
        if args.cmd == "run":
            (_show if args.dry_run else lambda r, c: _run(r, executor, c))(router, " ".join(args.text))
            return 0
        if args.dry_run:
            _typed_loop(lambda c: _show(router, c), "Red (dry run). Type a command, or 'quit'.")
            return 0
        if args.typed:
            reminders = attach_reminders(_print_reminder)
            chat = make_chat(router.llm, settings)
            bind_conversation(registry, chat)
            try:
                _typed_loop(lambda c: _run(router, executor, c, chat), "Red. Type a command, or 'quit'.")
            finally:
                if reminders is not None and reminders.on_due is _print_reminder:
                    reminders.on_due = None
            return 0
        return _voice_mode(settings, router, registry, light=light_watch, speech=speech)
    finally:
        if light_watch is not None:
            light_watch.stop()
        if web is not None:
            web.stop()
        if server:
            server.stop()


if __name__ == "__main__":
    raise SystemExit(main())
