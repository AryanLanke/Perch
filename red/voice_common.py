"""Small things the voice loop's modules share: the start clock, Timing, and two sentence checks."""

from __future__ import annotations

import logging
import time
from typing import Callable

from .config import Settings

log = logging.getLogger("red")

# Lines of the conversation the router sees, to understand "that series".
CONTEXT_LINES = 4


def since_start() -> float:
    return time.perf_counter() - STARTED


STARTED = time.perf_counter()      # for the "Startup:" lines in red.log (docs/archive/plan-v1.md task 2.3)


class Timing:
    """How long each step of one command took, for red.log (task: make Perch faster).

    "After you stopped" counts from the end of your speech: the pause Perch
    waited (and the pause check, if one ran) is taken off the recording time.
    """

    def __init__(self, settings: Settings, clock: Callable[[], float] = time.perf_counter):
        self._settings, self._clock = settings, clock
        self.start = self._last = clock()
        self.speech_end = self.start
        self.pause = 0.0
        self.text_ready: float | None = None      # seconds after you stopped that the text was ready
        self.steps: list[tuple[str, float]] = []
        self.done_at: dict[str, float] = {}

    def recorded(self, quick: bool, check_seconds: float = 0.0, stats: dict | None = None) -> None:
        """The recording ended. `stats` (from record_command) has the pause it really waited."""
        now = self._clock()
        s = self._settings
        self.pause = (s.quick_end_silence_seconds + check_seconds) if quick else s.end_silence_seconds
        if stats and stats.get("quiet"):
            self.pause = stats["quiet"]
        self.text_ready = stats.get("ready") if stats else None
        self.speech_end = max(self.start, now - self.pause)
        self.steps.append(("listen", now - self.start))
        self._last = now

    def mark(self, step: str) -> None:
        now = self._clock()
        self.steps.append((step, now - self._last))
        self.done_at[step] = now - self.speech_end
        self._last = now

    def first_word(self, at: float | None = None) -> None:
        """When Perch started speaking (a streamed answer's first sentence, or the reply)."""
        at = self._clock() if at is None else at
        self.done_at["first word"] = at - self.speech_end

    def summary(self, text: str, tool: str) -> str:
        steps = ", ".join(f"{name} {secs:.2f} s" for name, secs in self.steps)
        done = self.done_at.get("act", self.done_at.get("chat"))
        tail = f"; done {done:.2f} s after you stopped" if done is not None else ""
        first = self.done_at.get("first word")
        tail += f", first word at {first:.2f} s" if first is not None else ""
        spoken = self.done_at.get("speak")
        tail += f", reply spoken by {spoken:.2f} s" if spoken is not None else ""
        ready = f", text ready {self.text_ready:.2f} s after you stopped" if self.text_ready is not None else ""
        return f"Timing {text[:60]!r} -> {tool}: {steps} (pause waited {self.pause:.2f} s{ready}){tail}"

    def log(self, text: str, tool: str) -> None:
        log.info(self.summary(text, tool))


def talk_only(text: str, last_tool: str | None, settings: Settings) -> bool:
    """True when `text` is plain talk that can skip the router (red/gate.py).

    Not right after a tool: "Blink Crazy by Lisa" after "which song?" or a spelled
    name after "call me ..." are answers to it, and only the router knows that.
    """
    if not getattr(settings, "chat_first", False) or last_tool not in (None, "none"):
        return False
    from .gate import needs_router
    return not needs_router(text)


def asks_back(reply: str) -> bool:
    """True when Perch's reply asks the user something, so Perch should listen for the answer."""
    return reply.rstrip().rstrip("\"'”’)").endswith("?")
