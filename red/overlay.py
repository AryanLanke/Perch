"""What Perch shows on screen while it works.

The looks, picked with RED_OVERLAY:

- "companion" (the default): a character peeking over the bottom edge of the
  screen (red/avatar). Without its pictures, the glow below is shown instead.
- "glow": an animated glow in Perch's colours along all four
  edges of the screen, like a phone assistant. It appears when Perch starts
  listening, changes colour and speed while Perch thinks, asks or speaks, and
  fades away when Perch is done. It never covers the middle of the screen.
- "card": a small frameless card in the bottom-right corner with the state
  and the text.

Both stay on top, never take keyboard focus, and let mouse clicks through.

Qt must own the main thread, so `run_with_overlay()` starts Qt on the
calling (main) thread and runs your worker in a background thread. The
worker updates the window with `overlay.set_state()`, which is safe to call
from any thread: it emits a Qt signal that is delivered on the Qt thread.

If PySide6 can't be imported or Qt can't start, Perch falls back to Windows
notifications for the states that matter (confirm, speaking, error).

Try it: python -m red.overlay
"""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import threading
import time
from typing import Callable

from .overlay_base import (  # noqa: F401 - still read from here by the tests and other modules
    HIDE_AFTER_IDLE_SECONDS, LABELS, MAX_TEXT, Overlay, STATES, Worker, _check_state, _clean
)
from .overlay_card import (  # noqa: F401 - still read from here by the tests and other modules
    COLORS, MARGIN, QtOverlay, WIDTH, _window_class
)
from .overlay_glow import (  # noqa: F401 - still read from here by the tests and other modules
    GLOW_DEPTH, GLOW_FADE_IN, GLOW_FADE_OUT, GLOW_FPS, GLOW_LAYERS, GLOW_PALETTES, GLOW_PULSE, GLOW_SOFTNESS,
    GLOW_SPEED, GlowOverlay, _glow_class, edge_falloff, edge_strips, glow_alpha, glow_mask, step_toward
)
from .overlay_simple import (  # noqa: F401 - still read from here by the tests and other modules
    NOTIFY_STATES, NotificationOverlay, NullOverlay, _TOAST_SCRIPT, show_notification, toast_command
)


log = logging.getLogger(__name__)


# --------------------------------------------------------------------------
# Running a worker with the overlay
# --------------------------------------------------------------------------

def _run_worker(worker: Worker, overlay: Overlay) -> int:
    try:
        worker(overlay)
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as e:  # noqa: BLE001 - report, never crash the UI thread
        log.exception("Worker failed")
        try:
            overlay.set_state("error", f"Perch stopped: {e}")
        except Exception:  # noqa: BLE001
            pass
        return 1


def _start_qt(hide_after: float, style: str = "card", settings=None):
    """Return (app, overlay), or raise if Qt can't be used."""
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication
    from .app_icon import set_application_icon

    app = QApplication.instance() or QApplication([sys.argv[0] if sys.argv else "red"])
    set_application_icon(app)
    if QGuiApplication.primaryScreen() is None:
        raise RuntimeError("no screen")
    app.setQuitOnLastWindowClosed(False)
    if style == "companion":
        try:
            from .avatar.window import companion_overlay
            return app, companion_overlay(settings)
        except Exception as e:  # noqa: BLE001 - no pictures yet, or no settings: the glow instead
            log.warning("Companion unavailable (%s); showing the glow instead", e)
            style = "glow"
    return app, (GlowOverlay() if style == "glow" else QtOverlay(hide_after))


def run_with_overlay(worker: Worker, *, hide_after: float = HIDE_AFTER_IDLE_SECONDS,
                     fallback: Callable[[], Overlay] = NotificationOverlay,
                     style: str = "card", settings=None) -> int:
    """Run Qt on this (main) thread and `worker(overlay)` on a background thread.

    `style` is "companion" (the character peeking over the screen edge, from
    `settings`; the glow if it can't load), "glow" (screen edges), "card"
    (corner card), "notify" (Windows notifications only) or "off" (nothing).
    Returns 0 when the worker finishes, 1 if it raised, and 130 on Ctrl+C.
    If Qt isn't available, runs the worker here with `fallback()` instead.
    """
    if style == "off":
        return _run_worker(worker, NullOverlay())
    if style == "notify":
        return _run_worker(worker, fallback())
    try:
        app, overlay = _start_qt(hide_after, style, settings)
    except Exception as e:  # noqa: BLE001 - ImportError, missing DLLs, no screen
        log.warning("Overlay unavailable (%s); using Windows notifications instead", e)
        return _run_worker(worker, fallback())

    from PySide6.QtCore import Qt, QTimer

    window = overlay.window
    window.finished.connect(app.quit, Qt.ConnectionType.QueuedConnection)
    result: list[int] = []

    def target() -> None:
        result.append(_run_worker(worker, overlay))
        try:
            window.finished.emit()
        except RuntimeError:
            pass

    # Qt's event loop blocks Python's Ctrl+C handling; a timer lets it run.
    on_main = threading.current_thread() is threading.main_thread()
    previous = signal.signal(signal.SIGINT, lambda *_: app.quit()) if on_main else None
    tick = QTimer()
    tick.timeout.connect(lambda: None)
    tick.start(250)

    thread = threading.Thread(target=target, name="red-worker", daemon=True)
    QTimer.singleShot(0, thread.start)
    try:
        app.exec()
    finally:
        tick.stop()
        overlay.close()
        if on_main:
            signal.signal(signal.SIGINT, previous)
    thread.join(timeout=1.0)
    return result[0] if result else 130


# --------------------------------------------------------------------------
# Demo
# --------------------------------------------------------------------------

DEMO = (
    ("listening", ""),
    ("thinking", "open Downloads"),
    ("confirm", "Shut down in 2 hours (at 11:40 PM)? Say yes or no."),
    ("speaking", "Opening Downloads."),
    ("speaking", "2 of 3 repos need attention: red is ahead by 2, notes has "
                 "uncommitted changes.\nred: main, 2 to push\nnotes: main, 3 changed files"),
    ("error", "I couldn't reach the local model."),
    ("idle", ""),
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m red.overlay",
                                     description="Show every overlay state, then exit.")
    parser.add_argument("--seconds", type=float, default=1.5, help="time per state")
    parser.add_argument("--fallback", action="store_true",
                        help="show the Windows notification fallback instead")
    parser.add_argument("--style", choices=("glow", "card"), default="glow",
                        help="the screen-edge glow (default) or the corner card")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    def demo(overlay: Overlay) -> None:
        for state, text in DEMO:
            print(f"[{state}] {text}".rstrip(), flush=True)
            overlay.set_state(state, text)
            time.sleep(args.seconds)
        time.sleep(HIDE_AFTER_IDLE_SECONDS + 0.5)   # watch it hide itself

    if args.fallback:
        return _run_worker(demo, NotificationOverlay())
    return run_with_overlay(demo, style=args.style)


if __name__ == "__main__":
    sys.exit(main())
