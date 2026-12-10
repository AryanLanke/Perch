"""Learning the user's own mid-sentence pauses (A2g, docs/archive/plan-v1.md A2g step 3).

People pause in the middle of a thought ("I don't know what solution there can be for it, ... but
then"). Perch waits a fixed quiet spell before deciding a sentence is finished, and a fixed spell is
wrong for everyone: too short for a slow thinker, too long for a quick one. So Perch keeps the lengths
of the user's own mid-sentence pauses (numbers only, on this PC, in RED_HOME\\cache\\pauses.json, never
audio) and waits a little longer than their typical pause before cutting in.

A mid-sentence pause is measured by red/audio.py record_command: a quiet spell that the user talks
through (they paused, then carried on), never the final pause that ends a command. Until there are
enough samples the wait is the settings default (RED_UNFINISHED_WAIT); after that it is the median
pause plus half a second, kept between 2 and 3 seconds so it never races a quick talker or drags.
"""

from __future__ import annotations

import json
import logging
import statistics
import time
from pathlib import Path
from typing import Callable

log = logging.getLogger(__name__)

RECENT = 10                 # pauses looked at
MIN_SAMPLES = 5             # learn the wait only once this many pauses are kept
MIN_WAIT = 2.0              # seconds: never cut in sooner than this on an unfinished sentence
MAX_WAIT = 3.0              # seconds: never wait longer than this
EXTRA = 0.5                 # wait this much longer than the user's typical pause
MIN_PAUSE = 0.2             # a dip shorter than this isn't a real pause (a breath between words)


class Pauses:
    def __init__(self, path: Path | None, clock: Callable[[], float] = time.time,
                 enabled: bool = True):
        self.path = Path(path) if path else None
        self._clock = clock
        self.enabled = enabled
        self.pauses: list[float] = []
        self._load()

    def _load(self) -> None:
        if self.path is None:
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.pauses = [float(p) for p in data.get("pauses", [])][-RECENT:]
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def _save(self) -> None:
        if self.path is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"pauses": [round(p, 3) for p in self.pauses]}),
                                 encoding="utf-8")
        except OSError:
            log.debug("Couldn't keep the pause lengths", exc_info=True)

    def learn(self, seconds: float) -> None:
        """A mid-sentence pause was measured: keep its length (numbers only)."""
        if not self.enabled or seconds < MIN_PAUSE:
            return
        self.pauses = (self.pauses + [float(seconds)])[-RECENT:]
        self._save()

    @property
    def wait(self) -> float | None:
        """The learned quiet spell for an unfinished sentence, or None until there are enough samples
        (the caller falls back to RED_UNFINISHED_WAIT)."""
        if not self.enabled or len(self.pauses) < MIN_SAMPLES:
            return None
        return min(MAX_WAIT, max(MIN_WAIT, statistics.median(self.pauses) + EXTRA))