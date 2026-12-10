"""Perch's eyes, drawn live with QPainter (the window at the notch) and by scripts/perch_render/render.py.

Shapes and colours come from the app icon (D:\\Perch\\perch-icon\\perch-icon.svg, 703x703 units). Drawing
them live, not from pictures, lets every number of a pose glide to the next one: the pupils slide, the lids
lower, the eyes pop up out of the pocket and sink back in (since 2026-12-11).

Coordinates are the icon's units. A Pose is a set of numbers; `blend()` moves one pose toward another.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

# The icon's eyes (#eyeL, #eyeR): centres, pupils, the highlight from the pupil's centre.
EYE_CENTRE = {False: (232.0, 362.0), True: (471.0, 362.0)}
PUPIL = {False: (234.0, 371.5), True: (469.0, 371.5)}
SHINE = (24.0, -25.5)
EYE_TOP = 305.0               # the top of an eye at rise 0, scale 1
POCKET_RIM = 402.0            # the pocket's straight top edge, between the two raised corners
OPEN_LID = 280.0              # a lid line this high covers nothing: the eye is fully open
INK = "#141414"
LID = "#2b2b2b"                # a lid in the pictures (peek_*): dark
SOFT_LID = "#c9ced6"           # a lid at the notch: pale like the eye, so a blink never looks like the eye going out


@dataclass(frozen=True)
class Pose:
    look: tuple[float, float] = (0.0, 0.0)   # pupils moved (x to the screen's right, y down)
    rise: float = 0.0                        # eyes moved up out of the pocket (negative: sunk in)
    scale: float = 1.0                       # eye size
    pupil: float = 46.5                      # pupil radius
    lid: tuple[float, float] | None = None   # upper lid line: y at the outer and inner corner (eye units)
    closed: str | None = None                # "line": shut; "happy": ^ ^; "squeeze": > <
    blush: float = 0.0                       # 0..1 (a bool in the pose table)
    tilt: float = 0.0                        # degrees, the whole of Perch (carried; pictures only)


IDLE = Pose()
HALF = (346.0, 346.0)
POSES: dict[str, Pose] = {
    "idle": IDLE,
    "idle_blink": Pose(closed="line"),
    "look_left": Pose(look=(-40, -2)),
    "look_right": Pose(look=(40, -2)),
    "look_up": Pose(look=(-6, -26), rise=6),
    "listen": Pose(look=(0, -10), rise=14, scale=1.04),
    "listen_blink": Pose(rise=14, closed="line"),
    "think": Pose(look=(-28, -24), rise=4, lid=(338, 338)),
    "think_blink": Pose(rise=4, closed="line"),
    "talk_1": Pose(rise=7, look=(0, -4)),
    "talk_2": Pose(rise=15, look=(0, -6)),
    "talk_3": Pose(rise=21, look=(0, -8), scale=1.05),
    "happy": Pose(rise=6, closed="happy"),
    "happy_talk_1": Pose(rise=13, closed="happy"),
    "happy_talk_2": Pose(rise=19, closed="happy"),
    "laugh": Pose(rise=20, closed="happy", blush=1.0),
    "laugh_2": Pose(rise=9, closed="happy", blush=1.0),
    "sad": Pose(look=(0, 12), rise=-6, lid=(362, 330)),
    "sad_talk": Pose(look=(0, 10), rise=3, lid=(362, 330)),
    "angry": Pose(look=(0, 4), lid=(326, 356)),
    "angry_talk": Pose(look=(0, 2), rise=8, lid=(326, 356)),
    "surprised": Pose(rise=26, scale=1.12, pupil=34),
    "shy": Pose(look=(32, 14), rise=-14, lid=(330, 330), blush=1.0),
    "sleep": Pose(rise=-18, closed="line"),
    "sleepy": Pose(rise=-8, lid=(366, 366), look=(0, 8)),
    "notice": Pose(rise=22, scale=1.08, pupil=40, look=(0, -6)),
    "wave_1": Pose(rise=10, closed="happy"),
    "wave_2": Pose(rise=22, closed="happy"),
    "wave_3": Pose(rise=14, closed="happy"),
    "yawn": Pose(rise=8, closed="squeeze"),
    "stretch": Pose(rise=30, look=(-4, -24), scale=1.04),
    "bored": Pose(look=(36, 6), lid=HALF),
}


def _lid(pose: Pose) -> tuple[float, float]:
    return pose.lid if pose.lid is not None else (OPEN_LID, OPEN_LID)


def blend(now: Pose, target: Pose, k: float) -> Pose:
    """`now` moved the fraction k (0..1) of the way to `target`. Closed eyes and tilt switch at once."""
    def mix(a: float, b: float) -> float:
        return a + (b - a) * k
    lid_a, lid_b = _lid(now), _lid(target)
    return Pose(look=(mix(now.look[0], target.look[0]), mix(now.look[1], target.look[1])),
                rise=mix(now.rise, target.rise), scale=mix(now.scale, target.scale),
                pupil=mix(now.pupil, target.pupil), lid=(mix(lid_a[0], lid_b[0]), mix(lid_a[1], lid_b[1])),
                closed=target.closed, blush=mix(now.blush, target.blush), tilt=target.tilt)


def settled(a: Pose, b: Pose, eps: float = 0.3) -> bool:
    """True when nothing of `a` is visibly away from `b`."""
    la, lb = _lid(a), _lid(b)
    pairs = ((a.look[0], b.look[0]), (a.look[1], b.look[1]), (a.rise, b.rise), (a.scale * 100, b.scale * 100),
             (a.pupil, b.pupil), (la[0], lb[0]), (la[1], lb[1]), (a.blush * 100, b.blush * 100))
    return a.closed == b.closed and all(abs(x - y) < eps for x, y in pairs)


# --------------------------------------------------------------------------
# Drawing (Qt is imported inside, so the module loads without it)
# --------------------------------------------------------------------------

def eye_path(right: bool):
    """The icon's eye shape (#eyeL; #eyeR mirrors it), closed along its bottom chord."""
    from PySide6.QtGui import QPainterPath
    p = QPainterPath()
    if not right:
        p.moveTo(175.1, 405.8)
        p.quadTo(148.3, 385.8, 135.2, 340.8)
        p.cubicTo(163, 314.5, 190.8, 305.1, 222.7, 305.1)
        p.cubicTo(285.1, 305.1, 323.2, 361.8, 326.4, 413.6)
    else:
        p.moveTo(527.9, 405.8)
        p.quadTo(554.7, 385.8, 567.8, 340.8)
        p.cubicTo(540, 314.5, 512.2, 305.1, 480.3, 305.1)
        p.cubicTo(417.9, 305.1, 379.8, 361.8, 376.6, 413.6)
    p.closeSubpath()
    return p


