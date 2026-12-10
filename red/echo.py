"""Perch's own voice kept out of the wake check while it talks (A2e2, docs/archive/plan-v1.md A2e step 5).

While Perch speaks, the wake word still listens, so "Hey Perch" can cut in. But the microphone also hears
Milo's own reply through the speakers (red.log, 2026-11-15: the wake check transcribed Asha's lines,
"songwriters feel so close to the", at peak 0.05-0.07, as loud as the user). Each of those clips cost a
Whisper run, and a companion's name in a reply could make Perch interrupt itself.

`PlaybackTap` wraps the speaker's player (like the companion's mouth meter) and keeps the loudness of
everything played, 32 ms at a time, with the time it played. `EchoCheck` compares a wake clip's
loudness with what was playing then, at the best delay (the sound card and the room, 0-400 ms): when
the microphone only follows Perch's voice (the shapes match, and little is left once Perch's part is taken
out), the clip is Perch's own voice and never goes to Whisper. A user talking over Perch adds sound Perch's
playback can't explain, so it still gets through. The text check after Whisper (red/conversation.py
is_echo) stays for anything that gets past this.
"""

from __future__ import annotations

import dataclasses
import logging
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable

import numpy as np

log = logging.getLogger(__name__)

STEP_SECONDS = 0.032          # one wake-word VAD chunk (512 samples at 16 kHz)
KEEP_SECONDS = 60.0           # how much playback history is kept
MAX_DELAY_SECONDS = 0.4       # the sound card's output and input buffers, and the room
EARLY_SECONDS = 0.1           # ... and the clock's jitter the other way (the mic read a frame late)
LAG_STEP = 0.008              # one 32 ms step off the true delay already loses a third of the match
LOUD = 0.3                    # the clip's loud moments: above this share of its loudest
QUIET = 0.1                   # Perch counts as sounding above this share of its loudest in the clip
# Tuned in software with scripts/echo_check.py (Kokoro through a simulated room, the user's own "Hey
# Perch" takes over it); every decision is logged so the user's real echo can retune them.
MATCH = 0.9                   # the clip's loudness follows Perch's this closely (correlation) ...
LEFT_OVER = 0.06              # ... and at most this share of its energy is more than Perch's echo
PLAYING_SHARE = 0.9           # Perch was sounding in at least this share of the clip's loud moments
# The echo itself is learned from clips that are surely only Perch: its delay and its gain (how loud Perch's
# voice comes back: the speaker's volume and the room) stay put on one PC. A clip fitted on its own can
# fold a user who talks over Perch into Perch's gain (match 0.86, left over 0.06 on a real "Hey Perch");
# against the learned gain, their voice is sound Perch's playback doesn't explain.
SURE_MATCH, SURE_LEFT_OVER, SURE_PLAYING = 0.9, 0.05, 0.9    # surely only Perch: learned from, and
LEARN_FROM = 3                # until this many, the only clips skipped
LEARNED = 20                  # the last this many are kept (the volume changes)
DELAY_WINDOW = 0.048          # once learned, the delay is searched this close to it


def envelope(audio: np.ndarray, samplerate: int, step: float = STEP_SECONDS) -> np.ndarray:
    """Loudness (RMS) of `audio` per `step` seconds."""
    audio = np.asarray(audio, dtype=np.float32).ravel()
    hop = max(1, int(round(samplerate * step)))
    n = audio.size // hop
    if n == 0:
        return np.zeros(0, np.float32)
    return np.sqrt(np.mean(audio[: n * hop].reshape(n, hop) ** 2, axis=1)).astype(np.float32)


class PlaybackTap:
    """Wraps Perch's audio player (red/tts.Player): plays as before, and remembers what was played when."""

    def __init__(self, inner, clock: Callable[[], float] = time.monotonic):
        self.inner = inner
        self._clock = clock
        self._lock = threading.Lock()
        self._parts: deque[list] = deque()     # [start, levels, end]: end is cut short by stop()

    def play(self, audio, samplerate: int) -> None:
        levels = envelope(audio, samplerate)
        now = self._clock()
        with self._lock:
            self._parts.append([now, levels, now + levels.size * STEP_SECONDS])
            while self._parts and self._parts[0][2] < now - KEEP_SECONDS:
                self._parts.popleft()
        self.inner.play(audio, samplerate)

    def wait(self) -> None:
        self.inner.wait()

    def stop(self) -> None:
        now = self._clock()
        with self._lock:
            for part in self._parts:
                part[2] = min(part[2], now)
        self.inner.stop()

    def now(self) -> float:
        return self._clock()

    def levels(self, start: float, end: float, n: int | None = None) -> np.ndarray:
        """What was playing from `start` to `end`, `n` levels (one per step by default) at even times,
        interpolated (0 where nothing played)."""
        if n is None:
            n = max(0, int(round((end - start) / STEP_SECONDS)))
        out = np.zeros(n, np.float32)
        if n == 0:
            return out
        times = start + (np.arange(n) + 0.5) * ((end - start) / n)
        with self._lock:
            parts = list(self._parts)
        for begin, levels, stop in parts:
            if stop <= start or begin >= end or levels.size == 0:
                continue
            centers = begin + (np.arange(levels.size) + 0.5) * STEP_SECONDS
            got = np.interp(times, centers, levels, left=0.0, right=0.0).astype(np.float32)
            got[(times < begin) | (times >= stop)] = 0.0
            np.maximum(out, got, out=out)
        return out


