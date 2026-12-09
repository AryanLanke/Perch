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
import threading
from pathlib import Path
from typing import Callable

import numpy as np

from red.audio import SAMPLE_RATE, to_float32
from red.unsure import Heard, Word

from .stt_models import (  # noqa: F401 - still read from here by the tests and other modules
    COMPUTE_TYPE, CPU_FALLBACK, DEFAULT_BEAM, DEVICE_CHOICES, FULL_WINDOW_MODELS, GPU_COMPUTE_TYPE, WHISPER_MODELS,
    WORDS_MAX_SECONDS, WORD_PROBABILITIES
)
from .stt_text import (  # noqa: F401 - still read from here by the tests and other modules
    BASE_VOCABULARY, CONTEXT_WORDS, HYPOTHESES, MAX_VOCABULARY_CHARS, READ_BACK_RUN, _COPILOT, _Hypotheses, _WORD,
    command_vocabulary, context_prompt, default_beam, fix_names, hear_first_model, read_vocabulary, reads_back
)
from .stt_runtime import (  # noqa: F401 - still read from here by the tests and other modules
    FULL_WINDOW_FRAMES, MAX_SHORT_WINDOW_SECONDS, MIN_WINDOW_SECONDS, WINDOW_MARGIN_SECONDS, WINDOW_STEP_SECONDS,
    _faster_whisper_model, _wanting, _window, _window_lock, _window_patched, add_nvidia_dll_dirs, cuda_available,
    encoder_frames, install_window_patch, looks_looped, short_window
)


log = logging.getLogger(__name__)

# (model folder, device, compute type) -> an object with faster-whisper's transcribe()
ModelFactory = Callable[[str, str, str], object]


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