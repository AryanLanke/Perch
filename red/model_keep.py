"""Keeping the model warm, reminders going off, and the unload rules' ticker."""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable
from .config import Settings
from .voice_common import since_start


log = logging.getLogger("red")


# Ollama unloads an idle model after keep_alive (5 minutes by default), and
# loading it again takes 10 seconds or more. While Perch runs in voice mode it
# asks Ollama to keep the model loaded a little more often than that.
KEEP_WARM_SECONDS = 240.0


RESUME_CHECK_SECONDS = 15.0


def attach_reminders(on_due: Callable[[str], None]):
    """Send due reminders to `on_due`. Returns the scheduler, or None without red.scheduler."""
    try:
        from .scheduler import default_scheduler
    except ImportError:
        return None
    try:
        scheduler = default_scheduler()
        scheduler.on_due = on_due
    except Exception:  # noqa: BLE001 - reminders are optional; Perch still works
        log.exception("Couldn't start reminders")
        return None
    return scheduler


def _print_reminder(text: str) -> None:
    print(f"\n  Perch (reminder): {text}\n> ", end="", flush=True)


def _keep_alive_is_zero(keep_alive: str) -> bool:
    """RED_LLM_KEEP_ALIVE=0 means "unload right away", so don't keep the model warm."""
    return keep_alive.strip().lower() in {"0", "0s", "0m", "0h"}


def keep_model_warm(llm, stop: threading.Event, every: float = KEEP_WARM_SECONDS,
                    prime: Callable[[], object] | None = None,
                    wanted: Callable[[], bool] | None = None):
    """Load the model now, then keep it loaded until `stop` is set.

    `prime`, if given, runs once after the first load: routing a throwaway
    command makes the model read Perch's long tool list now, so the first real
    command doesn't pay for it. `wanted()` False (red/light.py gave the model's
    memory back) skips the ping until it's True again. Returns the background
    thread, or None when the client can't do this (your own OpenAI-compatible
    server manages its own models). If Perch crashes, Ollama still unloads the
    model after keep_alive.
    """
    warm = getattr(llm, "warm", None)
    if warm is None:
        return None

    def loop() -> None:
        primed = prime is None
        while True:
            try:
                if wanted is None or wanted():
                    warm()
                if not primed:
                    primed = True
                    prime()
                    log.info("Startup: the model is loaded and warm, %.1f s after Perch started",
                             since_start())
            except Exception as e:  # noqa: BLE001 - a slow first command is the only cost
                log.warning("Couldn't load the model ahead of time: %s", e)
            # Wait by the wall clock, in short steps: after the laptop sleeps, Ollama has
            # unloaded the model (its keep_alive ran out) while a plain wait(every) could
            # still have minutes to go. On 2026-11-13 the first "You're crazy!" after a
            # sleep spent 23 s loading. Now the model is back within RESUME_CHECK seconds.
            due = time.time() + every
            while time.time() < due:
                if stop.wait(min(RESUME_CHECK_SECONDS, every)):
                    return
            if time.time() - due > RESUME_CHECK_SECONDS * 2:
                log.info("Woke up after %.0f s away: loading the model again", time.time() - due)

    thread = threading.Thread(target=loop, name="red-keep-warm", daemon=True)
    thread.start()
    return thread


def _model_hold(settings: Settings, llm, light):
    """The unload rules (red/light.py ModelHold) for Perch's own Ollama, ticked on `light`'s thread."""
    if light is None or not hasattr(llm, "unload"):
        return None
    try:
        from .light import make_hold
        hold = make_hold(settings, llm, getattr(light, "runner_trim", None))
    except Exception:  # noqa: BLE001 - Perch still works; the model just stays loaded
        log.exception("Couldn't set up the unload rules")
        return None
    light.hold = hold
    return hold
