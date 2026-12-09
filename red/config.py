"""Settings and paths.

Every path Red uses comes from one root folder, RED_HOME. RED_HOME is read
from the environment (default: %LOCALAPPDATA%\\Red). Other settings are read
from the environment first, then from RED_HOME\\config\\.env.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Qwen3.5 4B (March 2026): faster than Qwen2.5 7B on a GPU and about as good at
# picking Red's tools (docs/archive/progress.md 5). PCs with no GPU get Qwen2.5 3B from setup.
DEFAULT_MODEL = "qwen3.5-4b"
GPU_CHOICES = ("auto", "cuda", "vulkan", "cpu")
BACKEND_CHOICES = ("auto", "ollama", "llama.cpp")
WHISPER_DEVICE_CHOICES = ("auto", "cuda", "cpu")

DEFAULT_HOTKEY = "<ctrl>+<alt>+r"
DEFAULT_WAKEWORD = "hey_red"
DEFAULT_WAKEWORD_THRESHOLD = 0.5
DEFAULT_WHISPER_MODEL = "small"
# CPU by default: on a 6 GB GPU, Whisper and the language model don't fit together.
DEFAULT_WHISPER_DEVICE = "cpu"
DEFAULT_PIPER_VOICE = "en_US-lessac-medium"
SEARCH_ENGINE_CHOICES = ("google", "bing", "duckduckgo")
# The browser pages open in (red.browser). "default" is the Windows default.
BROWSER_CHOICES = ("chrome", "edge", "firefox", "default")
TTS_CHOICES = ("kokoro", "piper")
DEFAULT_BROWSER = "chrome"
# How Red shows what it's doing: the companion peeking over the screen edge
# (red/avatar; the glow if its pictures aren't installed), a glow around the
# screen edges, the small corner card, Windows notifications, or nothing.
OVERLAY_CHOICES = ("companion", "glow", "card", "notify", "off")
DEFAULT_OVERLAY = "companion"
# A companion is any folder in RED_HOME\models\companion (scripts/avatar_render/add.py); its id is
# the folder name. Red, Remy and Asha come first.
COMPANION_ID = r"[a-z][a-z0-9_-]{0,31}"
COMPANION_SIZES = ("small", "medium", "large")
# Natural pauses mid-sentence run up to about a second, so wait longer than
# that before deciding you've finished.
DEFAULT_END_SILENCE = 1.5      # seconds of quiet that end a command
# A shorter pause is enough when what you said is a finished sentence
# ("open Edge"); "open Edge and..." still waits DEFAULT_END_SILENCE. 0 turns it off.
# 0.5 s since 2026-11-13: the transcript is made during the pause (below), so a finished
# sentence no longer waits for Whisper after it.
DEFAULT_QUICK_END_SILENCE = 0.5
# Whisper starts on what you said after this much quiet, while the pause goes on; if you
# carry on talking the guess is thrown away. 0 turns it off.
DEFAULT_SPECULATE_AFTER = 0.15
DEFAULT_MAX_COMMAND = 20.0     # seconds; a command is cut off after this
# After every reply (chat, an answer or an action) Red keeps listening this long
# for a follow-up. 0 turns follow-ups off.
DEFAULT_FOLLOW_UP = 10.0
# Conversation mode (the companion's mic button) ends after this long with nothing said.
DEFAULT_CONVERSATION_IDLE = 60.0
# A2g: an unfinished sentence ("open Edge and...") waits this long before Red decides you finished,
# longer than a finished sentence's quick pause. RED_PAUSE_LEARNING learns your own pauses and waits
# a little longer than your typical one instead (red/pauses.py), between 2 and 3 seconds.
DEFAULT_UNFINISHED_WAIT = 2.5
# After Red decides you finished, it keeps the mic open this long; if you carry on talking within
# RED_TAKE_BACK_SECONDS it stops its half-reply and answers the whole thought (red/audio.py ResumeWatch).
DEFAULT_CUT_LOG_SECONDS = 3.0
DEFAULT_TAKE_BACK_SECONDS = 2.5        # 1.5 missed every 2 s pause (scripts/cutoff_check.py, 2026-11-20)
# How Red listens: "name" (say Hey Red), "always" (no name on screen) or "button" (tap to talk, tap
# to finish; nothing ends on a pause). RED_MIC_MODE; the wizard writes it, the listener reads it.
MIC_MODES = ("name", "always", "button")
DEFAULT_MIC_MODE = "name"

# Values that turn the hotkey or the wake word off.
_OFF = {"0", "off", "none", "no", "false", "disabled"}


def red_home() -> Path:
    """Return the RED_HOME folder, without creating it."""
    explicit = os.environ.get("RED_HOME", "").strip()
    if explicit:
        return Path(explicit).expanduser()
    local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
    if local_app_data:
        return Path(local_app_data) / "Red"
    return Path.home() / ".red"


@dataclass(frozen=True)
class Settings:
    home: Path
    llm_url: str | None
    llm_model: str
    llm_backend: str
    llm_gpu: str
    llm_keep_alive: str
    github_token: str | None
    # An Ollama tag to chat on instead of the model's own (a local fine-tune); the model above still
    # decides thinking and takes the screenshots. Empty: the model's own tag.
    llm_tag: str = ""
    # Voice and UI. Defaults match the RED_* variables in .env.example.
    hotkey: str | None = DEFAULT_HOTKEY
    # Microphone off / on (Listener.mute); "off" turns the shortcut off.
    mic_hotkey: str | None = "<ctrl>+<alt>+m"
    wakeword: str | None = DEFAULT_WAKEWORD
    wakeword_threshold: float = DEFAULT_WAKEWORD_THRESHOLD
    whisper_model: str = DEFAULT_WHISPER_MODEL
    whisper_device: str = DEFAULT_WHISPER_DEVICE
    piper_voice: str = DEFAULT_PIPER_VOICE
    # The voice engine (red/tts_kokoro.py): kokoro (natural, CPU) or piper (faster, flatter).
    tts: str = "kokoro"
    voice: str = "af_heart"          # a Kokoro voice
    voice_speed: float = 1.0
    mic_device: str | None = None
    search_engine: str = "google"
    # Web pages for look_up through Red's own SearXNG (red/searxng.py). On unless
    # RED_WEB_SEARCH=off. RED_SEARCH_URL points at another SearXNG on this PC instead.
    web_search: bool = True
    search_url: str | None = None
    browser: str = DEFAULT_BROWSER
    overlay: str = DEFAULT_OVERLAY
    # Which companion is on screen; None means the last one picked from its menu (or Red).
    companion: str | None = None
    # The user's own name for the assistant (A-5): it wakes whoever is on duty, like "Hey Red". "": none.
    assistant_name: str = ""
    companion_size: str = "medium"
    end_silence_seconds: float = DEFAULT_END_SILENCE
    quick_end_silence_seconds: float = DEFAULT_QUICK_END_SILENCE
    speculate_after_seconds: float = DEFAULT_SPECULATE_AFTER
    max_command_seconds: float = DEFAULT_MAX_COMMAND
    follow_up_seconds: float = DEFAULT_FOLLOW_UP
    conversation_idle_seconds: float = DEFAULT_CONVERSATION_IDLE
    # A2g: never cut off mid-thought (red/pauses.py, red/audio.py ResumeWatch).
    unfinished_wait_seconds: float = DEFAULT_UNFINISHED_WAIT
    take_back_seconds: float = DEFAULT_TAKE_BACK_SECONDS
    cut_log_seconds: float = DEFAULT_CUT_LOG_SECONDS
    pause_learning: bool = True
    mic_mode: str = DEFAULT_MIC_MODE
    # Pause listening while another app has the microphone (red/conversation.py OtherAppGuard).
    mic_guard: bool = True
    # Answer only the owner's voice (red/voice_match.py). Off until tested.
    voice_match: bool = False
    voice_match_threshold: float | None = None    # None: voice-setup's own pick
    # How often Red speaks unasked (red/greeter.py): quiet, friendly (greetings) or chatty.
    chattiness: str = "friendly"
    # Opens and hides the chat window (red/chat_window.py); None turns the hotkey off.
    chat_hotkey: str | None = "<ctrl>+<alt>+<space>"
    summon_hotkey: str | None = "<ctrl>+<alt>+h"          # show the companion (it waves) or hide it
    tray: str | None = "on"                               # the tray icon with the companion's menu
    # Dictation (red/dictation.py): hold this key and talk, Red types it into the app in front. "off": no.
    dictation_hotkey: str = "<ctrl>+<cmd>"
    # Plain talk skips the router and goes straight to chat (red/gate.py). RED_CHAT_FIRST=off undoes it.
    chat_first: bool = True
    # Talk and tools in one model call, with the conversation kept in the model's cache
    # (red/understand.py). RED_ONE_CALL=off goes back to the router call, then the chat call.
    one_call: bool = True
    # "Did you say 'date', or 'tell'?" when Whisper is unsure of a word that matters (red/unsure.py).
    # RED_ASK_WHEN_UNSURE=off never asks.
    ask_when_unsure: bool = True
    # Hearing in context: what Red said a moment ago goes to Whisper as the text before your words
    # (red/stt.py context_prompt). RED_HEAR_IN_CONTEXT=off hears every sentence on its own.
    hear_in_context: bool = True
    # Hear at once (A2h): while the big Whisper model loads, a small stand-in hears the first commands
    # (red/stt.py hear_first_model). RED_HEAR_AT_ONCE=off waits for the big model, as before.
    hear_at_once: bool = True
    # How long the language model stays loaded after the last words (red/light.py ModelHold):
    # always, talking, or a time like 15m. "" is the tier's default (15m with a graphics card, 5m without).
    keep_loaded: str = ""

    @property
    def bin_dir(self) -> Path:
        return self.home / "bin"

    @property
    def models_dir(self) -> Path:
        return self.home / "models"

    @property
    def cache_dir(self) -> Path:
        return self.home / "cache"

    @property
    def logs_dir(self) -> Path:
        return self.home / "logs"

    @property
    def config_dir(self) -> Path:
        return self.home / "config"

    @property
    def allowlist_path(self) -> Path:
        return self.config_dir / "allowlist.toml"

    @property
    def command_log_path(self) -> Path:
        return self.logs_dir / "commands.jsonl"

    @property
    def repos_path(self) -> Path:
        return self.config_dir / "repos.toml"

    @property
    def contacts_path(self) -> Path:
        return self.config_dir / "contacts.toml"

    @property
    def vocabulary_path(self) -> Path:
        """Names Whisper should hear right (artists, apps), one per line."""
        return self.config_dir / "vocabulary.txt"

    def ensure_dirs(self) -> None:
        for d in (
            self.bin_dir / "llama.cpp",
            self.models_dir / "llm",
            self.models_dir / "whisper",
            self.models_dir / "piper",
            self.models_dir / "wakeword",
            self.cache_dir / "downloads",
            self.cache_dir / "huggingface",
            self.logs_dir,
            self.config_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)


def _env(name: str) -> str | None:
    value = os.environ.get(name, "").strip()
    return value or None


def _switchable(name: str, default: str) -> str | None:
    """A setting that "off" (or "none", "0", ...) turns off. Unset means the default."""
    value = _env(name)
    if value is None:
        return default
    return None if value.lower() in _OFF else value


def load_settings(home: Path | None = None) -> Settings:
    """Load settings. Values already in the environment win over the .env file."""
    home = home or red_home()
    load_dotenv(home / "config" / ".env", override=False)

    gpu = (_env("RED_LLM_GPU") or "auto").lower()
    if gpu not in GPU_CHOICES:
        raise ValueError(f"RED_LLM_GPU must be one of {GPU_CHOICES}, got {gpu!r}")
    backend = (_env("RED_LLM_BACKEND") or "auto").lower()
    if backend not in BACKEND_CHOICES:
        raise ValueError(f"RED_LLM_BACKEND must be one of {BACKEND_CHOICES}, got {backend!r}")

    whisper_device = (_env("RED_WHISPER_DEVICE") or DEFAULT_WHISPER_DEVICE).lower()
    if whisper_device not in WHISPER_DEVICE_CHOICES:
        raise ValueError(f"RED_WHISPER_DEVICE must be one of {WHISPER_DEVICE_CHOICES}, "
                         f"got {whisper_device!r}")
    threshold_text = _env("RED_WAKEWORD_THRESHOLD") or str(DEFAULT_WAKEWORD_THRESHOLD)
    try:
        threshold = float(threshold_text)
    except ValueError:
        threshold = -1.0
    if not 0.0 < threshold < 1.0:
        raise ValueError(f"RED_WAKEWORD_THRESHOLD must be between 0 and 1, got {threshold_text!r}")
    # Like web_search itself: an unknown engine means Google, not an error.
    engine = (_env("RED_SEARCH_ENGINE") or "google").lower()
    if engine not in SEARCH_ENGINE_CHOICES:
        engine = "google"
    # The same rule as red.browser.configured(): unknown means Chrome.
    browser = (_env("RED_BROWSER") or DEFAULT_BROWSER).lower()
    if browser not in BROWSER_CHOICES:
        browser = DEFAULT_BROWSER
    overlay = (_env("RED_OVERLAY") or DEFAULT_OVERLAY).lower()
    if overlay not in OVERLAY_CHOICES:
        raise ValueError(f"RED_OVERLAY must be one of {OVERLAY_CHOICES}, got {overlay!r}")
    companion = (_env("RED_COMPANION") or "").lower() or None
    if companion is not None and not re.fullmatch(COMPANION_ID, companion):
        raise ValueError(f"RED_COMPANION must be a companion id like red, remy or asha, got {companion!r}")
    companion_size = (_env("RED_COMPANION_SIZE") or "medium").lower()
    if companion_size not in COMPANION_SIZES:
        raise ValueError(f"RED_COMPANION_SIZE must be one of {COMPANION_SIZES}, got {companion_size!r}")
    end_silence =_seconds("RED_END_SILENCE", DEFAULT_END_SILENCE, 0.3, 5.0)
    quick_end = _seconds("RED_QUICK_END_SILENCE", DEFAULT_QUICK_END_SILENCE, 0.0, 5.0)
    speculate = _seconds("RED_SPECULATE_AFTER", DEFAULT_SPECULATE_AFTER, 0.0, 1.0)
    max_command = _seconds("RED_MAX_COMMAND_SECONDS", DEFAULT_MAX_COMMAND, 3.0, 120.0)
    follow_up = _seconds("RED_FOLLOW_UP_SECONDS", DEFAULT_FOLLOW_UP, 0.0, 30.0)
    conversation_idle = _seconds("RED_CONVERSATION_IDLE", DEFAULT_CONVERSATION_IDLE, 10.0, 600.0)
    unfinished_wait = _seconds("RED_UNFINISHED_WAIT", DEFAULT_UNFINISHED_WAIT, 1.0, 5.0)
    take_back = _seconds("RED_TAKE_BACK_SECONDS", DEFAULT_TAKE_BACK_SECONDS, 0.0, 5.0)
    cut_log = _seconds("RED_CUT_LOG_SECONDS", DEFAULT_CUT_LOG_SECONDS, 0.0, 5.0)
    mic_mode = (_env("RED_MIC_MODE") or DEFAULT_MIC_MODE).lower()
    if mic_mode not in MIC_MODES:
        raise ValueError(f"RED_MIC_MODE must be one of {MIC_MODES}, got {mic_mode!r}")
    tts =(_env("RED_TTS") or "kokoro").lower()
    if tts not in TTS_CHOICES:
        raise ValueError(f"RED_TTS must be one of {TTS_CHOICES}, got {tts!r}")
    speed_text = _env("RED_VOICE_SPEED") or "1.0"
    try:
        voice_speed = float(speed_text)
    except ValueError:
        voice_speed = -1.0
    if not 0.7 <= voice_speed <= 1.5:
        raise ValueError(f"RED_VOICE_SPEED must be a number from 0.7 to 1.5, got {speed_text!r}")
    web_text = (_env("RED_WEB_SEARCH") or "on").lower()
    if web_text not in {"on", "off", "1", "0", "true", "false", "yes", "no"}:
        raise ValueError(f"RED_WEB_SEARCH must be on or off, got {web_text!r}")
    match_text = (_env("RED_VOICE_MATCH") or "off").lower()
    if match_text not in {"on", "off", "1", "0", "true", "false", "yes", "no"}:
        raise ValueError(f"RED_VOICE_MATCH must be on or off, got {match_text!r}")
    match_threshold = _env("RED_VOICE_MATCH_THRESHOLD")
    if match_threshold is not None:
        try:
            value = float(match_threshold)
        except ValueError:
            value = -1.0
        if not 0.0 < value < 1.0:
            raise ValueError(f"RED_VOICE_MATCH_THRESHOLD must be between 0 and 1, got {match_threshold!r}")

    # Like the search engine: an unknown value means the default, not an error.
    chattiness = (_env("RED_CHATTINESS") or "friendly").lower()
    if chattiness not in ("quiet", "friendly", "chatty", "companion"):
        chattiness = "friendly"

    # Keep model caches under RED_HOME for this process only.
    # This doesn't change any system or user environment variables.
    os.environ.setdefault("HF_HOME", str(home / "cache" / "huggingface"))

    return Settings(
        home=home,
        llm_url=_env("RED_LLM_URL"),
        llm_model=_env("RED_LLM_MODEL") or DEFAULT_MODEL,
        llm_backend=backend,
        llm_gpu=gpu,
        llm_keep_alive=_env("RED_LLM_KEEP_ALIVE") or "5m",
        github_token=_env("GITHUB_TOKEN"),
        llm_tag=_env("RED_LLM_TAG") or "",
        hotkey=_switchable("RED_HOTKEY", DEFAULT_HOTKEY),
        mic_hotkey=_switchable("RED_MIC_HOTKEY", "<ctrl>+<alt>+m"),
        wakeword=_switchable("RED_WAKEWORD", DEFAULT_WAKEWORD),
        wakeword_threshold=threshold,
        whisper_model=_env("RED_WHISPER_MODEL") or DEFAULT_WHISPER_MODEL,
        whisper_device=whisper_device,
        piper_voice=_env("RED_PIPER_VOICE") or DEFAULT_PIPER_VOICE,
        tts=tts,
        voice=_env("RED_VOICE") or "af_heart",
        voice_speed=voice_speed,
        mic_device=_env("RED_MIC_DEVICE"),
        search_engine=engine,
        web_search=web_text in {"on", "1", "true", "yes"},
        search_url=_env("RED_SEARCH_URL"),
        browser=browser,
        overlay=overlay,
        companion=companion,
        assistant_name=assistant_name(_env("RED_ASSISTANT_NAME") or ""),
        companion_size=companion_size,
        end_silence_seconds=end_silence,
        quick_end_silence_seconds=quick_end,
        speculate_after_seconds=speculate,
        max_command_seconds=max_command,
        follow_up_seconds=follow_up,
        conversation_idle_seconds=conversation_idle,
        unfinished_wait_seconds=unfinished_wait,
        take_back_seconds=take_back,
        cut_log_seconds=cut_log,
        pause_learning=(_env("RED_PAUSE_LEARNING") or "on").lower() not in {"off", "0", "false", "no"},
        mic_mode=mic_mode,
        mic_guard=(_env("RED_MIC_GUARD") or "on").lower() not in {"off", "0", "false", "no"},
        voice_match=match_text in {"on", "1", "true", "yes"},
        voice_match_threshold=float(match_threshold) if match_threshold is not None else None,
        chattiness=chattiness,
        chat_hotkey=_switchable("RED_CHAT_HOTKEY", "<ctrl>+<alt>+<space>"),
        summon_hotkey=_switchable("RED_SUMMON_HOTKEY", "<ctrl>+<alt>+h"),
        tray=_switchable("RED_TRAY", "on"),
        dictation_hotkey=(_env("RED_DICTATION_HOTKEY") or "<ctrl>+<cmd>").strip(),
        chat_first=(_env("RED_CHAT_FIRST") or "on").lower() not in {"off", "0", "false", "no"},
        one_call=(_env("RED_ONE_CALL") or "on").lower() not in {"off", "0", "false", "no"},
        ask_when_unsure=(_env("RED_ASK_WHEN_UNSURE") or "on").lower() not in {"off", "0", "false", "no"},
        hear_in_context=(_env("RED_HEAR_IN_CONTEXT") or "on").lower() not in {"off", "0", "false", "no"},
        hear_at_once=(_env("RED_HEAR_AT_ONCE") or "on").lower() not in {"off", "0", "false", "no"},
        keep_loaded=_keep_loaded(),
    )


KEEP_LOADED_RE = re.compile(r"(always|talking|\d+(\.\d+)?\s*[smh])")


def _keep_loaded() -> str:
    """RED_KEEP_LOADED: always, talking, or a time (15m, 90s, 1h); unset is "" (the tier's default)."""
    text = (_env("RED_KEEP_LOADED") or "").strip().lower()
    if text and not KEEP_LOADED_RE.fullmatch(text):
        raise ValueError(f"RED_KEEP_LOADED must be always, talking or a time like 15m, got {text!r}")
    return text.replace(" ", "")


# Words that can't be a wake name: they're said all the time, or they're already one.
_NOT_A_NAME = frozenset({
    "hey", "hi", "hello", "ok", "okay", "yes", "yeah", "no", "the", "you", "me", "my", "and", "but", "stop",
    "play", "open", "close", "computer", "assistant", "milo", "remy", "asha", "bruno", "winston",
})


def assistant_name(raw: str) -> str:
    """RED_ASSISTANT_NAME as the name to use, or "" when it can't be one.

    One word of letters (a hyphen or apostrophe inside is fine), 2-16 long, not a common word and not
    a companion's own name. A bad value is ignored, never an error: a name typed in the wizard must
    not stop Red from starting. Capitalised as a name ("nova" -> "Nova")."""
    name = " ".join(raw.split())
    if not re.fullmatch(r"[^\W\d_](?:[^\W\d_]|['-](?=[^\W\d_])){1,15}", name):
        return ""
    if name.lower() in _NOT_A_NAME:
        return ""
    return name[:1].upper() + name[1:] if name.islower() else name


def _seconds(name: str, default: float, low: float, high: float) -> float:
    """A number of seconds between low and high. Unset means the default."""
    text = _env(name)
    if text is None:
        return default
    try:
        value = float(text)
    except ValueError:
        value = float("nan")
    if not low <= value <= high:
        raise ValueError(f"{name} must be a number of seconds from {low:g} to {high:g}, got {text!r}")
    return value
