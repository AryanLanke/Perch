"""Painting the picture, the marks, the bubbles and the badges."""

from __future__ import annotations

import logging
import math
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from . import DEFAULT_ACCENT, SIZES, idle, mark_for, mouth_offset
from .geometry import body_edge
from .tuning import BLEND_SECONDS, BUBBLE_SPACE, BUBBLE_WIDTH, FADE_FROM, MAX_SWING, USER_INK


log = logging.getLogger(__name__)


class PaintMixin:
    """Painting the picture, the marks, the bubbles and the badges."""

    # --- drawing ----------------------------------------------------------

    def paintEvent(self, event):  # noqa: N802
        now = self.clock()
        pm = self.pixmaps.get(self.frame_name) or self.pixmaps["peek_idle"]
        if self.tucked:
            self._paint_tucked()
            return
        dpr = pm.devicePixelRatio()
        w, h = pm.width() / dpr, pm.height() / dpr
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if self.look.dragging or self.look.falling:
            self._paint_dangling(p, pm, w, h, now)
            p.end()
            return
        if self.on_side_edge:                        # mid-screen, the cut at the picture's bottom fades out
            pm = self._faded(pm)
        unit = SIZES[self.size_name] / 300.0
        inward = 1.0 if self.hanging else -1.0       # toward the middle of the screen
        left = self.sprite_left(w)
        top = self.sprite_top(h)
        asleep = self.look.state == "sleeping"
        breath = (0.014 if asleep else 0.007) * math.sin(now * 2 * math.pi / (5.0 if asleep else 3.6))
        sx, sy, dx, dy = 1.0, 1.0 + breath, 0.0, 0.0
        age = self.anim_age("land", now, 0.6)
        if age is not None:                          # squash on the edge, then spring back
            squash = 0.14 * math.exp(-age * 9) * math.cos(age * 22)
            sx, sy = sx * (1 + squash * 0.6), sy * (1 - squash)
        age = self.anim_age("hop", now, 0.38)
        if age is not None:                          # a little hop toward you
            dy += inward * 12 * unit * math.sin(math.pi * age / 0.38)
            sy *= 1 + 0.04 * math.sin(math.pi * age / 0.38)
        age = self.anim_age("jolt", now, 0.5)
        if age is not None:                          # startled awake
            dx += 5 * unit * math.sin(age * 70) * math.exp(-age * 7)
        if self.walk is not None:                    # hop-walking along the edge
            dy += inward * idle.HOP_HEIGHT * unit * self.walk.hop_at(now)
        dy -= inward * self.slide_offset(now, h)     # sliding out from (or off behind) its edge
        edge_y = 0.0 if self.hanging else self.height()   # it stretches and squashes from the edge
        p.save()
        p.translate(left + w / 2 + dx, edge_y + dy)
        p.scale(sx, sy)
        fade = 1.0
        if self.blend is not None:                    # the old picture fades out as the new one fades in
            old_name, since = self.blend
            t = (now - since) / BLEND_SECONDS
            old_pm = self.pixmaps.get(old_name)
            if 0.0 <= t < 1.0 and old_pm is not None:
                p.setOpacity(1.0 - t)
                ow, oh = old_pm.width() / dpr, old_pm.height() / dpr
                p.drawPixmap(QPointF(-ow / 2, 0.0 if self.hanging else -oh), old_pm)
                fade = t
            else:
                self.blend = None
        p.setOpacity(fade)
        p.drawPixmap(QPointF(-w / 2, 0.0 if self.hanging else -h), pm)
        p.restore()
        head = self.mark_point(self.frame_name) + QPointF(left + dx, top + dy)
        if self.zipped and not self.muted:
            # the zip rides on the same transform as the picture (scale from the edge, hop, slide)
            step = mouth_offset(self.prefix, self.frame_name)
            if step is not None:
                size = SIZES[self.size_name]
                at = self.mark_point(self.frame_name)
                mouth = QPointF(at.x() + step[0] * size, at.y() + step[1] * size)
                self._paint_zip(p, self._on_picture(mouth, w, h, left, edge_y, sx, sy, dx, dy), unit, sx)
        mark = mark_for(self.shown) if hasattr(self, "shown") else None
        if mark:
            self._paint_mark(p, mark, head, now)
        age = self.anim_age("hop", now, 1.1)
        if age is not None:
            self._paint_heart(p, head, age, unit)
        self._paint_bubbles(p, head, now)
        self._paint_mic_badge(p, QRectF(left + dx, top + dy, w, h), unit)
        p.end()

    def _faded(self, pm):
        """The picture with its bottom quarter fading to nothing, for a companion holding a side edge
        high up: the pictures are cut at the chest because the screen's bottom edge cuts them, and
        there is no bottom edge there. Kept per picture."""
        cache = self.__dict__.setdefault("_fade_cache", {})
        key = pm.cacheKey()
        if key not in cache:
            image = pm.toImage().convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
            painter = QPainter(image)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
            fade = QLinearGradient(0, image.height() * FADE_FROM, 0, image.height())
            fade.setColorAt(0.0, QColor(0, 0, 0, 255))
            fade.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.fillRect(image.rect(), fade)
            painter.end()
            out = QPixmap.fromImage(image)
            out.setDevicePixelRatio(pm.devicePixelRatio())
            cache[key] = out
        return cache[key]

    def _on_picture(self, point: QPointF, w: float, h: float, left: float, edge_y: float,
                    sx: float, sy: float, dx: float, dy: float) -> QPointF:
        """Where a spot of the picture (display pixels from its top left) lands in the window once
        paintEvent has moved and scaled the picture: the same translate/scale about the edge."""
        return QPointF(left + w / 2 + dx + sx * (point.x() - w / 2),
                       edge_y + dy + sy * (point.y() - (0.0 if self.hanging else h)))

    def _paint_heart(self, p, head: QPointF, age: float, unit: float) -> None:
        """A small heart that floats off the head and fades (on hover)."""
        t = age / 1.1
        away = -1.0 if not self.hanging else 1.0
        x = head.x() - 30 * unit + 8 * unit * math.sin(t * 6)
        y = head.y() + away * (60 + 45 * t) * unit
        font = QFont("Segoe UI Symbol", max(8, round((14 + 6 * t) * unit)))
        p.setFont(font)
        p.setPen(QColor(230, 80, 130, int(255 * (1 - t))))
        p.drawText(QPointF(x, y), "♥")

    def _paint_dangling(self, p, pm, w, h, now) -> None:
        # A pendulum: the body leans against the way you move it, then settles.
        target = -self.swing_speed / 2500.0 * (MAX_SWING - 3.0)
        self.swing += (target - self.swing) * 0.25
        self.swing = max(3.0 - MAX_SWING, min(MAX_SWING - 3.0, self.swing))
        self.swing_speed *= 0.85
        wobble = 3.0 * math.sin(now * 7.0) if self.look.dragging else 0.0
        p.translate(self.hold)
        p.rotate(self.swing + wobble)
        age = self.anim_age("pop", now, 0.8)
        if age is not None:                          # picked up: a springy stretch from your hand
            stretch = 0.16 * math.exp(-age * 7) * math.cos(age * 18)
            p.scale(1 - stretch * 0.5, 1 + stretch)
        p.drawPixmap(QPointF(-self.grab_offset.x(), -self.grab_offset.y()), pm)
        age = self.anim_age("pop", now, 0.5)
        if age is not None:                          # surprise lines around the head
            unit = SIZES[self.size_name] / 300.0
            head = self.mark_point("body_drag_1") - self.grab_offset
            p.setPen(QPen(QColor(40, 40, 50, int(230 * (1 - age / 0.5))), 2.5 * unit))
            for angle in (-150, -115, -65, -30):
                a = math.radians(angle)
                r1, r2 = (55 + 30 * age) * unit, (75 + 40 * age) * unit
                p.drawLine(QPointF(head.x() + r1 * math.cos(a), head.y() + r1 * math.sin(a)),
                           QPointF(head.x() + r2 * math.cos(a), head.y() + r2 * math.sin(a)))

    def _paint_mark(self, p, mark: str, head: QPointF, now: float) -> None:
        unit = SIZES[self.size_name] / 300.0
        # Upside down the head's top points at the floor, so the marks go below it.
        down = -1.0 if self.hanging else 1.0
        past_hair = 92 if self.hanging else 70      # hanging hair falls past the head
        top = QPointF(head.x() + down * 34 * unit, head.y() - down * past_hair * unit)
        bob = 3 * unit * math.sin(now * 3.0)
        ink = QColor("#2b2b33")
        font = QFont("Segoe UI", max(9, round(20 * unit)))
        font.setBold(True)
        p.setFont(font)
        if mark == "zzz":
            for i, size in enumerate((14, 19, 25)):
                t = (now * 0.5 + i * 0.33) % 1.0
                f = QFont(font)
                f.setPointSizeF(size * unit)
                p.setFont(f)
                p.setPen(QColor(60, 80, 150, int(255 * min(1.0, 1.4 * (1 - t)))))
                p.drawText(QPointF(top.x() + i * 12 * unit, top.y() + 20 * unit - t * 30 * unit), "z")
        elif mark in ("exclaim", "question"):
            p.setPen(QPen(QColor("#e5484d") if mark == "exclaim" else ink))
            p.drawText(QPointF(top.x(), top.y() + bob), "!" if mark == "exclaim" else "?")
        elif mark == "dots":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(ink)
            for i in range(3):
                lift = 3 * unit * math.sin(now * 6 - i * 0.8)
                p.drawEllipse(QPointF(top.x() + i * 9 * unit, top.y() + lift), 3 * unit, 3 * unit)
        elif mark == "note":
            p.setPen(QColor("#e0609a"))
            p.drawText(QPointF(top.x(), top.y() + bob), "♪")
        elif mark == "anger":
            pen = QPen(QColor("#e5484d"), 3.5 * unit)
            p.setPen(pen)
            c = QPointF(top.x() + 6 * unit, top.y() - 8 * unit)
            r = 9 * unit
            for dx, dy, start in ((-1, -1, 270), (1, -1, 180), (1, 1, 90), (-1, 1, 0)):
                rect = QRectF(c.x() + dx * r - r, c.y() + dy * r - r, 2 * r, 2 * r)
                p.drawArc(rect, start * 16, 90 * 16)
        elif mark in ("tear", "sweat"):
            # The head mark is the base of the skull: the eyes are about 7 cm above it.
            fall = ((now * 0.8) % 1.0) * 10 * unit if mark == "tear" else 0.0
            x = head.x() + down * (11 if mark == "tear" else 27) * unit
            y = head.y() - down * (19 if mark == "tear" else 44) * unit + fall
            path = QPainterPath()
            path.moveTo(x, y - 9 * unit)
            path.cubicTo(x + 7 * unit, y, x + 5 * unit, y + 7 * unit, x, y + 7 * unit)
            path.cubicTo(x - 5 * unit, y + 7 * unit, x - 7 * unit, y, x, y - 9 * unit)
            p.setPen(QPen(QColor(60, 120, 200), 1.2))
            p.setBrush(QColor(140, 195, 250, 220))
            p.drawPath(path)

    def _paint_bubbles(self, p, head: QPointF, now: float) -> None:
        """Perch's words nearest the head, and above them (below, hanging) what the user said."""
        reach = 0.27 * SIZES[self.size_name]          # how far from the head the first bubble starts
        if self.bubble_text and now < self.bubble_until:
            shown = self.bubble_text[: max(0, self._typed(now))]
            if shown:
                reach += self._paint_bubble(p, head, now, shown, reach) + 8
        if now < self.not_for_me_until:          # newer than any "you: ..." (a let-go line is never heard)
            self.not_for_me_at = (self._paint_not_for_me(p, head, reach), QPointF(head))
        elif self.heard_text and now < self.heard_until:
            self._paint_heard(p, head, now, reach)

    def _paint_heard(self, p, head: QPointF, now: float, reach: float) -> None:
        """"you: ..." in grey italic, in a small quiet bubble: what Perch heard, not what Perch says."""
        font = QFont("Segoe UI", 9)
        font.setItalic(True)
        p.setFont(font)
        line = f"you: {self.heard_text}"
        inner = BUBBLE_WIDTH - 40
        full = QFontMetricsF(font).boundingRect(QRectF(0, 0, inner, 1000), Qt.TextFlag.TextWordWrap, line)
        height = min(full.height(), 2 * QFontMetricsF(font).lineSpacing() + 1) + 12
        width = min(inner, max(40.0, full.width())) + 22
        fade = 1.0 if self.heard_until == float("inf") else max(0.0, min(1.0, self.heard_until - now))
        fade = min(fade, min(1.0, (now - self.heard_at) * 6))        # and it fades in
        x = min(max(head.x() - width / 2, 4.0), self.width() - width - 4)
        if self.hanging:
            y = min(self.height() - height - 4.0, head.y() + reach)
        else:
            y = max(4.0, head.y() - reach - height)
        rect = QRectF(x, y, width, height)
        path = QPainterPath()
        path.addRoundedRect(rect, 9, 9)
        p.setOpacity(fade)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(236, 238, 242, 215))
        p.drawPath(path)
        p.setPen(QColor(USER_INK))
        p.drawText(rect.adjusted(11, 6, -11, -6), Qt.TextFlag.TextWordWrap, line)
        p.setOpacity(1.0)

    def _paint_mic_badge(self, p, sprite: QRectF, unit: float) -> None:
        """The mic button, on the outer top corner of the picture. Click it to talk (conversation mode),
        click again to zip Perch's mouth. Dark with a mic when idle, a pulsing red ring while listening,
        a zip line when zipped, three dots while another app has the microphone, crossed when off."""
        r = max(10.0, 15 * unit)
        spot = self._badge_spot(r)
        if spot is not None:                          # against the body, at the shoulder
            c = QPointF(min(max(sprite.left() + spot.x(), r + 2), self.width() - r - 2), sprite.top() + spot.y())
        else:
            toward_left = self.prefix not in ("cornerL", "topL")     # away from the screen's side
            c = QPointF(sprite.left() + r + 6 if toward_left else sprite.right() - r - 6,
                        sprite.bottom() - r - 6 if self.hanging else sprite.top() + r + 6)
        self.mic_rect = QRectF(c.x() - r * 1.15, c.y() - r * 1.15, r * 2.3, r * 2.3)
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        if self.convo and not self.muted:
            pulse = 0.5 + 0.5 * math.sin(self.clock() * 4.0)
            p.setBrush(QColor(229, 72, 77, int(60 + 60 * pulse)))
            p.drawEllipse(c, r * (1.25 + 0.2 * pulse), r * (1.25 + 0.2 * pulse))
            p.setBrush(QColor(229, 72, 77, 235))
        elif self.zipped or self.paused or self.muted:
            p.setBrush(QColor(90, 92, 100, 225))
        else:
            p.setBrush(QColor(38, 40, 48, 205))
        p.drawEllipse(c, r, r)
        ink = QPen(QColor(245, 245, 248), max(1.3, r * 0.13))
        ink.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(ink)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(c.x() - r * 0.2, c.y() - r * 0.58, r * 0.4, r * 0.7), r * 0.2, r * 0.2)
        p.drawArc(QRectF(c.x() - r * 0.40, c.y() - r * 0.38, r * 0.8, r * 0.68), 180 * 16, 180 * 16)
        p.drawLine(QPointF(c.x(), c.y() + r * 0.3), QPointF(c.x(), c.y() + r * 0.55))
        if self.muted:
            p.setPen(QPen(QColor("#e5484d"), max(1.8, r * 0.17), Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(c.x() - r * 0.62, c.y() - r * 0.62), QPointF(c.x() + r * 0.62, c.y() + r * 0.62))
        elif self.zipped:       # a zip across the mic: a line with teeth
            p.setPen(QPen(QColor(245, 245, 248), max(1.2, r * 0.12)))
            for i in range(-3, 4):
                x = c.x() + i * r * 0.22
                d = r * 0.09 * (1 if i % 2 else -1)
                p.drawLine(QPointF(x, c.y() - d), QPointF(x, c.y() + d))
            p.drawLine(QPointF(c.x() - r * 0.66, c.y()), QPointF(c.x() + r * 0.66, c.y()))
        elif self.paused:       # three dots: paused, another app is listening
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(245, 245, 248))
            for i in (-1, 0, 1):
                p.drawEllipse(QPointF(c.x() + i * r * 0.34, c.y() + r * 0.72), r * 0.09, r * 0.09)
        p.restore()

    def _badge_spot(self, r: float) -> QPointF | None:
        """Where the mic button goes in the picture (display pixels): just outside the body at
        shoulder height, on the side away from the screen's edge, touching it (B3). Measured once
        per frame set on its idle frame, so the button stays put while the arms move."""
        prefix = self.prefix
        if prefix not in self.badge_spots:
            spot = None
            frame = self.sprites.frames.get(f"{prefix}_idle")
            if frame is not None:
                ppm = self.sprites.px_per_metre
                down = -1.0 if self.hanging else 1.0              # toward the feet in the picture
                hx, hy = frame.marks.get("head", [0, 0])
                neck = frame.marks.get("neck", [hx, hy + down * 0.07 * ppm])
                h = self.sprites.sizes.get(prefix, (0, 1))[1]
                row = min(max(neck[1] + down * 0.10 * ppm, 0.0), h - 1.0)
                left = prefix not in ("cornerL", "topL")          # away from the screen's side
                try:
                    edge = body_edge(frame.path, row, 0.03 * ppm, left)
                except Exception:  # noqa: BLE001 - no numpy or a bad picture: the old corner spot
                    log.debug("Couldn't measure the body for the mic button", exc_info=True)
                    edge = None
                if edge is not None:
                    spot = (edge * self.scale + (-0.75 if left else 0.75) * r, row * self.scale)
            self.badge_spots[prefix] = spot
        spot = self.badge_spots[prefix]
        return None if spot is None else QPointF(*spot)

    def _paint_zip(self, p, c: QPointF, unit: float, sx: float = 1.0) -> None:
        """A zipped mouth: a little zip across the companion's own mouth (`c`, already on the
        transformed picture), in the companion's accent colour, with its pull tab."""
        size = SIZES[self.size_name]
        half, tooth = 0.028 * size * sx, max(1.5, 0.004 * size)   # covers the whole mouth, corners included
        accent = QColor(self.sprites.accent)
        if not accent.isValid():
            accent = QColor(DEFAULT_ACCENT)
        p.save()
        p.setPen(QPen(QColor(250, 250, 252, 230), max(3.0, 4.2 * unit), Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(c.x() - half, c.y()), QPointF(c.x() + half, c.y()))       # a light rim
        p.setPen(QPen(accent, max(1.6, 2.2 * unit), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(c.x() - half, c.y()), QPointF(c.x() + half, c.y()))
        p.setPen(QPen(accent.darker(150), max(1.0, 1.3 * unit)))
        steps = 7
        for i in range(steps + 1):                   # the teeth
            x = c.x() - half + 2 * half * i / steps
            p.drawLine(QPointF(x, c.y() - tooth), QPointF(x, c.y() + tooth))
        hang = 5 * tooth                             # the pull tab hangs toward the feet
        tab = QRectF(c.x() + half - 1.5 * tooth, c.y() - tooth * 0.5 - hang if self.hanging else c.y() + tooth * 0.5,
                     3 * tooth, hang)
        p.setBrush(accent.lighter(130))
        p.setPen(QPen(accent.darker(150), max(1.0, 1.3 * unit)))
        p.drawRoundedRect(tab, tooth, tooth)
        p.restore()

    def _paint_not_for_me(self, p, head: QPointF, reach: float) -> QRectF:
        """'not for me?' in grey, a small tag in the bubbles' place (above the head, below it when
        hanging, never over the face), for 3 s after a sentence Perch let go. Returns where it went."""
        font = QFont("Segoe UI", 9)
        font.setItalic(True)
        p.save()
        p.setFont(font)
        width, height = 82.0, 22.0
        x = min(max(head.x() - width / 2, 4.0), self.width() - width - 4)
        if self.hanging:
            y = min(self.height() - height - 4.0, head.y() + reach)
        else:
            y = max(4.0, head.y() - reach - height)
        rect = QRectF(x, y, width, height)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(236, 238, 242, 200))
        p.drawRoundedRect(rect, 9, 9)
        p.setPen(QColor(120, 122, 130))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, "not for me?")
        p.restore()
        return rect

    def _paint_bubble(self, p, head: QPointF, now: float, shown: str, reach: float) -> float:
        """Perch's speech bubble, `reach` away from the head. Returns its height."""
        font = QFont("Segoe UI", 10)
        p.setFont(font)
        metrics = QFontMetricsF(font)
        inner = BUBBLE_WIDTH - 24
        full = metrics.boundingRect(QRectF(0, 0, inner, 1000), Qt.TextFlag.TextWordWrap, self.bubble_text)
        height = min(full.height(), BUBBLE_SPACE - 60) + 18
        width = min(inner, max(60.0, full.width())) + 24
        fade = 1.0 if self.bubble_until == float("inf") else max(0.0, min(1.0, (self.bubble_until - now)))
        x = min(max(head.x() - width / 2, 4.0), self.width() - width - 4)
        if self.hanging:                             # below the (upside-down) head
            y = min(self.height() - height - 4.0, head.y() + reach)
        else:
            y = max(4.0, head.y() - reach - height)
        rect = QRectF(x, y, width, height)
        path = QPainterPath()
        path.addRoundedRect(rect, 10, 10)
        tail = QPainterPath()
        tx = min(max(head.x(), x + 18), x + width - 18)
        if self.hanging:
            tail.moveTo(tx - 8, rect.top() + 1)
            tail.lineTo(tx + 2, rect.top() - 12)
            tail.lineTo(tx + 8, rect.top() + 1)
        else:
            tail.moveTo(tx - 8, rect.bottom() - 1)
            tail.lineTo(tx + 2, rect.bottom() + 12)
            tail.lineTo(tx + 8, rect.bottom() - 1)
        path = path.united(tail)
        p.setOpacity(fade)
        p.setPen(QPen(QColor(0, 0, 0, 40), 1))
        p.setBrush(QColor(255, 255, 255, 240))
        p.drawPath(path)
        p.setPen(QColor("#1f1f26"))
        p.drawText(rect.adjusted(12, 9, -12, -9), Qt.TextFlag.TextWordWrap, shown)
        p.setOpacity(1.0)
        return height
