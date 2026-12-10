"""Let go of everything before Windows shuts down or restarts (docs/archive/plan-v1.md A2h step 1).

2026-11-15 03:24: Milo ran `shutdown /s /t 0` while it held the GPU (the model and Whisper's CUDA), and
Windows crashed during the shutdown (bugcheck 0x3B). An app can't bugcheck Windows by itself, but there
is no reason for CUDA work to be under way while the drivers unload. So:

- "Shut down now" asks Windows for the shutdown GRACE_SECONDS from now instead of at once. The voice says
  "Shutting down now." and, after it (the tool's finish_later), Perch lets go: the model is unloaded,
  Whisper's GPU memory given back, and Perch quits the normal way (Ollama's Job Object and SearXNG stop with
  it, and red.pid goes, so the watchdog doesn't start it again). Windows' own timer still runs, so the PC
  shuts down even if letting go hangs, and "cancel the shutdown" still works for those seconds.
- A shutdown or restart set for later also arms a timer here that lets go LEAD_SECONDS before Windows'
  time. "Cancel the shutdown" disarms it. A Perch restarted in between loses the timer and Windows shuts
  down as before (no worse than today).

`let_go` is set by the voice loop (VoiceApp.let_go). Without it (typed mode, tests), nothing is released
and the shutdown happens as it always did.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable

log = logging.getLogger(__name__)

GRACE_SECONDS = 10     # "now": Windows shuts down this long after the request; Perch lets go meanwhile
LEAD_SECONDS = 30      # a shutdown set for later: Perch lets go this long before it

let_go: Callable[[], None] | None = None
_timer: threading.Timer | None = None
_lock = threading.Lock()


def release(reason: str) -> None:
    """Let go now (once per call), never raising: the shutdown must go ahead whatever happens here."""
    hook = let_go
    if hook is None:
        return
    start = time.perf_counter()
    try:
        hook()
        log.info("Let go of the GPU and Perch's servers before the %s (%.1f s)", reason,
                 time.perf_counter() - start)
    except Exception:  # noqa: BLE001
        log.exception("Couldn't let go of everything before the %s", reason)


def delay_for(minutes: int) -> int:
    """The seconds Windows is asked to wait: a "now" gets the grace, so Perch can let go first."""
    return minutes * 60 if minutes > 0 or let_go is None else GRACE_SECONDS


def arm(seconds: float, reason: str) -> None:
    """A shutdown or restart in `seconds`: let go LEAD_SECONDS before it. Replaces any earlier one."""
    global _timer
    disarm()
    if let_go is None:
        return
    timer = threading.Timer(max(0.0, seconds - LEAD_SECONDS), release, args=(reason,))
    timer.daemon = True
    with _lock:
        _timer = timer
    timer.start()


def disarm() -> bool:
    """The shutdown was cancelled (or replaced). True if a timer was waiting."""
    global _timer
    with _lock:
        timer, _timer = _timer, None
    if timer is None:
        return False
    timer.cancel()
    return True


def armed() -> bool:
    with _lock:
        return _timer is not None and _timer.is_alive()
