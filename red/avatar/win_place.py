"""Where the companion sits: settle, edges, tuck, saved place."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QPainter
from . import DEFAULT_ACCENT, FALLBACK, SIDES, SIZES, Sprites, WINDOW_SETS, available_companions, companion_folder, load_sprites
from .frames import Frames, forget_pixmaps
from .tuning import ANIM_SECONDS, BUBBLE_SPACE, BUBBLE_WIDTH, FAST, GREETING_SECONDS, NOTICE_SECONDS, SIDE_PAD, TUCK_LENGTH, TUCK_THICK, WARM_BATCH, WARM_EVERY


log = logging.getLogger(__name__)


class PlaceMixin:
    """Where the companion sits: settle, edges, tuck, saved place."""

    # --- pictures --------------------------------------------------------

    def load(self, sprites: Sprites) -> None:
        """Take a companion's pictures. They load when first shown, from a cache shared with the
        other companions (preloaded in the background, _warm), so this is quick."""
        self.sprites = sprites
        dpr = max(1.0, self.devicePixelRatioF())
        self.scale = SIZES[self.size_name] / sprites.px_per_metre
        self.pixmaps = Frames(sprites, self.scale, dpr)
        self.pixmaps["peek_idle"]                    # the one picture every companion has, now
        self.set_size = {}                           # frame set -> (width, height) on screen
        for set_name in WINDOW_SETS:
            if set_name in sprites.sizes and any(f.set == set_name for f in sprites.frames.values()):
                w, h = sprites.sizes[set_name]
                self.set_size[set_name] = (round(w * self.scale * dpr) / dpr, round(h * self.scale * dpr) / dpr)
        self.body_w, self.body_h = self.set_size.get("body", self.set_size["peek"])
        self.badge_spots: dict[str, QPointF | None] = {}
        self._plan_warm()

    # --- preloading: the pictures of this companion and the next ones, a few at a time ---------

    def _plan_warm(self) -> None:
        """What to preload: this companion's pictures for where it sits and for being carried, then
        the rest of them, then the same two sets of every other companion, so a switch shows the
        new one at once. Cached pictures of another size, or of another companion's other sets, go."""
        dpr = self.pixmaps.dpr
        wanted: list[tuple[Frames, str]] = []
        keep: set[str] = set()

        def add(frames: Frames, sets: tuple[str, ...] | None) -> None:
            for name, frame in frames.sprites.frames.items():
                if frame.set in WINDOW_SETS and (sets is None or frame.set in sets):
                    wanted.append((frames, name))
                    keep.add(str(frame.path))
        first = (self.prefix, "body")
        add(self.pixmaps, first)
        add(self.pixmaps, None)
        others = []
        if self.models_dir is not None:
            for cid in available_companions(self.models_dir):
                if cid == self.companion:
                    continue
                try:
                    other = load_sprites(companion_folder(self.models_dir, cid))
                except (OSError, ValueError, KeyError):
                    continue
                others.append(Frames(other, SIZES[self.size_name] / other.px_per_metre, dpr))
        for frames in others:
            add(frames, (self.prefix, "body"))
        forget_pixmaps(lambda key: key[0] in keep and key[2] == dpr
                       and any(key[1] == round(SIZES[self.size_name] / f.sprites.px_per_metre, 6)
                               for f in [self.pixmaps, *others]))
        self.warm_queue = []
        seen: set[tuple[int, str]] = set()
        for frames, name in wanted:
            if (id(frames), name) not in seen and not frames.loaded(name):
                seen.add((id(frames), name))
                self.warm_queue.append((frames, name))
        timer = getattr(self, "warm_timer", None)
        if timer is not None and self.warm_queue and not timer.isActive():
            timer.start(WARM_EVERY)

    def _warm(self) -> None:
        """One preloading step: a few pictures (about 4 ms each), then back to the window's life."""
        for _ in range(WARM_BATCH):
            if not self.warm_queue:
                self.warm_timer.stop()
                return
            frames, name = self.warm_queue.pop(0)
            frames.get(name)

    def has(self, name: str) -> bool:
        return name in self.pixmaps

    @property
    def prefix(self) -> str:
        """The frame set for where it sits; a corner the model has no frames for is the edge."""
        prefix = SIDES.get(self.side, "peek")
        while prefix not in self.set_size and prefix in FALLBACK:
            prefix = FALLBACK[prefix]
        return prefix if prefix in self.set_size else "peek"

    @property
    def settle_size(self) -> tuple[float, float]:
        return self.set_size[self.prefix]

    def mark_point(self, name: str, key: str = "head") -> QPointF:
        """A mark of the current frame, in the frame's display pixels."""
        frame = self.sprites.frames.get(name) or self.sprites.frames["peek_idle"]
        x, y = frame.marks.get(key, [0, 0])
        return QPointF(x * self.scale, y * self.scale)

    # --- where it sits ---------------------------------------------------

    def settle(self) -> None:
        """Sit in a bottom corner (side left/right, flush with the screen's side) or on the bottom
        edge at x_center (the middle of the character)."""
        area = QGuiApplication.primaryScreen().availableGeometry() if self.x_center is None \
            else self._area_for(self.x_center)
        w, h = self.settle_size
        if self.tucked:
            self.setGeometry(self._tuck_rect(area, w, h))
            return
        width = max(w, BUBBLE_WIDTH) + (SIDE_PAD if self.prefix != "peek" else 2 * SIDE_PAD)
        height = BUBBLE_SPACE + h
        top = round(area.bottom() + 1 - height)
        if self.prefix in ("cornerR", "topR"):
            left = area.right() + 1 - width
            self.x_center = area.right() + 1 - w / 2
        elif self.prefix in ("cornerL", "topL"):
            left = area.left()
            self.x_center = area.left() + w / 2
        else:
            if self.side in ("left", "top-left"):         # a corner this model has no frames for
                self.x_center = area.left() + w / 2
            elif self.side in ("right", "top-right"):
                self.x_center = area.right() - w / 2
            elif self.x_center is None:
                self.x_center = area.right() - w / 2 - SIDE_PAD
            self.x_center = min(max(self.x_center, area.left() + w / 2), area.right() - w / 2)
            left = self.x_center - width / 2
        if self.hanging:
            top = area.top()                         # hanging: the picture's top on the top edge
        elif self.on_side_edge:                      # holding the side edge at the spot it was put
            top = round(min(max(self.side_y - BUBBLE_SPACE, area.top()), area.bottom() + 1 - height))
        self.setGeometry(round(left), top, round(width), round(height))

    @property
    def on_side_edge(self) -> bool:
        """Holding the left or right screen edge above the corner, at the saved height (B-2)."""
        return self.side_y is not None and self.prefix in ("cornerL", "cornerR")

    # --- tucked away (B-3) -----------------------------------------------------

    def _tuck_rect(self, area, w: float, h: float):
        """The thin bar it shrinks to, on the screen edge it sits at: along the bottom edge (in its
        corner, or under where it stands), along the top edge when hanging, down the side edge
        at its saved height."""
        length, thick = TUCK_LENGTH, TUCK_THICK
        if self.on_side_edge:
            x = area.left() if self.prefix == "cornerL" else area.right() + 1 - thick
            y = min(max(self.side_y, area.top()), area.bottom() + 1 - length)
            return QRect(round(x), round(y), thick, length)
        if self.prefix in ("cornerL", "topL"):
            x = area.left()
        elif self.prefix in ("cornerR", "topR"):
            x = area.right() + 1 - length
        else:
            centre = self.x_center if self.x_center is not None else area.right() - w / 2
            x = min(max(centre - length / 2, area.left()), area.right() + 1 - length)
        y = area.top() if self.hanging else area.bottom() + 1 - thick
        return QRect(round(x), round(y), length, thick)

    def tuck_away(self) -> None:
        """From the menu: shrink to a thin bar at its edge. The mouse resting on it, a click, its
        name, the hotkey or anything it has to say brings it back (`untuck`)."""
        if self.tucked or self.look.dragging or self.look.falling:
            return
        self.cancel_idle()
        self.handover = None
        self.tucked, self.tuck_hover = True, None
        self.mic_rect = QRectF()
        self.settle()
        self._save()
        self.update()

    def untuck(self) -> None:
        """Back from the bar: it slides out from its edge and waves, like being called."""
        if not self.tucked:
            return
        now = self.clock()
        self.tucked, self.tuck_hover = False, None
        self.settle()
        self._save()
        self.anims.pop("slide_out", None)
        self.animate("slide_in")
        self.until["greeting"] = now + GREETING_SECONDS
        self.last_activity = now
        self._speed(FAST)
        self.tick()

    def out_of_sight(self) -> bool:
        """Hidden (not shown, but not for a full-screen app) or tucked into its bar: called, it comes out."""
        return (self.tucked or not self.isVisible()) and not self.hidden_for_fullscreen

    def _paint_tucked(self) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        accent = QColor(self.sprites.accent)
        if not accent.isValid():
            accent = QColor(DEFAULT_ACCENT)
        p.setPen(Qt.PenStyle.NoPen)
        glow = QColor(accent)
        glow.setAlpha(200 if self.tuck_hover is not None else 150)
        p.setBrush(glow)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.drawRoundedRect(r, min(r.width(), r.height()) / 2, min(r.width(), r.height()) / 2)
        p.end()

    @property
    def hanging(self) -> bool:
        """Upside down from the top edge: the picture is at the top and the bubble below it."""
        return self.prefix in ("top", "topL", "topR")

    def sprite_top(self, h: float) -> float:
        return 0.0 if self.hanging else self.height() - h

    def sprite_left(self, w: float) -> float:
        """Where the picture starts inside the window: flush with the screen side in a corner."""
        if self.prefix in ("cornerR", "topR"):
            return self.width() - w
        if self.prefix in ("cornerL", "topL"):
            return 0.0
        return (self.width() - w) / 2

    def place(self, side: str) -> None:
        self.side = side if side in SIDES else "edge"
        self.side_y = None                           # a named place is the corner or the edge
        self.settle()
        self._save()
        self._plan_warm()                            # the other companions' pictures for this spot
        self.until["notice"] = self.clock() + NOTICE_SECONDS
        self.animate("land")

    # --- little animations ------------------------------------------------
    # pop: picked up (a springy stretch); land: a squash when it settles; hop: a hop toward you on
    # hover, with a heart floating off; jolt: a startled shake when woken.

    def animate(self, name: str) -> None:
        self.anims[name] = self.clock()

    def anim_age(self, name: str, now: float, length: float) -> float | None:
        start = self.anims.get(name)
        if start is None or now - start > length:
            return None
        return now - start

    def animating(self, now: float) -> bool:
        return any(now - start < ANIM_SECONDS for start in self.anims.values())

    def _area_for(self, x: float):
        for screen in QGuiApplication.screens():
            g = screen.availableGeometry()
            if g.left() <= x <= g.right():
                return g
        return QGuiApplication.primaryScreen().availableGeometry()

    def _restore(self) -> None:
        try:
            saved = json.loads(Path(self.state_file).read_text(encoding="utf-8")) if self.state_file else {}
            self.x_center = float(saved["x"]) if saved.get("x") is not None else None
            self.side = saved.get("side", "right") if saved.get("side") in SIDES else "right"
            self.side_y = float(saved["y"]) if saved.get("y") is not None and self.side in ("left", "right") \
                else None
            self.tucked = bool(saved.get("tucked"))
        except (OSError, ValueError, KeyError, TypeError):
            self.x_center = None
            self.side_y = None
            self.tucked = False
        self.settle()

    def _save(self) -> None:
        if not self.state_file:
            return
        try:
            path = Path(self.state_file)
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                data = data if isinstance(data, dict) else {}
            except (OSError, ValueError):
                data = {}
            data.update({"x": self.x_center, "side": self.side, "y": self.side_y, "tucked": self.tucked,
                         "companion": self.companion, "size": self.size_name})
            path.write_text(json.dumps(data), encoding="utf-8")
            self._state_seen = self._state_stamp()          # our own write is not news
        except OSError:
            log.debug("Couldn't save the companion's spot", exc_info=True)
