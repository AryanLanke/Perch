"""The overlay interface: the states, the check, the text cleaning."""

from __future__ import annotations

from typing import Callable


LABELS = {
    "idle": "Ready",
    "listening": "Listening",
    "thinking": "Thinking",
    "confirm": "Confirm",
    "speaking": "Perch",
    "error": "Problem",
}


HIDE_AFTER_IDLE_SECONDS = 3.0


STATES = ("idle", "listening", "thinking", "confirm", "speaking", "error")


MAX_TEXT = 600         # characters; longer text is cut with an ellipsis


Worker = Callable[["Overlay"], None]


def _check_state(state: str) -> None:
    if state not in STATES:
        raise ValueError(f"Unknown overlay state {state!r}; use one of {STATES}")


def _clean(text: object) -> str:
    text = "" if text is None else str(text).strip()
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT - 1].rstrip() + "…"
    return text


class Overlay:
    """What a worker sees. `set_state` is safe to call from any thread."""

    def set_state(self, state: str, text: str = "") -> None:
        raise NotImplementedError
