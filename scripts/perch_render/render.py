"""Draw Perch's frames: the pocket from the app icon with two eyes peeking over its edge.

    python scripts\\perch_render\\render.py [--out DIR] [--opacity 0.6] [--sheet]

Writes peek_*.png (Perch on the screen edge) and body_*.png (Perch carried), plus frames.json, to
companions\\perch\\look\\ in the repo: they ship with the pack (red/avatar companion_folder, load_sprites). There is no white square: the
pictures are transparent around Perch, and the whole of Perch is drawn at --opacity, so it sits pale on the
desktop. Shapes and colours come from the icon (D:\\Perch\\perch-icon\\perch-icon.svg, 703x703 units); one
unit is one pixel here. Perch has no mouth: it talks by bobbing its eyes up out of the pocket.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from dataclasses import dataclass, replace
from pathlib import Path

from PIL import Image, ImageFilter
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QGuiApplication, QImage, QPainter, QPainterPath, QPen,
                           QRadialGradient, QLinearGradient, QTransform)

# The crop of the icon's 703x703 canvas that a frame shows: room above the pocket for eyes that pop up.
LEFT, TOP, WIDTH, HEIGHT = 35, 225, 633, 443
PX_PER_METRE = 950          # about 170 px wide at the medium size (red/avatar SIZES)
NAME, VOICE, ACCENT = "Perch", None, "#9aa4b2"
POCKET_TOP = 402            # the pocket's straight top edge, between the two notches
INK = QColor("#141414")


def eye_path(right: bool) -> QPainterPath:
    """The icon's eye shape (#eyeL; #eyeR mirrors it), closed along its bottom chord."""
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


def pocket_path(flat: bool = False) -> QPainterPath:
    """The pocket. flat: square bottom corners down to the picture's edge, for the notch, where that side
    (flipped to the top) sits flush against the top of the screen."""
    p = QPainterPath()
    p.moveTo(45, 351)
    for x, y in ((107, 351), (125, 402), (578, 402), (596, 351), (658, 351)):
        p.lineTo(x, y)
    if flat:
        p.lineTo(658, TOP + HEIGHT)
        p.lineTo(45, TOP + HEIGHT)
    else:
        p.lineTo(658, 573)
        p.arcTo(QRectF(488, 488, 170, 170), 0, -90)    # A85 85 to (573, 658)
        p.lineTo(130, 658)
        p.arcTo(QRectF(45, 488, 170, 170), 270, -90)   # to (45, 573)
    p.closeSubpath()
    return p


EYE_CENTRE = {False: QPointF(232, 362), True: QPointF(471, 362)}
PUPIL = {False: QPointF(234, 371.5), True: QPointF(469, 371.5)}
SHINE = QPointF(24, -25.5)          # the highlight, from the pupil's centre


@dataclass(frozen=True)
class Pose:
    look: tuple[float, float] = (0.0, 0.0)   # pupils moved (x to the screen's right, y down)
    rise: float = 0.0                        # eyes moved up out of the pocket (negative: sunk in)
    scale: float = 1.0                       # eye size
    pupil: float = 46.5                      # pupil radius
    lid: tuple[float, float] | None = None   # upper lid line: y at the outer and inner corner (eye units, before rise)
    closed: str | None = None                # "line": shut; "happy": ^ ^; "squeeze": > <
    blush: bool = False
    tilt: float = 0.0                        # degrees, the whole of Perch (carried)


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
    "laugh": Pose(rise=20, closed="happy", blush=True),
    "laugh_2": Pose(rise=9, closed="happy", blush=True),
    "sad": Pose(look=(0, 12), rise=-6, lid=(362, 330)),
    "sad_talk": Pose(look=(0, 10), rise=3, lid=(362, 330)),
    "angry": Pose(look=(0, 4), lid=(326, 356)),
    "angry_talk": Pose(look=(0, 2), rise=8, lid=(326, 356)),
    "surprised": Pose(rise=26, scale=1.12, pupil=34),
    "shy": Pose(look=(32, 14), rise=-14, lid=(330, 330), blush=True),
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
# The notch (top_*, red/avatar/window.py) shows only the eyes: no sleep, wave, yawn or stretch (2026-12-11).
NOT_AT_THE_NOTCH = {"sleep", "sleepy", "wave_1", "wave_2", "wave_3", "yawn", "stretch", "bored"}
NOTCH_GAZE = 20             # at the notch the pupils sit lower in the eye, looking down at the user
BODY: dict[str, Pose] = {
    "drag_1": Pose(look=(0, 18), rise=10, scale=1.06, pupil=38, tilt=-4),
    "drag_2": Pose(look=(-6, 20), rise=12, scale=1.06, pupil=38, tilt=0),
    "drag_3": Pose(look=(6, 18), rise=10, scale=1.06, pupil=38, tilt=4),
    "drag_fun": Pose(rise=16, closed="happy", blush=True, tilt=-3),
    "drop": Pose(rise=-6, closed="squeeze"),
}


