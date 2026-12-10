"""The companion's own life: traits, idle, the timer tick and the slow checks."""

from __future__ import annotations

import json
import math
from pathlib import Path
from . import HOVER_LOOKS, Look, SIDES, SIDE_OF, SIZES, SLEEP_AFTER_SECONDS, frame_for_side, idle, pick_frame, uncut
from .tuning import FAST, GREETING_SECONDS, JUMP_PX, NORMAL, SLOW, TUCK_HOVER_SECONDS


class LifeMixin:
    """The companion's own life: traits, idle, the timer tick and the slow checks."""

    # --- idle life ----------------------------------------------------------
    # Left alone, it looks around, yawns, stretches, gets bored, dozes off, hop-walks along the edge
    # and now and then goes to another corner. Lane 2's `idle_action` events say when; until they
    # arrive (idle_events_until), a timer of its own does (red/avatar/idle.py has the choices).

    def _load_traits(self) -> None:
        try:
            from .. import companions
            home = Path(self.state_file).parent.parent if self.state_file else None
            self.idle_switches = dict(companions.load(self.companion, home=home).idle)
        except Exception:  # noqa: BLE001 - no pack for this look: everything is allowed
            self.idle_switches = {}

    def allows(self, action: str) -> bool:
        return bool(self.idle_switches.get(idle.SWITCH.get(action, action), True))

    def _calm(self, now: float) -> bool:
        """Nothing is going on that an idle action would get in the way of."""
        look = self.look
        return (look.state == "idle" and not look.dragging and not look.falling and self.isVisible()
                and not self.tucked
                and not self.until and not (self.bubble_text and now < self.bubble_until)
                and not (self.heard_text and now < self.heard_until))

    def cancel_idle(self) -> None:
        self.script = None
        self.idle_frame = None
        if self.walk is not None:
            self.walk = None
            self._save()

    def _on_idle_action(self, name: str) -> None:
        now = self.clock()
        self.idle_events_until = now + 900.0          # someone else is choosing: wait for them
        self.start_idle(name)

    def start_idle(self, name: str) -> bool:
        """Begin an idle action by name. False if it isn't allowed or now is not a calm moment."""
        now = self.clock()
        name = idle.EVENT_ALIASES.get(name, name)
        if self.quiet or name not in idle.SWITCH or not self.allows(name) or not self._calm(now):
            return False
        if self.script is not None or self.walk is not None:
            return False
        if name == "wander" and self.prefix not in ("peek", "top"):
            name = "corner"                           # in a corner it can't walk: it moves instead
        if name == "wander":
            area = self._area_for(self.x_center or 0)
            target = idle.walk_target(self.x_center, area.left(), area.right(), self.perch_size[0] / 2,
                                      self.rng)
            if target is None:
                return False
            self.walk = idle.Walk(self.x_center, target, now)
        elif name == "corner":
            places = [s for s in SIDES if s != self.side and SIDES[s] in self.set_size]
            if not places:
                return False
            self.place(self.rng.choice(places))
        elif name == "hum":
            self.turn_emotion = "happy"
            self.until["emotion"] = now + 3.5
        else:
            self.script = idle.script_for(name, now)
            if self.script is None:
                return False
            if any(f and uncut(self.sprites, f"{self.prefix}_{f}") != f"{self.prefix}_{f}"
                   for f, _ in self.script.steps):
                self.script = None                    # a hand would run off the picture: don't start it
                return False
        self.idle_next = now + idle.next_gap(self.rng)
        self._speed(FAST if self.walk is not None else NORMAL)
        return True

    def _idle_life(self, now: float) -> None:
        if not self._calm(now):
            if self.script is not None or self.walk is not None:
                self.cancel_idle()
            self.idle_frame = None
            return
        if self.walk is not None:
            self.x_center = self.walk.x_at(now)
            self.perch()
            self.idle_frame = self.walk.direction
            if self.walk.done(now):
                self.walk = None
                self.idle_frame = None
                self._save()
                self.animate("land")
        elif self.script is not None:
            finished, frame = self.script.at(now)
            self.idle_frame = frame
            if finished:
                then, self.script, self.idle_frame = self.script.then, None, None
                if then == "sleep":
                    self.look.state = "sleeping"
                    self.look.since = now
        else:
            self.idle_frame = None
            if now >= self.idle_next and now >= self.idle_events_until:
                name = idle.choose(now - self.last_activity, self.rng, self.allows, self.side)
                self.idle_next = now + idle.next_gap(self.rng)
                if name:
                    self.start_idle(name)

    # --- the clock --------------------------------------------------------

    def _speed(self, interval: int) -> None:
        if self.timer.interval() != interval:
            self.timer.setInterval(interval)

    def tick(self) -> None:
        now = self.clock()
        look = self.look
        if self.tucked:                              # a bar: nothing to animate, only the mouse to watch
            if self.tuck_hover is not None and now - self.tuck_hover >= TUCK_HOVER_SECONDS:
                self.untuck()
                return
            self._speed(NORMAL)
            self.update()
            return
        for key in [k for k, end in self.until.items() if end <= now]:
            del self.until[key]
            if key == "emotion":
                self.turn_emotion = None
        if look.state == "idle" and now - self.last_activity > SLEEP_AFTER_SECONDS and not look.dragging:
            look.state = "sleeping"
        look.mouth = self.meter.level() if look.state == "speaking" else 0.0
        if (self.pending_text and not self.said_this_turn and look.state == "speaking"
                and self.meter.playing()):
            self._bubble(self.pending_text, now)     # no `said` came, but the voice is sounding
            self.pending_shown, self.pending_text = True, ""
        hovered = "hover" in self.until and look.state == "idle"
        look.emotion = None if hovered else self.turn_emotion

        self._finish_handover(now)                   # may switch the pictures, so before the frame
        if look.falling:
            self._fall(now)                          # may land, so before the frame is picked
        self._idle_life(now)
        look.action = (HOVER_LOOKS.get(self.hover_kind) if hovered else None) or self.idle_frame
        shown = Look(**vars(look))
        if "greeting" in self.until:
            shown.state, shown.since = "greeting", self.until["greeting"] - GREETING_SECONDS
        elif "notice" in self.until and look.state in ("listening", "idle", "sleeping"):
            shown.state = "notice"
        previous_frame = self.frame_name
        self.frame_name = uncut(self.sprites, frame_for_side(pick_frame(shown, now, self.has),
                                                             SIDE_OF[self.prefix], self.has))
        self._blend_if_it_jumps(previous_frame, now)
        self.shown = shown

        busy = (look.dragging or look.falling or look.state in ("speaking", "greeting") or self.until
                or self._typing(now) or self.animating(now) or self.walk is not None
                or self.blend is not None
                or self.handover is not None)
        self._speed(FAST if busy else SLOW if look.state == "sleeping" else NORMAL)
        self.update()

    def _blend_if_it_jumps(self, previous: str, now: float) -> None:
        """B-4: when the head moves more than JUMP_PX between two frames of the same set (falling asleep,
        a stretch), the old picture fades into the new one over BLEND_SECONDS instead of snapping."""
        old, new = self.sprites.frames.get(previous), self.sprites.frames.get(self.frame_name)
        if (not previous or previous == self.frame_name or old is None or new is None or old.set != new.set
                or not old.marks.get("head") or not new.marks.get("head")):
            return
        dx = (old.marks["head"][0] - new.marks["head"][0]) * self.scale
        dy = (old.marks["head"][1] - new.marks["head"][1]) * self.scale
        if math.hypot(dx, dy) > JUMP_PX:
            self.blend = (previous, now)

    def _typed(self, now: float) -> int:
        """How many characters of the bubble are shown: the old pieces, then the new one typing in."""
        return self.reveal_from + int(max(0.0, now - self.bubble_started) * self.type_speed)

    def _typing(self, now: float) -> bool:
        return bool(self.bubble_text) and self._typed(now) < len(self.bubble_text)

    # --- changes made in the Perch app (size, place, who is on duty, idle switches) -------

    def _slow_checks(self) -> None:
        self._check_fullscreen()
        self._check_external()

    def _state_stamp(self) -> int:
        try:
            return Path(self.state_file).stat().st_mtime_ns if self.state_file else 0
        except OSError:
            return 0

    def _pack_stamp(self) -> int:
        """When this companion's own companion.toml (the app's edits) last changed."""
        if not self.state_file:
            return 0
        try:
            home = Path(self.state_file).parent.parent
            return (home / "companions" / self.companion / "companion.toml").stat().st_mtime_ns
        except OSError:
            return 0

    def _check_external(self) -> None:
        """The Perch app writes cache/companion.json and companions/<id>/companion.toml: follow them."""
        pack = self._pack_stamp()
        if pack != self._pack_seen:
            self._pack_seen = pack
            self._load_traits()
        stamp = self._state_stamp()
        if stamp == self._state_seen or self.look.dragging or self.look.falling:
            return
        self._state_seen = stamp
        try:
            saved = json.loads(Path(self.state_file).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(saved, dict):
            return
        if saved.get("companion"):
            self._on_companion(str(saved["companion"]), slide=False)   # the app chose: at once
        if saved.get("size") in SIZES and saved["size"] != self.size_name:
            self.set_size_name(saved["size"])
        if saved.get("side") in SIDES and saved["side"] != self.side:
            self.cancel_idle()
            self.place(saved["side"])

    def _check_fullscreen(self) -> None:
        if self.look.dragging:
            return
        full = bool(self.check_fullscreen())
        if full and self.isVisible():
            self.hidden_for_fullscreen = True
            self.hide()
        elif not full and self.hidden_for_fullscreen:
            self.hidden_for_fullscreen = False
            self.show()
