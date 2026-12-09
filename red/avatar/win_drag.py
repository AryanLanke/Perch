"""Picking the companion up, carrying it and dropping it."""

from __future__ import annotations

import logging
import math
import random
from PySide6.QtCore import QPointF
from . import SIZES, TOP_SIDES, side_for, side_height
from .geometry import carry_box
from .tuning import CARRY_MARGIN, CORNER_SNAP, DRAG_START, FAST, GRAVITY, NOTICE_SECONDS


log = logging.getLogger(__name__)


class DragMixin:
    """Picking the companion up, carrying it and dropping it."""

    # --- picking it up ----------------------------------------------------

    def press(self, pos: QPointF) -> None:
        self.press_at = QPointF(pos)

    def move(self, pos: QPointF) -> None:
        if self.press_at is None or self.tucked:
            return
        if not self.look.dragging:
            if (pos - self.press_at).manhattanLength() < DRAG_START:
                return
            self._pick_up(pos)
        now = self.clock()
        last_pos, last_t = self.last_drag
        dt = max(1e-3, now - last_t)
        vx = (pos.x() - last_pos.x()) / dt
        self.swing_speed = max(-2500.0, min(2500.0, vx))
        self.last_drag = (QPointF(pos), now)
        self.drag_pos = QPointF(pos)
        self._place_dragged()

    def release(self, pos: QPointF) -> None:
        pressed, self.press_at = self.press_at, None
        if self.look.dragging:
            self.look.dragging = False
            self.look.falling = True
            self.fall_v = 0.0
            self.fall_y = self.geometry().top()
            area = self._area_for(pos.x())
            self.side = side_for(pos.x(), area.left(), area.right(), CORNER_SNAP, pos.y(), area.top())
            self.side_y = None
            if self.side in ("left", "right") and self.prefix in ("cornerL", "cornerR"):
                # dropped on a side edge above the corner: it holds on there, at that height (B-2)
                self.side_y = side_height(pos.y(), area.top(), area.bottom(), self.settle_size[1], CORNER_SNAP)
            self._sound(self.drop_clips, "drop")
            self._speed(FAST)
            if self.side in TOP_SIDES or self.side_y is not None:   # it grabs an edge: no falling
                self.look.falling = False
                self.x_center = pos.x()
                self.until["notice"] = self.clock() + NOTICE_SECONDS
                self.settle()
                self._save()
                self.animate("land")
            return
        if self.tucked:                              # a click on the bar brings it back (it opens nothing)
            if pressed is not None:
                self.untuck()
            return
        if pressed is not None and not self.mic_rect.isEmpty():
            local = self.mapFromGlobal(pressed.toPoint())
            if self.mic_rect.contains(QPointF(local)):
                self.click_mic()
                return
        if pressed is not None and self.on_click:
            try:
                self.on_click()
            except Exception:  # noqa: BLE001 - the window must survive a broken callback
                log.exception("Companion click failed")

    def _pick_up(self, pos: QPointF) -> None:
        self.cancel_idle()
        self.look.dragging = True
        self.last_activity = self.clock()
        self.until.pop("hover", None)
        if self.look.state == "sleeping":
            self.look.state = "idle"
        self.turn_emotion = "happy" if random.random() < 0.25 else None      # sometimes it enjoys it
        self.last_drag = (QPointF(pos), self.clock())
        self.swing = 0.0
        self.animate("pop")
        self._sound(self.pickup_clips, "pickup")
        # Hold it by the top of the head: the grab point is above the head mark.
        body_head = self.mark_point("body_drag_1")
        self.grab_offset = QPointF(body_head.x(), body_head.y() - 0.16 * SIZES[self.size_name])
        self._speed(FAST)

    # While carried, the window holds everywhere the whole body can reach, swinging either way and
    # stretched by the pickup (carry_box), so hands and feet are never cut. The grab point (the top
    # of the head) sits at `hold` inside it, under the cursor.
    def _carry_box(self) -> tuple[float, float, float, float]:
        left, top, right, bottom = carry_box(self.body_w, self.body_h, self.grab_offset.x(), self.grab_offset.y())
        # The pickup's surprise lines reach (75 + 20) * unit from the head, above and to the sides.
        unit = SIZES[self.size_name] / 300.0
        head = self.mark_point("body_drag_1") - self.grab_offset
        reach = 100 * unit
        return (min(left, head.x() - reach), min(top, head.y() - reach), max(right, head.x() + reach), bottom)

    @property
    def hold(self) -> QPointF:
        left, top, _, _ = self._carry_box()
        return QPointF(CARRY_MARGIN - left, CARRY_MARGIN - top)

    def _place_dragged(self) -> None:
        hold = self.hold
        left, top, right, bottom = self._carry_box()
        self.setGeometry(round(self.drag_pos.x() - hold.x()), round(self.drag_pos.y() - hold.y()),
                         math.ceil(right - left) + 2 * CARRY_MARGIN, math.ceil(bottom - top) + 2 * CARRY_MARGIN)

    def _fall(self, now: float) -> None:
        dt = 1 / 30
        self.fall_v += GRAVITY * dt
        self.fall_y += self.fall_v * dt
        area = self._area_for(self.drag_pos.x())
        # Lands when the falling head reaches where the head is when peeking, so the switch from
        # the whole body to peeking happens with the head in the same place.
        grab_to_head = self.mark_point("body_drop").y() - self.grab_offset.y()
        head_y = self.fall_y + self.hold.y() + grab_to_head
        peek_head_y = area.bottom() + 1 - self.settle_size[1] + self.mark_point(f"{self.prefix}_idle").y()
        if head_y >= peek_head_y:
            self.look.falling = False
            self.x_center = self.drag_pos.x()
            self.until["notice"] = now + NOTICE_SECONDS
            self.settle()
            self._save()
            self.animate("land")
            return
        g = self.geometry()
        self.setGeometry(g.left(), round(self.fall_y), g.width(), g.height())