def _pen(width: float, color: QColor = INK) -> QPen:
    pen = QPen(color, width)
    pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    return pen


def _image() -> QImage:
    img = QImage(WIDTH, HEIGHT, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    return img


def _painter(img: QImage) -> QPainter:
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(-LEFT, -TOP)
    return p


def _to_pil(img: QImage) -> Image.Image:
    img = img.convertToFormat(QImage.Format.Format_RGBA8888)
    return Image.frombuffer("RGBA", (img.width(), img.height()), bytes(img.constBits()), "raw", "RGBA", 0, 1)


def _eye_transform(right: bool, pose: Pose) -> QTransform:
    c = EYE_CENTRE[right]
    t = QTransform()
    t.translate(0, -pose.rise)
    t.translate(c.x(), c.y())
    t.scale(pose.scale, pose.scale)
    t.translate(-c.x(), -c.y())
    return t


def _lid_region(right: bool, lid: tuple[float, float]) -> QPainterPath:
    """Everything below the lid line, in eye units (outer corner is the screen side for each eye)."""
    outer_x, inner_x = (100.0, 360.0) if not right else (603.0, 343.0)
    y_outer, y_inner = lid
    slope = (y_inner - y_outer) / (inner_x - outer_x)
    far_l, far_r = (outer_x - 200, inner_x + 200) if not right else (inner_x - 200, outer_x + 200)
    y_at = lambda x: y_outer + slope * (x - outer_x)
    p = QPainterPath()
    p.moveTo(far_l, y_at(far_l))
    p.lineTo(far_r, y_at(far_r))
    p.lineTo(far_r, 700)
    p.lineTo(far_l, 700)
    p.closeSubpath()
    return p


def _draw_open_eye(p: QPainter, right: bool, pose: Pose, flip: bool = False) -> None:
    shape = eye_path(right)
    visible = shape if pose.lid is None else shape.intersected(_lid_region(right, pose.lid))
    p.fillPath(shape, QColor("#2b2b2b"))          # the lid: whatever of the eye the lid covers
    p.save()
    p.setClipPath(visible)
    p.fillPath(shape, QColor("#ffffff"))
    p.restore()
    # The pupil: the icon's radial gradient (lit from the lower left).
    centre = PUPIL[right] + QPointF(*pose.look)
    r = pose.pupil
    # Flipped afterwards (the notch): light it from above now, so it is lit from below once turned over.
    lit_y = centre.y() + (r - 1.6 * r if flip else -r + 1.6 * r)
    grad = QRadialGradient(centre.x() - r + 0.56 * r, lit_y, 1.5 * r)
    for at, colour in ((0, "#767676"), (0.35, "#4a4a4a"), (0.75, "#232323"), (1, "#161616")):
        grad.setColorAt(at, QColor(colour))
    p.save()
    p.setClipPath(visible)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(grad))
    p.drawEllipse(centre, r, r)
    shine = QPointF(SHINE.x(), -SHINE.y()) if flip else SHINE          # top-right once turned over
    s = centre + shine * (r / 46.5)
    p.setBrush(QColor("#fdf9ef"))
    p.drawEllipse(s, 19.5 * r / 46.5, 19.5 * r / 46.5)
    p.restore()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(_pen(13.1))
    p.drawPath(shape)
    if pose.lid is not None:
        # The lid's own line, across the eye.
        p.save()
        p.setClipPath(shape.intersected(_lid_region(right, (pose.lid[0] - 7, pose.lid[1] - 7))))
        p.setPen(_pen(13.1))
        y_outer, y_inner = pose.lid
        x_outer, x_inner = (100.0, 360.0) if not right else (603.0, 343.0)
        p.drawLine(QPointF(x_outer, y_outer), QPointF(x_inner, y_inner))
        p.restore()