def pocket_path(tab_top: float = 351.0):
    """The pocket. Its two raised corners reach up to `tab_top` (351 in the icon; higher at the notch, so
    the eyes fit between them under the screen's top edge)."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QPainterPath
    p = QPainterPath()
    p.moveTo(45, tab_top)
    for x, y in ((107, tab_top), (125, POCKET_RIM), (578, POCKET_RIM), (596, tab_top), (658, tab_top)):
        p.lineTo(x, y)
    p.lineTo(658, 573)
    p.arcTo(QRectF(488, 488, 170, 170), 0, -90)    # A85 85 to (573, 658)
    p.lineTo(130, 658)
    p.arcTo(QRectF(45, 488, 170, 170), 270, -90)   # to (45, 573)
    p.closeSubpath()
    return p


def _pen(width: float, color=INK):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QPen
    pen = QPen(QColor(color), width)
    pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    return pen


def _eye_transform(right: bool, pose: Pose):
    from PySide6.QtGui import QTransform
    cx, cy = EYE_CENTRE[right]
    t = QTransform()
    t.translate(0, -pose.rise)
    t.translate(cx, cy)
    t.scale(pose.scale, pose.scale)
    t.translate(-cx, -cy)
    return t


def _lid_region(right: bool, lid: tuple[float, float]):
    """Everything below the lid line, in eye units (the outer corner is the screen side for each eye)."""
    from PySide6.QtGui import QPainterPath
    outer_x, inner_x = (100.0, 360.0) if not right else (603.0, 343.0)
    y_outer, y_inner = lid
    slope = (y_inner - y_outer) / (inner_x - outer_x)
    far_l, far_r = (outer_x - 200, inner_x + 200) if not right else (inner_x - 200, outer_x + 200)
    p = QPainterPath()
    p.moveTo(far_l, y_outer + slope * (far_l - outer_x))
    p.lineTo(far_r, y_outer + slope * (far_r - outer_x))
    p.lineTo(far_r, 700)
    p.lineTo(far_l, 700)
    p.closeSubpath()
    return p


def _open_eye(p, right: bool, pose: Pose, lid_colour: str = LID) -> None:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QBrush, QColor, QRadialGradient
    shape = eye_path(right)
    lid = _lid(pose)
    covered = lid[0] > EYE_TOP - 8 or lid[1] > EYE_TOP - 8
    visible = shape.intersected(_lid_region(right, lid)) if covered else shape
    if covered:
        p.fillPath(shape, QColor(lid_colour))       # the lid: whatever of the eye the lid covers
    p.save()
    p.setClipPath(visible)
    p.fillPath(shape, QColor("#ffffff"))
    # The pupil: the icon's radial gradient (lit from the lower left).
    cx, cy = PUPIL[right]
    centre = QPointF(cx + pose.look[0], cy + pose.look[1])
    r = pose.pupil
    grad = QRadialGradient(centre.x() - r + 0.56 * r, centre.y() - r + 1.6 * r, 1.5 * r)
    for at, colour in ((0, "#767676"), (0.35, "#4a4a4a"), (0.75, "#232323"), (1, "#161616")):
        grad.setColorAt(at, QColor(colour))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(grad))
    p.drawEllipse(centre, r, r)
    s = centre + QPointF(*SHINE) * (r / 46.5)
    p.setBrush(QColor("#fdf9ef"))
    p.drawEllipse(s, 19.5 * r / 46.5, 19.5 * r / 46.5)
    p.restore()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(_pen(13.1))
    p.drawPath(shape)
    if covered:                                     # the lid's own line, across the eye
        p.save()
        p.setClipPath(shape.intersected(_lid_region(right, (lid[0] - 7, lid[1] - 7))))
        p.setPen(_pen(13.1))
        x_outer, x_inner = (100.0, 360.0) if not right else (603.0, 343.0)
        p.drawLine(QPointF(x_outer, lid[0]), QPointF(x_inner, lid[1]))
        p.restore()


def _closed_eye(p, right: bool, kind: str) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPainterPath
    cx, _ = EYE_CENTRE[right]
    side = 1 if right else -1
    path = QPainterPath()
    if kind == "line":           # a shut eye: a soft downward curve, sitting just over the pocket
        path.moveTo(cx - 78, 372)
        path.quadTo(cx, 398, cx + 78, 372)
    elif kind == "happy":        # ^ : an upward arc
        path.moveTo(cx - 74, 388)
        path.quadTo(cx, 318, cx + 74, 388)
    else:                        # squeeze: > on the left eye, < on the right
        path.moveTo(cx + side * 50, 336)
        path.lineTo(cx - side * 50, 366)
        path.lineTo(cx + side * 50, 396)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(_pen(16))
    p.drawPath(path)


def draw_eyes(p, pose: Pose, lid_colour: str = LID) -> None:
    """Both eyes for `pose`, in icon units, on a painter with antialiasing on."""
    for right in (False, True):
        p.save()
        p.setTransform(_eye_transform(right, pose), True)
        if pose.closed:
            _closed_eye(p, right, pose.closed)
        else:
            _open_eye(p, right, pose, lid_colour)
        p.restore()


def draw_blush(p, amount: float) -> None:
    """Pink cheeks on the pocket, under the eyes (amount 0..1)."""
    if amount <= 0.01:
        return
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QBrush, QColor, QRadialGradient
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    for x in (190.0, 513.0):
        g = QRadialGradient(QPointF(x, 440), 52)
        c0, c1 = QColor(255, 140, 160, round(110 * amount)), QColor(255, 140, 160, 0)
        g.setColorAt(0, c0)
        g.setColorAt(1, c1)
        p.setBrush(QBrush(g))
        p.save()
        p.translate(x, 440)
        p.scale(1, 0.33)
        p.translate(-x, -440)
        p.drawEllipse(QPointF(x, 440), 52, 52)
        p.restore()
    p.restore()


__all__ = ["Pose", "POSES", "IDLE", "blend", "settled", "draw_eyes", "draw_blush", "eye_path", "pocket_path",
           "EYE_CENTRE", "PUPIL", "SHINE", "EYE_TOP", "POCKET_RIM", "replace"]
