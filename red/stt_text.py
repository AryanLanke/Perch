"""What Whisper is told and what is done to what it says: prompts, vocabulary, name fixes."""

from __future__ import annotations

import re
import threading
from pathlib import Path
from .stt_models import CPU_FALLBACK, DEFAULT_BEAM, WHISPER_MODELS


def default_beam(model: str) -> int:
    return DEFAULT_BEAM.get(model, 1)


def hear_first_model(model: str, model_dir: Path) -> str | None:
    """"Hear at once" (A2h): the small stand-in that hears the first commands while a GPU-sized `model`
    loads, or None to load `model` itself. Only for a model with a stand-in (CPU_FALLBACK) whose files are
    already here, so nothing is downloaded at start-up for it."""
    light = CPU_FALLBACK.get(model)
    if light is None or not WHISPER_MODELS[light].present(Path(model_dir) / light):
        return None
    return light


# Hearing in context (A2e2, docs/archive/plan-v1.md A2e step 6): what Red just said goes to Whisper as the text before
# the user's words (initial_prompt, after the hotwords), the way Wispr Flow uses context: an answer to
# "What's on your mind?" is "I don't want to tell you", not "I don't wanna date you". Only the end of
# Red's line (the words nearest the answer), and only a line said a moment ago.
CONTEXT_WORDS = 30


# A transcript that repeats this many words of the prompt in a row was read back from it, not heard
# (the multilingual small read its hotwords back, A2e): decoded again without the prompt.
READ_BACK_RUN = 4


_WORD = re.compile(r"[a-z0-9']+")


def context_prompt(context: str | None) -> str | None:
    """Red's last line as Whisper's prompt: the last CONTEXT_WORDS words, one line, or None."""
    words = " ".join(str(context or "").split()).split(" ")
    words = [w for w in words if w]
    return " ".join(words[-CONTEXT_WORDS:]) or None


def reads_back(text: str, prompt: str | None, run: int = READ_BACK_RUN) -> bool:
    """True when `text` holds `run` or more words of `prompt` in a row (or, when shorter, is three or
    more of them in a row and nothing else): Whisper copied the prompt instead of hearing the clip. A
    one- or two-word answer that repeats Red's words ("tell", "the lo-fi one") is an answer."""
    if not prompt or not text:
        return False
    said = _WORD.findall(text.lower())
    given = _WORD.findall(prompt.lower())
    if not said or not given:
        return False
    best = 0
    prev = [0] * (len(given) + 1)
    for a in said:
        cur = [0] * (len(given) + 1)
        for j, b in enumerate(given, 1):
            if a == b:
                cur[j] = prev[j - 1] + 1
                best = max(best, cur[j])
        prev = cur
    return best >= min(run, len(said)) and best >= 3


HYPOTHESES = 5      # the beam's hypotheses kept by hear() (beam 5 holds 5; greedy decoding has 1)


class _Hypotheses:
    """Wraps CTranslate2's Whisper inside faster-whisper so that hear() also gets the beam's other
    hypotheses (num_hypotheses): free, since the beam already holds them. Any other call is unchanged."""

    def __init__(self, model):
        self._model = model
        self.local = threading.local()

    def __getattr__(self, name):
        return getattr(self._model, name)

    def generate(self, *args, **kwargs):
        want = getattr(self.local, "want", 0)
        beam = kwargs.get("beam_size", 1)
        if want and beam > 1:
            kwargs["num_hypotheses"] = min(want, beam)
        results = self._model.generate(*args, **kwargs)
        if want:
            self.local.results = results if beam > 1 else None   # a temperature fallback: no beam
        return results


# Names Whisper mishears without help ("Heiko Pilot", "Hey CD"). Given to
# faster-whisper as hotwords: on Piper test sentences, base.en got 97% of
# these names right with them and 87% without, in the same time
# (docs/archive/progress.md 7.2). Kept short: a long prompt slows Whisper down and can
# make it invent words.
BASE_VOCABULARY = ("Hey Copilot", "Hey Siri", "Alexa", "OK Google", "Gemini", "YouTube",
                   "Chrome", "Edge", "Red")


MAX_VOCABULARY_CHARS = 250


# Split forms of "Copilot" that remain even with the hotwords.
_COPILOT = re.compile(r"\b(?:hey\s*co|heyco|heiko|haco|haeco)[\s-]*pilot\b", re.IGNORECASE)


def read_vocabulary(path: Path | str | None) -> list[str]:
    """Names from RED_HOME\\config\\vocabulary.txt: one per line, # comments and blanks skipped.

    The user writes artist names ("LE SSERAFIM", "Arijit Singh") here so Whisper
    hears them right; the file is read on every transcription, so edits apply
    without restarting Red.
    """
    if path is None:
        return []
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    names = []
    for line in lines:
        name = line.split("#", 1)[0].strip()
        if name:
            names.append(name)
    return names


def command_vocabulary(*names: str, first: tuple[str, ...] = ()) -> str:
    """The hotwords for commands: `first` (the user's name, the companions), the fixed names, then app
    and contact names, kept short."""
    seen: set[str] = set()
    words: list[str] = []
    size = 0
    for name in (*first, *BASE_VOCABULARY, *names):
        name = " ".join(str(name).split())
        key = name.lower()
        if not name or key in seen or len(name) > 40:
            continue
        if size + len(name) + 2 > MAX_VOCABULARY_CHARS:
            break
        seen.add(key)
        words.append(name)
        size += len(name) + 2
    return ", ".join(words)


def fix_names(text: str) -> str:
    """'Heyco Pilot' -> 'Hey Copilot'."""
    return _COPILOT.sub("Hey Copilot", text)