def _draw_closed_eye(p: QPainter, right: bool, kind: str, flip: bool = False) -> None:
    c = EYE_CENTRE[right]
    side = 1 if right else -1
    path = QPainterPath()
    if kind == "line":           # a shut eye: a soft downward curve, sitting just over the pocket
        end, bend = (398, 372) if flip else (372, 398)      # drawn upside down when the picture is turned over
        path.moveTo(c.x() - 78, end)
        path.quadTo(c.x(), bend, c.x() + 78, end)
    elif kind == "happy":        # ^ : an upward arc
        end, bend = (318, 388) if flip else (388, 318)
        path.moveTo(c.x() - 74, end)
        path.quadTo(c.x(), bend, c.x() + 74, end)
    else:                        # squeeze: > on the left eye, < on the right
        tip = c.x() - side * 50
        path.moveTo(c.x() + side * 50, 336)
        path.lineTo(tip, 366)
        path.lineTo(c.x() + side * 50, 396)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(_pen(16))
    p.drawPath(path)


def _eye_layer(pose: Pose, flip: bool = False) -> QImage:
    img = _image()
    p = _painter(img)
    for right in (False, True):
        p.save()
        p.setTransform(_eye_transform(right, pose), True)
        if pose.closed:
            _draw_closed_eye(p, right, pose.closed, flip)
        else:
            _draw_open_eye(p, right, pose, flip)
        p.restore()
    p.end()
    return img


def _eye_shading(pose: Pose) -> Image.Image | None:
    """The soft grey inside the eye's rim (the icon's blurred #cfcfcf stroke), as its own layer."""
    if pose.closed:
        return None
    img = _image()
    p = _painter(img)
    for right in (False, True):
        p.save()
        p.setTransform(_eye_transform(right, pose), True)
        p.translate(-4 if right else 4, 7)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#cfcfcf"), 30))
        p.drawPath(eye_path(right))
        p.restore()
    p.end()
    soft = _to_pil(img).filter(ImageFilter.GaussianBlur(9))
    mask = _image()
    p = _painter(mask)
    for right in (False, True):
        p.save()
        p.setTransform(_eye_transform(right, pose), True)
        shape = eye_path(right)
        if pose.lid is not None:
            shape = shape.intersected(_lid_region(right, pose.lid))
        p.fillPath(shape, QColor("#ffffff"))
        p.restore()
    p.end()
    alpha = _to_pil(mask).getchannel("A")
    out = Image.new("RGBA", soft.size, (0, 0, 0, 0))
    out.paste(soft, (0, 0), Image.composite(soft.getchannel("A"), Image.new("L", soft.size, 0), alpha))
    return out


def _pocket_layer(blush: bool, flat: bool = False) -> Image.Image:
    img = _image()
    p = _painter(img)
    pocket = pocket_path(flat)
    p.fillPath(pocket, INK)
    p.save()
    p.setClipPath(pocket)
    # The grey glow along the sides and bottom, and the lighter corners (the icon's glowSide/cornerL/R).
    for cx, cy, r, colour, a in ((50, 660, 150, "#505050", 0.95), (655, 655, 200, "#5e5e5e", 1.0)):
        g = QRadialGradient(cx, cy, r)
        c0, c1 = QColor(colour), QColor(colour)
        c0.setAlphaF(a)
        c1.setAlphaF(0)
        g.setColorAt(0, c0)
        g.setColorAt(1, c1)
        p.fillRect(QRectF(45, 351, 613, 307), QBrush(g))
    p.restore()
    p.end()
    layer = _to_pil(img)
    # Fade the glow in from the top (the icon's pocketMask), so the top edge stays dark: done by laying
    # the plain ink back over the top part with a vertical fade.
    plain = _image()
    p = _painter(plain)
    p.fillPath(pocket, INK)
    p.end()
    plain_pil = _to_pil(plain)
    fade = Image.new("L", (WIDTH, HEIGHT), 0)
    for y in range(HEIGHT):
        t = (y + TOP - 351) / (658 - 351)
        keep_ink = 255 if t < 0 else max(0, int(255 * (1 - min(1.0, t / 0.55)) * 0.8))
        fade.paste(keep_ink, (0, y, WIDTH, y + 1))
    layer.paste(plain_pil, (0, 0), Image.composite(fade, Image.new("L", fade.size, 0), plain_pil.getchannel("A")))
    if blush:
        layer = _blush_over(layer)
    return layer


def _blush_over(layer: Image.Image) -> Image.Image:
    img = _image()
    p = _painter(img)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 140, 160, 90))
    for x in (190, 513):
        p.drawEllipse(QPointF(x, 440), 46, 15)
    p.end()
    blush = _to_pil(img).filter(ImageFilter.GaussianBlur(6))
    return Image.alpha_composite(layer, blush)


