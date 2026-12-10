"""Telling the user when their microphone is too quiet (A2e2, docs/archive/plan-v1.md A2e step 7).

On this PC the user's words reach Perch at a peak of about 0.05-0.09 (red.log), and the wake check's
VAD skips speech it finds too faint (505 skips in three days, a third of them at 0.04-0.08, where the
user's own quiet words are). A gain in front of Whisper doesn't help (scripts/hearing_gain.py: within a
sentence either way on large-v3-turbo and small.en), so the fix is the microphone's own level in
Windows, and Perch says so: once a week at most, after a reply, when the user's last commands were quiet.

Only numbers are kept (the peak of each command, in RED_HOME\\cache\\mic-level.json), never audio.
"""

from __future__ import annotations

import json
import logging
import statistics
import time
from pathlib import Path
from typing import Callable

import numpy as np

from red.audio import to_float32

log = logging.getLogger(__name__)

QUIET_PEAK = 0.1            # the median peak of the user's commands under this: too quiet
RECENT = 10                 # commands looked at
TELL_EVERY = 7 * 24 * 3600  # seconds between two tellings
ADVICE = ("By the way, your microphone is set quite low, so I miss some words. Turning up its input "
          "level in Windows sound settings would help me hear you.")


def peak(audio) -> float:
    """How loud a command was: its loudest samples, ignoring a click or two."""
    audio = np.abs(to_float32(audio)).ravel()
    return float(np.percentile(audio, 99.9)) if audio.size else 0.0


class MicLevel:
    def __init__(self, path: Path | None, clock: Callable[[], float] = time.time):
        self.path = Path(path) if path else None
        self._clock = clock
        self.peaks: list[float] = []
        self.told = 0.0
        self._load()

    def _load(self) -> None:
        if self.path is None:
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.peaks = [float(p) for p in data.get("peaks", [])][-RECENT:]
            self.told = float(data.get("told", 0.0))
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def _save(self) -> None:
        if self.path is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"peaks": [round(p, 4) for p in self.peaks], "told": self.told}),
                                 encoding="utf-8")
        except OSError:
            log.debug("Couldn't keep the microphone level", exc_info=True)

    def heard(self, audio) -> None:
        """A command was recorded: keep how loud it was."""
        try:
            level = peak(audio)
        except (TypeError, ValueError):
            return                              # not audio samples: nothing to measure
        if level <= 0:
            return
        self.peaks = (self.peaks + [level])[-RECENT:]
        self._save()

    @property
    def level(self) -> float | None:
        return statistics.median(self.peaks) if len(self.peaks) >= RECENT else None

    def advice(self) -> str | None:
        """The line to say when the microphone has been too quiet, at most once every TELL_EVERY."""
        level = self.level
        if level is None or level >= QUIET_PEAK or self._clock() - self.told < TELL_EVERY:
            return None
        self.told = self._clock()
        self._save()
        log.info("The microphone is quiet: the last %d commands peaked at %.3f (median)", RECENT, level)
        return ADVICE
