"""Switching companion: come out, hand over, slide, clips."""

from __future__ import annotations

import logging
from pathlib import Path
from . import available_companions, clip_paths, companion_folder, load_sprites
from .tuning import FAST, GREETING_SECONDS, NOTICE_SECONDS, SLIDE_IN_SECONDS, SLIDE_OUT_SECONDS


log = logging.getLogger(__name__)


class CompanionMixin:
    """Switching companion: come out, hand over, slide, clips."""

    def choose_companion(self, companion: str) -> None:
        """From the menu: the host switches the companion everywhere (voice, persona, look); on its
        own, only the look changes."""
        if companion == self.companion:
            return
        if self.on_switch is not None:
            try:
                self.on_switch(companion)
                return
            except Exception:  # noqa: BLE001 - fall back to changing only the look
                log.exception("Couldn't switch the companion everywhere")
        self.switch(companion)

    def _on_companion(self, companion: str, slide: bool = True) -> None:
        """The companion event (a voice command, "Hey Asha", the menu): follow it. On screen, the
        one there slides off and the named one slides in waving (plan 1b); hidden, while it's
        being carried, or with `slide` off (the app's own setting), the look just changes."""
        if (companion and companion != self.companion and self.models_dir is not None
                and companion in available_companions(self.models_dir)):
            if slide and self.isVisible() and not self.tucked and not (self.look.dragging or self.look.falling):
                self.hand_over(companion)
            else:
                self.handover = None
                self.switch(companion)

    # --- coming out and handing over (plan 1b, B4) ------------------------------

    def come_out(self) -> None:
        """Hidden, and called ("Hey Perch", the hotkey, Perch talking): it slides out from its edge
        and waves, on screen in SLIDE_IN_SECONDS."""
        now = self.clock()
        if self.hidden_for_fullscreen:
            return
        if self.tucked:
            self.untuck()
            return
        self.anims.pop("slide_out", None)
        if not self.isVisible():
            self.perch()
            self.show()
        self.animate("slide_in")
        self.until["greeting"] = now + GREETING_SECONDS
        self._speed(FAST)

    def hand_over(self, companion: str) -> None:
        """Another companion was named: this one waves and slides off, then the other slides in."""
        now = self.clock()
        if self.handover is None:
            self.animate("slide_out")
            self.until["greeting"] = now + GREETING_SECONDS     # a wave goodbye as it goes
            self.handover = (companion, now + SLIDE_OUT_SECONDS)
        else:
            self.handover = (companion, self.handover[1])       # named again: the newest wins
        self._speed(FAST)
        self.tick()

    def _finish_handover(self, now: float) -> None:
        if self.handover is None or now < self.handover[1]:
            return
        companion, self.handover = self.handover[0], None
        self.anims.pop("slide_out", None)
        if companion != self.companion:
            self.switch(companion)
        self.come_out()

    def slide_offset(self, now: float, h: float) -> float:
        """How far the picture is still behind the screen's edge, in pixels (0 = all the way out)."""
        age = self.anim_age("slide_out", now, SLIDE_OUT_SECONDS + 1.0)
        if age is not None and self.handover is not None:
            t = min(1.0, age / SLIDE_OUT_SECONDS)
            return h * t * t                                      # eases in: off it goes
        age = self.anim_age("slide_in", now, SLIDE_IN_SECONDS)
        if age is not None:
            t = min(1.0, age / SLIDE_IN_SECONDS)
            return h * (1 - t) ** 3                               # eases out: settles on the edge
        return 0.0

    def out_at(self) -> float | None:
        """When the last slide-in is (or was) all the way out, on the window's clock."""
        start = self.anims.get("slide_in")
        return None if start is None else start + SLIDE_IN_SECONDS

    def switch(self, companion: str) -> None:
        try:
            sprites = load_sprites(companion_folder(self.models_dir, companion))
        except (OSError, ValueError, KeyError) as e:
            log.warning("Couldn't switch to %s: %s", companion, e)
            return
        self.companion = companion
        self.cancel_idle()
        self._load_traits()
        self.load(sprites)
        self.perch()
        self._save()
        self.set_clips(self._clips_for(companion, None))
        self.until["notice"] = self.clock() + NOTICE_SECONDS

    def _clips_for(self, companion: str, default_voice: str | None) -> tuple[list[Path], list[Path], str]:
        voice = self.sprites.voice or default_voice or getattr(self, "default_voice", None) or "af_bella"
        self.default_voice = default_voice or getattr(self, "default_voice", None)
        folder = self.sprites.folder
        return clip_paths(folder, voice, "pickup"), clip_paths(folder, voice, "drop"), voice

    def set_clips(self, clips) -> None:
        self.pickup_clips, self.drop_clips = list(clips[0]), list(clips[1])
