"""What the companion shows of the conversation: state, bubbles, the mic."""

from __future__ import annotations

import logging
from . import emotion_from_text
from .tuning import BUBBLE_HOLD, BUBBLE_TEXT, EMOTION_HOLD, FAST, GREETING_SECONDS, HEARD_TEXT, NEW_REPLY_GAP, NOTICE_SECONDS, SAID_SPEED, TYPE_SPEED


log = logging.getLogger(__name__)


class TalkMixin:
    """What the companion shows of the conversation: state, bubbles, the mic."""

    # --- states from Perch ---------------------------------------------------

    def _apply(self, state: str, text: str) -> None:
        now = self.clock()
        previous = self.look.state
        if state != "idle":
            self.last_activity = now
            self.cancel_idle()
            if self.out_of_sight():
                self.come_out()                      # hidden or tucked ("Hey Perch"): it slides out and waves
        if previous == "sleeping" and state != "idle":
            self.until["notice"] = now + NOTICE_SECONDS
        if state == "listening" and previous in ("idle", "sleeping"):
            self.until["notice"] = now + NOTICE_SECONDS
        if state == "speaking":
            feeling = emotion_from_text(text)
            if feeling == "greeting":
                self.until["greeting"] = now + GREETING_SECONDS
                feeling = "happy"
            if feeling:
                self.turn_emotion = feeling
            # The words appear with the voice (the `said` events), never before it. This state comes
            # before the audio starts, so the text only waits here as a fallback for a speaker that
            # sends no `said`: tick() shows it once the voice is really sounding.
            if not self.said_this_turn:
                self.pending_text = self._first_line(text)
        elif state in ("error", "confirm") and text:
            self._bubble(text, now)
        elif state in ("listening", "thinking"):
            if state == "listening":
                self.turn_emotion = None
                self.heard_until = now           # the user talks again: their last line goes too
            self._next_reply()
            self.bubble_until = now          # the last reply goes once you talk again
        if state == "idle":
            self.bubble_until = now + BUBBLE_HOLD
            if self.heard_until == float("inf"):
                self.heard_until = now + BUBBLE_HOLD
            if self.turn_emotion:
                self.until["emotion"] = now + EMOTION_HOLD
        self.look.state = state
        self.look.since = now
        self._speed(FAST)
        self.tick()

    @staticmethod
    def _first_line(text: str) -> str:
        first = (text or "").strip().splitlines()[0] if (text or "").strip() else ""
        if len(first) > BUBBLE_TEXT:
            first = first[:BUBBLE_TEXT - 1].rstrip() + "…"
        return first

    def _bubble(self, text: str, now: float) -> None:
        """Show a whole line at once (a question or a problem, and the fallback for a reply)."""
        first = self._first_line(text)
        if first != self.bubble_text:
            self.bubble_text = first
            self.bubble_started = now
            self.reveal_from = 0
            self.type_speed = TYPE_SPEED
        self.pieces = []
        self.bubble_until = float("inf")

    def _next_reply(self) -> None:
        """What comes next is a new reply: the pieces so far are old."""
        self.fresh = True
        self.said_this_turn = False
        self.pending_text = ""

    # --- the user's words, Perch's words, the microphone ----------------------
    # Handlers of red.events run on Perch's voice thread: the overlay turns them into these queued
    # signals, so the slots below run on the Qt thread.

    def _on_heard(self, text: str) -> None:
        """The transcript is final: show it at once, grey and italic ("you: ...")."""
        now = self.clock()
        text = " ".join((text or "").split())
        if not text:
            return
        if len(text) > HEARD_TEXT:
            text = text[:HEARD_TEXT - 1].rstrip() + "…"
        self.heard_text, self.heard_at, self.heard_until = text, now, float("inf")
        self.bubble_text, self.pieces, self.bubble_until = "", [], now
        self._next_reply()
        self.last_activity = now
        if self.out_of_sight():
            self.come_out()
        self._speed(FAST)
        self.tick()

    def _on_said(self, text: str) -> None:
        """One piece of Perch's reply, right after its audio started: reveal it now."""
        now = self.clock()
        text = " ".join((text or "").split())
        if not text:
            return
        gap = now - (self.pieces[-1][1] if self.pieces else now)
        if self.fresh or self.pending_shown or gap > NEW_REPLY_GAP:
            self.pieces = []
        self.fresh = self.pending_shown = False
        self.said_this_turn = True
        self.pending_text = ""
        self.pieces.append((text, now))
        while len(self.pieces) > 1 and sum(len(t) + 1 for t, _ in self.pieces) > BUBBLE_TEXT:
            self.pieces.pop(0)                   # the oldest pieces make room
        before = " ".join(t for t, _ in self.pieces[:-1])
        joined = " ".join(t for t, _ in self.pieces)
        if len(joined) > BUBBLE_TEXT:
            joined = "…" + joined[-(BUBBLE_TEXT - 1):]
            before = joined[: max(0, len(joined) - len(self.pieces[-1][0]))]
        self.bubble_text = joined
        self.reveal_from = len(before) + (1 if before else 0)
        self.bubble_started = now
        self.type_speed = SAID_SPEED
        self.bubble_until = float("inf")
        self.last_activity = now
        if self.out_of_sight():
            self.come_out()
        self._speed(FAST)
        self.tick()

    def _on_conv(self, kind: str, on: bool) -> None:
        if kind == "conversation":
            self.convo = bool(on)
            if on:
                self.zipped = False
        elif kind == "zipped":
            self.zipped = bool(on)
        elif kind == "paused":
            self.paused = bool(on)
        elif kind == "not_for_me":
            self.not_for_me_until = self.clock() + 3.0
        self.last_activity = self.clock()
        self.update()

    def click_mic(self) -> None:
        """The mic button: conversation mode on, or (while it listens) the zipped mouth."""
        if self.on_conversation is None:
            log.warning("No conversation control is connected")
            return
        try:
            self.on_conversation()
        except Exception:  # noqa: BLE001 - the window must survive it
            log.exception("The mic button failed")

    def _on_mic(self, muted: bool) -> None:
        self.muted = bool(muted)
        self.update()

    def toggle_mic(self) -> None:
        """Microphone off or on from the menu: the host mutes the listener, then the badge shows."""
        muted = not self.muted
        if self.on_mic is None:
            log.warning("No microphone control is connected, so the microphone stays as it is")
            return
        try:
            self.on_mic(muted)
        except Exception:  # noqa: BLE001 - the menu must survive a listener that can't mute
            log.exception("Couldn't turn the microphone %s", "off" if muted else "on")
            return
        self.muted = muted
        self.update()
