"""Speech to text with Whisper through faster-whisper.

The model is pinned to a Hugging Face commit and SHA-256 per file and stored
under RED_HOME\\models\\whisper\\<model>. It loads on first use: on the GPU
(float16) when CUDA works, otherwise on the CPU (int8). Any CUDA error, at
load time or during the first transcription, switches to the CPU for the rest
of the session.
"""

from __future__ import annotations

import contextlib
import functools
import itertools
import logging
import re
import threading
from pathlib import Path
from typing import Callable

import numpy as np

from red.audio import SAMPLE_RATE, PinnedFiles, hf_url, to_float32
from red.llm import Asset
from red.unsure import Heard, Word

log = logging.getLogger(__name__)

DEVICE_CHOICES = ("auto", "cuda", "cpu")

WHISPER_MODELS: dict[str, PinnedFiles] = {
    "small": PinnedFiles(
        hf_url("Systran/faster-whisper-small", "536b0662742c02347bc0e980a01041f333bce120"),
        (
            Asset("config.json", "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828"),
            Asset("model.bin", "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
            Asset("tokenizer.json", "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
            Asset("vocabulary.txt", "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"),
        ),
    ),
    # Small English-only models, used by the "Hey Red" wake word detector.
    "tiny.en": PinnedFiles(
        hf_url("Systran/faster-whisper-tiny.en", "0d3d19a32d3338f10357c0889762bd8d64bbdeba"),
        (
            Asset("config.json", "14b1b421a90349bc551b881461426b561a874049cb9e4c4864f2ca384f6a7cc5"),
            Asset("model.bin", "1a5afae06a4db91c975c9a9d78be5cc110ee4ea022ad57d55492e4550e936b2a"),
            Asset("tokenizer.json", "929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df"),
            Asset("vocabulary.txt", "ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf"),
        ),
    ),
    # For PCs with an 8 GB+ GPU, where it runs on the GPU next to the model.
    "small.en": PinnedFiles(
        hf_url("Systran/faster-whisper-small.en", "d1d751a5f8271d482d14ca55d9e2deeebbae577f"),
        (
            Asset("config.json", "666a9605530ac1f61fa8177f3702b4dacec9966749e42610839fcc32661d5fae"),
            Asset("model.bin", "62b2a45b05ee59acb4a5341b33ee35e041395d378d418a18acfe4c9e768ee37a"),
            Asset("tokenizer.json", "929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df"),
            Asset("vocabulary.txt", "ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf"),
        ),
    ),
    "base.en": PinnedFiles(
        hf_url("Systran/faster-whisper-base.en", "3d3d5dee26484f91867d81cb899cfcf72b96be6c"),
        (
            Asset("config.json", "f3bc3821e9fc76a27bae538e11ae5b677dcdd352b4600429ce7951d398569aeb"),
            Asset("model.bin", "2a166925539a16005f14ff328359f9b9adb9dc4fb631bb3b227526862e93e2ef"),
            Asset("tokenizer.json", "929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df"),
            Asset("vocabulary.txt", "ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf"),
        ),
    ),
    # The accurate ones (A2e: base.en misheard the user most of the time). MIT, CTranslate2 float16
    # weights, run as int8 on the GPU (GPU_COMPUTE_TYPE): about half the VRAM. Both read
    # preprocessor_config.json for their 128 mel bins.
    "large-v3-turbo": PinnedFiles(
        hf_url("deepdml/faster-whisper-large-v3-turbo-ct2", "4df90f75321148c3a29a9e2351b7ddf8f5b115a8"),
        (
            Asset("config.json", "b0253ea6c0d3bea6b1e19e91a02acfd3b53f4467362efcb5a3e6b16c9b3a9b7e"),
            Asset("model.bin", "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da"),
            Asset("preprocessor_config.json", "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711"),
            Asset("tokenizer.json", "297b13372ac43916285644fb9687add3cc62ee2a1adb60da3dc25cc94c1871fd"),
            Asset("vocabulary.json", "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1"),
        ),
    ),
    "distil-large-v3": PinnedFiles(
        hf_url("Systran/faster-distil-whisper-large-v3", "c3058b475261292e64a0412df1d2681c06260fab"),
        (
            Asset("config.json", "90c55f775cc4e0bb17293d0bf12f96557a486f20dea886fabd8e6075a3588b21"),
            Asset("model.bin", "b79368e19b6623813609431a6e5ee309a71506701ebc49fd7820e692dec7c5f5"),
            Asset("preprocessor_config.json", "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711"),
            Asset("tokenizer.json", "6d8cbd7cd0d8d5815e478dac67b85a26bbe77c1f5e0c6d76d1ce2abc0e5f21ca"),
            Asset("vocabulary.json", "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1"),
        ),
    ),
}

COMPUTE_TYPE = {"cuda": "float16", "cpu": "int8"}
# Per model on the GPU, where float16 would hold twice the VRAM for the same words.
GPU_COMPUTE_TYPE = {"large-v3-turbo": "int8_float16", "distil-large-v3": "int8_float16"}

# Measured on the user's own voice (A2e, scripts/voice_bench.py, D:\RED\cache\voice-bench\a2e-*.jsonl):
# - the large-v3 family loops with the short encoder window ("Herod. Herod. Herod.", 343% word errors
#   on "Hey Red"), so it always reads the full 30 s (0.26 s a sentence on the RTX 4050 all the same);
# - beam 5 costs nothing there and heard the most; base.en and tiny.en stay greedy (beam 5 was worse on
#   the user's talk);
# - on the CPU it takes 1.9 s a sentence, so when the GPU can't run it Red hears with small.en instead.
FULL_WINDOW_MODELS = frozenset({"large-v3-turbo", "distil-large-v3"})
DEFAULT_BEAM = {"large-v3-turbo": 5, "distil-large-v3": 5, "small.en": 5, "small": 5}
CPU_FALLBACK = {"large-v3-turbo": "small.en", "distil-large-v3": "small.en"}


WORDS_MAX_SECONDS = 30.0      # Transcriber.hear gives hypotheses and word probabilities up to one window
WORD_PROBABILITIES = False    # hear() measures each word too: no better than the scores alone (A2e), +115 ms on a CPU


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

# (model folder, device, compute type) -> an object with faster-whisper's transcribe()
ModelFactory = Callable[[str, str, str], object]


def cuda_available() -> bool:
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


def add_nvidia_dll_dirs() -> list[str]:
    """Let CTranslate2 find cuBLAS/cuDNN from the optional nvidia-*-cu12 pip packages.

    Only this process's PATH changes. Returns the folders that were added.
    """
    import importlib.util
    import os

    spec = importlib.util.find_spec("nvidia")
    if spec is None or not spec.submodule_search_locations:
        return []
    added = []
    path = os.environ.get("PATH", "")
    for root in spec.submodule_search_locations:
        for pkg in ("cublas", "cudnn", "cuda_runtime", "cuda_nvrtc"):
            d = Path(root) / pkg / "bin"
            if d.is_dir() and str(d) not in path:
                added.append(str(d))
    if added:
        os.environ["PATH"] = os.pathsep.join(added + [path])
        for d in added:
            os.add_dll_directory(d)
    return added


# --- A shorter encoder window ------------------------------------------------
#
# Whisper's encoder always reads 30 s of audio, padded with silence, so a 2 s
# command costs as much as a 30 s one: about 0.5 s on this CPU (base.en). The
# encoder works on any shorter window too. Measured on this PC's 10 recorded
# "Hey Red, open YouTube" clips (base.en, int8, 8 threads): 30 s window 0.62 s,
# 10 s window 0.19 s. But 4-10 s windows made Whisper repeat words on clean
# spoken test clips (word errors 170-300%), while 14 s kept them (7.2% against
# 6.9% for the full window) at 0.2 s instead of 0.52 s (scripts/voice_bench.py,
# docs/archive/progress.md "Hearing fast"). So: the clip's length plus a margin, at least
# 14 s, in steps of 2 s; the full 30 s for long clips; and a transcript that
# loops is redone with the full window.

FULL_WINDOW_FRAMES = 3000            # 30 s at Whisper's 100 frames per second
MIN_WINDOW_SECONDS = 14.0           # 4-10 s windows made Whisper loop on clean clips (voice_bench)
WINDOW_STEP_SECONDS = 2.0
WINDOW_MARGIN_SECONDS = 0.6
MAX_SHORT_WINDOW_SECONDS = 16.0      # longer clips use the full window

_window = threading.local()
_window_patched = False
_window_lock = threading.Lock()


def encoder_frames(seconds: float) -> int:
    """The encoder window, in 10 ms frames, for a clip `seconds` long."""
    want = max(MIN_WINDOW_SECONDS, seconds + WINDOW_MARGIN_SECONDS)
    steps = -(-want // WINDOW_STEP_SECONDS)             # round up to a whole step
    window = steps * WINDOW_STEP_SECONDS
    if window > MAX_SHORT_WINDOW_SECONDS:
        return FULL_WINDOW_FRAMES
    return int(window * 100)


def looks_looped(text: str, run: int = 5) -> bool:
    """Whisper stuck on one word or phrase: the same word `run` times in a row, or '//' loops."""
    words = text.lower().split()
    streak = 1
    for before, word in zip(words, words[1:]):
        streak = streak + 1 if word == before else 1
        if streak >= run:
            return True
    return False


def install_window_patch() -> bool:
    """Let this thread choose faster-whisper's encoder window (see above).

    faster-whisper pads every segment's features with `pad_or_trim(segment)`. This
    wraps that function so that, inside `short_window(...)`, it pads to the chosen
    length instead. Outside it nothing changes. Returns False (and the full window
    stays) if faster-whisper's internals are not what this expects.
    """
    global _window_patched
    with _window_lock:
        if _window_patched:
            return True
        try:
            import faster_whisper.transcribe as ft
            original = ft.pad_or_trim
            if not callable(original):
                return False
        except Exception:  # noqa: BLE001 - no faster-whisper: nothing to patch
            return False

        def pad_or_trim(array, length=FULL_WINDOW_FRAMES, *, axis=-1):
            frames = getattr(_window, "frames", None)
            if frames and length == FULL_WINDOW_FRAMES:
                length = frames
            return original(array, length, axis=axis)

        ft.pad_or_trim = pad_or_trim
        _window_patched = True
        return True


class short_window:
    """`with short_window(seconds):` Whisper runs in this thread with a window that fits the clip."""

    def __init__(self, seconds: float):
        self.frames = encoder_frames(seconds)

    def __enter__(self):
        self._before = getattr(_window, "frames", None)
        _window.frames = self.frames if self.frames < FULL_WINDOW_FRAMES else None
        return self

    def __exit__(self, *exc):
        _window.frames = self._before


def _faster_whisper_model(path: str, device: str, compute_type: str, cpu_threads: int = 0):
    from faster_whisper import WhisperModel
    install_window_patch()
    return WhisperModel(path, device=device, compute_type=compute_type, cpu_threads=cpu_threads)


@contextlib.contextmanager
def _wanting(beam: _Hypotheses | None):
    """Hypotheses only for the call that asked for them."""
    try:
        yield
    finally:
        if beam is not None:
            beam.local.want = 0


class Transcriber:
    def __init__(self, model_dir: Path, model: str = "small", device: str = "auto", *,
                 language: str | None = "en", beam_size: int = 5,
                 vad_filter: bool = True, hotwords: str | None = None,
                 vocabulary_file: Path | str | None = None,
                 max_new_tokens: int | None = None, fit_window: bool = True, cpu_threads: int = 0,
                 model_factory: ModelFactory = _faster_whisper_model,
                 cuda_check: Callable[[], bool] = cuda_available):
        if model not in WHISPER_MODELS:
            raise ValueError(f"Unknown Whisper model {model!r}; choose from {sorted(WHISPER_MODELS)}")
        device = device.lower()
        if device not in DEVICE_CHOICES:
            raise ValueError(f"Whisper device must be one of {DEVICE_CHOICES}, got {device!r}")
        self.model_dir = Path(model_dir)
        self.model_name = model
        self.requested_device = device
        self.language = language
        self.beam_size = beam_size
        self.vad_filter = vad_filter
        self.hotwords = hotwords
        self.vocabulary_file = Path(vocabulary_file) if vocabulary_file else None
        self.max_new_tokens = max_new_tokens
        # fit Whisper's window to the clip (see above); never for the large-v3 family (it loops)
        self.fit_window_wanted = fit_window
        self.fit_window = fit_window and model not in FULL_WINDOW_MODELS
        if cpu_threads and model_factory is _faster_whisper_model:
            model_factory = functools.partial(_faster_whisper_model, cpu_threads=cpu_threads)
        self._factory = model_factory
        self._cuda_check = cuda_check
        self._model = None
        self.device: str | None = None      # the device actually in use, once loaded
        self.upgrade_target: str | None = None   # a bigger model to swap in once loaded (hear_first_model, A2h)
        self._lock = threading.Lock()

    @property
    def path(self) -> Path:
        return self.model_dir / self.model_name

    @property
    def compute_type(self) -> str | None:
        return self._compute(self.device) if self.device else None

    def _compute(self, device: str) -> str:
        if device == "cuda":
            return GPU_COMPUTE_TYPE.get(self.model_name, COMPUTE_TYPE["cuda"])
        return COMPUTE_TYPE[device]

    @property
    def loaded(self) -> bool:
        return self._model is not None

    def download(self, *, stand_in: bool = False) -> Path:
        """Fetch the pinned model files if they're missing. Returns the model folder. `stand_in`: also
        its CPU stand-in (CPU_FALLBACK), so a GPU that can't run it still hears offline (setup)."""
        light = CPU_FALLBACK.get(self.model_name) if stand_in else None
        if light:
            WHISPER_MODELS[light].ensure(self.model_dir / light, label=f"Whisper {light}")
        return WHISPER_MODELS[self.model_name].ensure(self.path, label=f"Whisper {self.model_name}")

    def _create(self, device: str):
        model = self._factory(str(self.path), device, self._compute(device))
        if device == "cuda":
            # CUDA libraries load lazily, so a missing cuBLAS only shows up when
            # the model first runs. Run it once now, so a failure falls back to
            # the CPU at startup instead of during your first command.
            segments, _ = model.transcribe(np.zeros(SAMPLE_RATE, np.float32), language=self.language,
                                           beam_size=1, vad_filter=False, without_timestamps=True)
            list(segments)
        inner = getattr(model, "model", None)
        if inner is not None and callable(getattr(inner, "generate", None)) and not isinstance(inner, _Hypotheses):
            model.model = _Hypotheses(inner)
        self._model = model
        self.device = device

    def load(self) -> None:
        """Load the model now instead of on the first transcription."""
        with self._lock:
            if self._model is not None:
                return
            self.download()
            want_gpu = self.requested_device == "cuda" or (
                self.requested_device == "auto" and self._cuda_check())
            if want_gpu:
                add_nvidia_dll_dirs()
                try:
                    self._create("cuda")
                    return
                except Exception as e:
                    log.warning("Whisper could not start on the GPU (%s); using the CPU.", e)
                    self._cpu_model()
            self._create("cpu")

    def _cpu_model(self) -> None:
        """A GPU-sized model that can't have the GPU hears with its CPU stand-in (CPU_FALLBACK)."""
        light = CPU_FALLBACK.get(self.model_name)
        if light is None:
            return
        log.warning("Whisper %s needs the GPU (1.9 s a sentence on the CPU); hearing with %s instead.",
                    self.model_name, light)
        self.model_name = light
        self.fit_window = self.fit_window_wanted
        self.download()

    def _fall_back_to_cpu(self, error: Exception) -> None:
        log.warning("Whisper failed on the GPU (%s); switching to the CPU.", error)
        with self._lock:
            self._model = None
            self._cpu_model()
            self._create("cpu")

    def upgrade_to(self, model: str) -> bool:
        """Swap in a bigger model once it has loaded (A2h, "hear at once"): the current one hears until then.

        The new model loads on its own Transcriber, so the lock is held only for the swap. True when it was
        swapped. A model that loads on the CPU instead (CPU_FALLBACK) is swapped in the same way."""
        if model == self.model_name:
            return False
        newer = Transcriber(self.model_dir, model, self.requested_device, language=self.language,
                            beam_size=default_beam(model), vad_filter=self.vad_filter, hotwords=self.hotwords,
                            vocabulary_file=self.vocabulary_file, max_new_tokens=self.max_new_tokens,
                            fit_window=self.fit_window_wanted, model_factory=self._factory,
                            cuda_check=self._cuda_check)
        newer.load()
        with self._lock:
            self._model, self.device = newer._model, newer.device
            self.model_name, self.fit_window = newer.model_name, newer.fit_window
            self.beam_size = newer.beam_size
        return True

    def unload(self) -> bool:
        """Give the model's memory back (VRAM on the GPU); the next transcription loads it again.
        True when it was on the GPU."""
        with self._lock:
            was_gpu = self._model is not None and self.device == "cuda"
            self._model = None
            self.device = None
        return was_gpu

    @property
    def on_gpu(self) -> bool:
        return self._model is not None and self.device == "cuda"

    def hotwords_text(self) -> str | None:
        """The names to bias Whisper toward: the fixed ones plus the user's vocabulary file."""
        names = read_vocabulary(self.vocabulary_file)
        if not names:
            return self.hotwords
        base = [n.strip() for n in (self.hotwords or "").split(",") if n.strip()]
        return command_vocabulary(*base, *names)

    def _run(self, audio: np.ndarray, full: bool = False, hypotheses: bool = False,
             words: bool = False, context: str | None = None) -> Heard:
        prompt = context_prompt(context)
        heard = self._decode(audio, full, hypotheses, words, prompt)
        if prompt and reads_back(heard.text, prompt):
            # Red's words, back: either the user picked from them ("in an hour" to "now, or in an
            # hour?"; 15 of 16 here) or Whisper copied the prompt (1 of 16: a noisy "Pune." heard as
            # "a happy one"). Heard without the prompt, a real answer still holds them.
            plain = self._decode(audio, full, hypotheses, words, None)
            if not reads_back(plain.text, prompt):
                log.info("Whisper read Red's last line back (%r); heard %r without it.", heard.text, plain.text)
                return plain
        return heard

    def _decode(self, audio: np.ndarray, full: bool, hypotheses: bool, words: bool,
                prompt: str | None) -> Heard:
        extra = {"max_new_tokens": self.max_new_tokens} if self.max_new_tokens else {}
        if prompt:
            extra["initial_prompt"] = prompt
        # Hypotheses and word probabilities only within one 30 s window: with word_timestamps
        # faster-whisper moves on to the end of the last word and decodes what's left of the clip
        # again, and on the silence after a command it makes things up ("Thank you.", "See you next
        # time."; A2e, 2026-11-15). The first window already holds every word, so the rest is never
        # decoded (segments is lazy). Longer clips get neither: Red never asks about a long sentence.
        one_window = audio.size <= WORDS_MAX_SECONDS * SAMPLE_RATE
        hypotheses = hypotheses and one_window
        words = words and hypotheses
        if words:
            extra["word_timestamps"] = True
        beam = getattr(self._model, "model", None)
        beam = beam if isinstance(beam, _Hypotheses) else None
        if beam is not None:
            beam.local.want = HYPOTHESES if hypotheses else 0
            beam.local.results = None
        window = short_window(audio.size / SAMPLE_RATE) if self.fit_window and not full else contextlib.nullcontext()
        with window, _wanting(beam):
            segments, _info = self._model.transcribe(
                audio,
                language=self.language,
                beam_size=self.beam_size,
                vad_filter=self.vad_filter,
                hotwords=self.hotwords_text(),
                condition_on_previous_text=False,
                without_timestamps=True,
                **extra,
            )
            # segments is a generator: decoding (and any CUDA error) happens here.
            segments = list(itertools.islice(segments, 1)) if hypotheses else list(segments)
        text = " ".join(" ".join(s.text.strip() for s in segments).split())
        if self.fit_window and not full and looks_looped(text) and audio.size / SAMPLE_RATE < MAX_SHORT_WINDOW_SECONDS:
            log.info("Whisper repeated itself with a short window; running again with the full one.")
            return self._decode(audio, True, hypotheses, words, prompt)
        heard_words = tuple(Word(w.word.strip(), float(w.probability))
                            for s in segments for w in (getattr(s, "words", None) or ()) if w.word.strip())
        logprobs = [s.avg_logprob for s in segments if getattr(s, "avg_logprob", None) is not None]
        score, others = self._hypotheses(beam, text) if hypotheses else (None, ())
        return Heard(fix_names(text), heard_words, min(logprobs) if logprobs else None, score, others)

    def _hypotheses(self, beam, text: str) -> tuple[float | None, tuple[tuple[str, float], ...]]:
        """The beam's hypotheses for the window just decoded: (the heard one's score, the others)."""
        results = getattr(beam.local, "results", None) if beam is not None else None
        tokenizer = getattr(self._model, "hf_tokenizer", None)
        if not results or tokenizer is None:
            return None, ()
        try:
            result = results[0]
            hyps = [" ".join(tokenizer.decode(list(ids), skip_special_tokens=True).split())
                    for ids in result.sequences_ids]
            # CTranslate2's score is the log-probability over length ** length_penalty (1 here):
            # times the length, it's the whole hypothesis's, so exp(other - heard) is how likely
            # the other reading is next to the heard one.
            scores = [float(s) * max(1, len(ids)) for s, ids in zip(result.scores, result.sequences_ids)]
        except Exception:  # noqa: BLE001 - the hypotheses are a bonus; the transcript stands
            log.debug("No hypotheses from the beam", exc_info=True)
            return None, ()
        if not hyps or hyps[0] != text:
            return None, ()          # not the decode the text came from (a fallback ran after it)
        return scores[0], tuple((fix_names(h), s) for h, s in zip(hyps[1:], scores[1:]))

    def _guarded(self, audio, **kinds) -> Heard:
        audio = to_float32(audio)
        if audio.size == 0:
            return Heard("")
        self.load()
        try:
            return self._run(audio, **kinds)
        except Exception as e:
            if self.device != "cuda":
                raise
            self._fall_back_to_cpu(e)
            return self._run(audio, **kinds)

    def transcribe(self, audio, *, context: str | None = None) -> str:
        """16 kHz mono audio -> text. Empty audio gives an empty string. `context`: what Red just said
        (see CONTEXT_WORDS)."""
        return self._guarded(audio, context=context).text

    def hear(self, audio, *, words: bool = WORD_PROBABILITIES, context: str | None = None) -> Heard:
        """16 kHz mono audio -> the text and how sure Whisper is of it: the beam's other readings
        (free) and, with `words`, each word's probability (+120 ms a sentence for small.en on 4 CPU
        threads, +9 ms for turbo on the GPU). red/unsure.py asks about a word it isn't sure of
        instead of answering the wrong sentence. `context`: what Red just said, heard as the text
        before the clip (never read back: see reads_back)."""
        return self._guarded(audio, hypotheses=True, words=words, context=context)
