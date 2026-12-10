"""Loading the voice parts (Whisper, the speaker, the wake word) and what they are called."""

from __future__ import annotations

import functools
import logging
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from .config import Settings
from .confirm import Ask
from .voice_common import since_start


log = logging.getLogger("red")


# How long to wait for you to start talking after the beep.
START_TIMEOUT_SECONDS = 8.0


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
    """"hey_red" -> "Hey Perch"; a model path -> its file name."""
    pretty = Path(wakeword).stem.replace("_", " ").split(" v0")[0].title()
    if pretty == "Hey Red":              # the shipped phrase; its model folder keeps the old name
        return "Hey Perch"
    return pretty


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
            log.info("Whisper %s is loaded and hears from now on (%.1f s to load, %.1f s after Perch started)",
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