def render(pose: Pose, opacity: float, flip: bool = False) -> Image.Image:
    """One frame. flip: Perch at the notch, hanging from the top of the screen with its eyes peeking down:
    drawn upright (pupils lower in the eye, lighting and closed eyes upside down), then turned over."""
    if flip:
        pose = replace(pose, look=(pose.look[0], -pose.look[1] - NOTCH_GAZE))
    frame = _to_pil(_eye_layer(pose, flip))
    shade = _eye_shading(pose)
    if shade is not None:            # the grey only on the white, never over the pupil, shine or rim
        frame = Image.alpha_composite(frame, _shade_under_ink(shade, frame))
    frame = Image.alpha_composite(frame, _pocket_layer(pose.blush, flat=flip))
    if pose.tilt:                    # a little smaller first, so the turned corners stay in the picture
        small = frame.resize((round(WIDTH * 0.93), round(HEIGHT * 0.93)), Image.LANCZOS)
        frame = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        frame.alpha_composite(small, ((WIDTH - small.width) // 2, HEIGHT - small.height))
        frame = frame.rotate(-pose.tilt, resample=Image.BICUBIC, center=(WIDTH / 2, HEIGHT * 0.7))
    if opacity < 1:
        a = frame.getchannel("A").point(lambda v: round(v * opacity))
        frame.putalpha(a)
    if flip:
        frame = frame.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    return frame


def _shade_under_ink(shade: Image.Image, eyes: Image.Image) -> Image.Image:
    """The shading only where the eye layer is near-white (not over the pupil, shine or rim)."""
    rgb = eyes.convert("RGB").convert("L")
    white_only = rgb.point(lambda v: 255 if v > 245 else 0)
    mask = Image.composite(shade.getchannel("A"), Image.new("L", shade.size, 0), white_only)
    out = Image.new("RGBA", shade.size, (0, 0, 0, 0))
    out.paste(shade, (0, 0), mask)
    return out


def head_mark(pose: Pose) -> list[int]:
    """Between the eyes, at the top of the eye shapes: where the marks (zzz, !) go."""
    return [round(351.5 - LEFT), round(305 - pose.rise - TOP)]


def neck_mark() -> list[int]:
    return [round(351.5 - LEFT), round(POCKET_TOP - TOP)]


def write(out: Path, opacity: float, sheet: bool) -> None:
    out.mkdir(parents=True, exist_ok=True)
    meta = {"model": "perch-icon", "name": NAME, "voice": VOICE, "accent": ACCENT, "pxPerMetre": PX_PER_METRE,
            "opacity": opacity, "sets": {}}
    pictures = []
    notch = {k: v for k, v in POSES.items() if k not in NOT_AT_THE_NOTCH}
    # "body" (carried, dropped) is not drawn: Perch has no drag effects now (2026-12-11); BODY stays for later.
    for set_name, poses in (("peek", POSES), ("top", notch)):
        frames = []
        for pose_name, pose in poses.items():
            name = f"{set_name}_{pose_name}"
            img = render(pose, opacity, flip=set_name == "top")
            img.save(out / f"{name}.png", optimize=True)
            pictures.append((name, img))
            frames.append({"name": name, "state": pose_name, "emotion": None,
                           "marks": {"head": head_mark(pose), "neck": neck_mark()}})
        meta["sets"][set_name] = {"size": [WIDTH, HEIGHT], "frames": frames}
    (out / "frames.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    if sheet:
        cols = 6
        rows = math.ceil(len(pictures) / cols)
        tw, th = WIDTH // 2, HEIGHT // 2
        board = Image.new("RGBA", (cols * tw, rows * th), (60, 90, 140, 255))   # a desktop-ish blue
        for i, (_, img) in enumerate(pictures):
            board.alpha_composite(img.resize((tw, th), Image.LANCZOS), ((i % cols) * tw, (i // cols) * th))
        board.save(out / "sheet.png")
    print(f"{len(pictures)} frames -> {out}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[2] / "companions" / "perch" / "look")
    ap.add_argument("--opacity", type=float, default=0.6)
    ap.add_argument("--sheet", action="store_true", help="also write sheet.png, every frame on a blue backdrop")
    args = ap.parse_args(argv)
    if not 0.1 <= args.opacity <= 1.0:
        ap.error("--opacity must be between 0.1 and 1")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])   # noqa: F841 - QPainter needs it
    write(args.out, args.opacity, args.sheet)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
