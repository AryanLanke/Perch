"""VoiceApp: one object that owns the listener, the speaker, the model and the conversation."""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Callable
from . import events
from .chat import make_chat
from .config import Settings
from .confirm import Ask, typed_ask, with_fallback
from .conversation import Conversation, OtherAppGuard
from .executor import Executor, run_later
from .model_keep import attach_reminders
from .router import Router
from .speech import SpeechStream
from .typed_mode import bind_conversation
from .voice_common import since_start
from .voice_ears import EarsMixin
from .voice_exchange import ExchangeMixin
from .voice_load import Voice, pretty_hotkey, pretty_wakeword


log = logging.getLogger("red")


# After chat, a reply that asks you something, or a failure, Perch keeps
# listening (without "Anything else?": the chime says it's listening), up to
# this many follow-ups in a row, so it can never loop forever. After an
# action it just goes quiet.
MAX_FOLLOW_UPS = 6


# How long the spoken reply may wait for a tool's follow-through work.
LATER_WAIT_SECONDS = 6.0


CACHE_CHECK_SECONDS = 3.0           # how often the one call's cache is checked between turns


class VoiceApp(EarsMixin, ExchangeMixin):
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
            self.out(f"  Perch asks: {question}")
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
        sounds.watch_voice(lambda: bool(getattr(voice.speaker, "speaking", False)))   # no reaction over Perch's voice
        self.listener = None
        self.notice = ""        # why the wake word is off, if it is
        self.reminders = None   # red.scheduler's Scheduler, when it exists
        self._turn = threading.RLock()  # one command or reminder at a time
        self._next_question = 0         # which FOLLOW_UP_QUESTIONS comes next
        self._stream: SpeechStream | None = None   # what Perch is saying right now, if streamed
        self._resume_watch = None       # A2g: listening on after a cut, in case you carry on talking
        self._called = ""                # A-4: who "Remy, switch to Perch" called, until the command is heard
        self._interrupted = False       # "Hey Perch" (or the hotkey) while Perch was talking
        self._interruptible = False
        # Conversation mode and the zipped mouth (red/conversation.py), shared with the mic button.
        self.conversation = Conversation(settings.cache_dir / "mic.json",
                                         idle_seconds=getattr(settings, "conversation_idle_seconds", 60.0),
                                         sound=getattr(voice, "conversation_sound", None))
        self.mic_guard: OtherAppGuard | None = None
        self._toggle_lock = threading.Lock()
        self._in_turn = False           # a trigger is being handled (the button then waits for it)
        self._recording = False         # the microphone is recording a command right now
        self._last_said = ""            # Perch's last reply, to catch its own echo
        from .mic_level import MicLevel
        cache = getattr(settings, "cache_dir", None)
        self.mic_level = MicLevel(cache / "mic-level.json" if cache else None)   # "your microphone is quiet"
        from .pauses import Pauses
        self.pauses = Pauses(cache / "pauses.json" if cache else None,
                             enabled=getattr(settings, "pause_learning", True))   # A2g: the user's own pauses
        self._spoke_at = 0.0            # when Perch last stopped talking (time.monotonic)
        self._names: tuple[list[str], list[str]] | None = None   # (companion names, contacts), read once
        self._held = ""                 # a sentence Perch asked "For me?" about, waiting for the answer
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
                log.info("Startup: listening for \"Hey Perch\", %.1f s after Perch started", since_start())
                return listener
            except Exception as e:  # noqa: BLE001 - unknown name, missing model, no microphone
                log.warning("Wake word %r unavailable: %s", s.wakeword, e)
                # The details (which can name other models) go to red.log only.
                self.notice = (f"The wake word \"{pretty_wakeword(s.wakeword)}\" isn't available, "
                               "so only the hotkey works. Details are in red.log.")
        if not s.hotkey and s.mic_mode != "button":
            raise RuntimeError("The hotkey is off and the wake word isn't available, "
                               "so nothing can start Perch. Set RED_HOTKEY in .env.")
        listener = self.voice.listener_factory(self.handle, s.hotkey, None, model_dir=model_dir,
                                               threshold=s.wakeword_threshold, **self._mic_kwargs())
        listener.start()
        self.listener = listener
        self._wire_interrupt(listener)
        if s.mic_mode == "button":
            log.info("Startup: button mode — tap to talk, tap again when done (%.1f s after Perch started)",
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
        """While Perch talks, a wake clip that is only Perch's own voice through the speakers never goes to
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
            log.warning("Couldn't keep Perch's own voice out of the wake check", exc_info=True)

    def interrupt(self) -> None:
        """Hey Perch (or the hotkey) while Perch is talking: stop talking and listen."""
        if not self._interruptible or self.conversation.paused:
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
        """While Perch talks, the wake word listens again, so you can cut in."""
        if on == self._interruptible:
            return
        self._interruptible = on
        allow = getattr(self.listener, "allow_interrupt", None)
        if allow is not None:
            try:
                allow(on)
            except Exception:  # noqa: BLE001 - only a nicety; Perch still answers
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
        while speaking so Perch doesn't hear itself.
        """
        with self._turn:
            try:
                self.out(f"Perch ({label}): {text}")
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
        """A hello from red/greeter.py: said only when Perch is free, never queued behind a command."""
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
            def pause_for_other_app():
                listener.pause(wait=False)
                self._stop_talking()

            self.mic_guard = OtherAppGuard(self.conversation, pause_for_other_app, listener.resume).start()
        self.reminders = (self._attach or attach_reminders)(self.announce)
        if self.notice:
            self.out(self.notice)
        ready = self.ready_text()
        self.out(f"Ready. {ready} Ctrl+C quits.")
        self._state("idle", f"Perch is ready. {ready}")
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
        """The user called Perch: if the model was unloaded, it loads now, while they're still talking."""
        hold = self.model_hold
        if hold is not None:
            try:
                hold.wake()
            except Exception:  # noqa: BLE001 - the turn's own request loads it anyway
                log.exception("Couldn't start loading the model")

    def free_ears(self) -> bool:
        """A Whisper on the GPU (large-v3-turbo, 1.15 GB) goes with the model's memory (A2e): an idle Perch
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
        down) and so does a Whisper there; quitting then stops Perch's own Ollama and SearXNG."""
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
        (the mic button), every sentence is for Perch, turn after turn, until it ends."""
        conv = self.conversation
        if not conv.prepare_session():
            return
        if source == "conversation":
            conv.begin("button")
        elif source in ("wakeword", "hotkey"):
            conv.unzip()                               # "Hey Perch" opens a zipped mouth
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
                    conv.begin("button")               # clicked while Perch answered: carry on talking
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
        except Exception as e:  # noqa: BLE001 - one bad command must not stop Perch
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

        Off: conversation mode starts (a rising chime; every sentence is for Perch). On, or while Perch is
        listening: Perch zips its mouth (a falling chime and the zipper). Returns True when conversation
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
            self._stop_talking()                       # Perch was answering: stop, and listen
        if not started:
            log.warning("Couldn't start conversation mode: Perch isn't listening yet")
        return started

    def _speaking(self, text: str) -> None:
        """The first streamed sentence is on its way: show it, and let you cut in."""
        if self.conversation.paused:
            self._stop_talking()
            return
        self._allow_interrupt(True)
        self._state("speaking", text)

    def _finish_stream(self, stream: SpeechStream, last: str, question: str, timer) -> None:
        """The answer is (being) spoken already: add the follow-up question, then wait."""
        self.out(f"Perch: {last}")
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
        if self.conversation.paused:
            return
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
        """Show and speak `reply`. `meanwhile` (a tool's follow-through) runs while Perch speaks."""
        self.out(f"Perch: {reply}")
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
