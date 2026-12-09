"""Running Whisper: the CUDA libraries, the short-window patch, loading the model."""

from __future__ import annotations

import contextlib
import threading
from pathlib import Path
from .stt_text import _Hypotheses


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