def tap_speaker(speaker, clock: Callable[[], float] = time.monotonic) -> PlaybackTap | None:
    """Put a PlaybackTap between a Speaker and its player (and its Piper fallback's). None: no player."""
    player = getattr(speaker, "player", None)
    if player is None:
        return None
    if isinstance(player, PlaybackTap):
        return player
    tap = PlaybackTap(player, clock)
    speaker.player = tap
    fallback = getattr(speaker, "fallback", None)
    if fallback is not None and getattr(fallback, "player", None) is player:
        fallback.player = tap
    return tap


@dataclass(frozen=True)
class Verdict:
    own: bool
    match: float          # correlation of the clip's loudness with Perch's, at the best delay
    left_over: float      # share of the clip's energy Perch's voice doesn't explain
    playing: float        # share of the clip's loud moments in which Perch was sounding
    delay: float          # seconds

    def __str__(self) -> str:
        return (f"match {self.match:.2f}, left over {self.left_over:.2f}, Perch playing {self.playing:.0%}, "
                f"delay {self.delay * 1000:.0f} ms")


NOT_PLAYING = Verdict(False, 0.0, 1.0, 0.0, 0.0)


class EchoCheck:
    """Is a wake clip only Perch's own voice? `check(chunks, end)`: the clip's 512-sample chunks and when the
    last one arrived, on the tap's clock (calling the check itself uses now)."""

    def __init__(self, tap: PlaybackTap, *, match: float = MATCH, left_over: float = LEFT_OVER,
                 playing_share: float = PLAYING_SHARE, max_delay: float = MAX_DELAY_SECONDS):
        self.tap = tap
        self.match, self.left_over, self.playing_share, self.max_delay = match, left_over, playing_share, max_delay
        self._delays: deque[float] = deque(maxlen=LEARNED)
        self._gains: deque[float] = deque(maxlen=LEARNED)

    @property
    def learned(self) -> tuple[float, float] | None:
        """(delay s, gain) of Perch's echo on this PC, once LEARN_FROM sure clips were heard."""
        if len(self._delays) < LEARN_FROM:
            return None
        return float(np.median(self._delays)), float(np.median(self._gains))

    def __call__(self, chunks, ago: float = 0.0) -> Verdict:
        """A clip heard just now, or whose last chunk arrived `ago` seconds before now."""
        return self.check(chunks, self.tap.now() - ago)

    def check(self, chunks, end: float) -> Verdict:
        mic = np.array([float(np.sqrt(np.mean(np.square(c, dtype=np.float64)))) for c in chunks], np.float64)
        if mic.size < 4 or mic.std() == 0:
            return NOT_PLAYING
        span = mic.size * STEP_SECONDS
        loud = mic > LOUD * mic.max()
        learned = self.learned
        if learned is None:
            lag, last = -EARLY_SECONDS, self.max_delay
        else:
            lag, last = learned[0] - DELAY_WINDOW, learned[0] + DELAY_WINDOW
        best, best_f, best_gain = NOT_PLAYING, None, 0.0
        while lag <= last + 1e-9:
            # The microphone hears what played `lag` seconds before.
            f = self.tap.levels(end - span - lag, end - lag, mic.size).astype(np.float64)
            if f.max() > 0 and f.std() > 0:
                r = float(np.corrcoef(mic, f)[0, 1])
                if r > best.match:
                    sounding = float(np.mean(f[loud] > QUIET * f.max()))
                    best = Verdict(False, r, 1.0, sounding, lag)
                    best_f, best_gain = f, float(np.dot(mic, f) / np.dot(f, f))
            lag += LAG_STEP
        if best_f is None:
            return NOT_PLAYING

        def left_over(gain: float) -> float:
            rest = np.clip(mic - gain * best_f, 0, None)
            return float(np.sum(rest ** 2) / np.sum(mic ** 2))

        fitted = left_over(best_gain)
        sure = best.match >= SURE_MATCH and fitted <= SURE_LEFT_OVER and best.playing >= SURE_PLAYING
        if learned is None:
            verdict = dataclasses.replace(best, own=sure, left_over=fitted)
        else:
            # Against the learned gain, or the clip's own when Perch came back quieter (the volume went
            # down: the learned one would hide a voice). Louder (volume up) only skips less until relearned.
            left = left_over(min(learned[1], best_gain) if best_gain > 0 else learned[1])
            own = best.match >= self.match and left <= self.left_over and best.playing >= self.playing_share
            verdict = dataclasses.replace(best, own=own, left_over=left)
        if sure:
            self._delays.append(best.delay)
            self._gains.append(best_gain)
        return verdict
