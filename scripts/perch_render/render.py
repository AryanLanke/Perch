"""Draw Perch's pictures: the pocket from the app icon with two eyes peeking over its edge.

    python scripts\\perch_render\\render.py [--out DIR] [--opacity 0.6] [--sheet]

Writes to companions\\perch\\look\\ in the repo (they ship with the pack: red/avatar companion_folder,
load_sprites):
- peek_*.png: Perch in each pose, at --opacity (the Companions page shows peek_idle; a companion window
  without a notch pocket falls back to them);
- notch_pocket.png: the pocket alone, upright, with its two raised corners taller so the eyes fit between
  them under the top edge of the screen, at full opacity. The window at the notch (red/avatar/window.py)
  draws the eyes live behind it (red/avatar/perch_draw.py) and lays the whole at --opacity;
- frames.json, with a "notch" block that says where the pocket picture sits in icon units.

There is no white square: everything is transparent around Perch. Shapes and colours come from the icon
(D:\\Perch\\perch-icon\\perch-icon.svg, 703x703 units); one unit is one pixel here. Perch has no mouth: it
talks by bobbing its eyes up out of the pocket. The eye drawing is shared with the window (perch_draw).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))       # the repo, for red.avatar.perch_draw

from PIL import Image, ImageFilter  # noqa: E402
from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QBrush, QColor, QGuiApplication, QImage, QPainter, QPen, QRadialGradient  # noqa: E402

from red.avatar.perch_draw import (POSES, POCKET_RIM, Pose, _eye_transform, _lid_region,  # noqa: E402
                                   draw_eyes, eye_path, pocket_path)

# The crop of the icon's 703x703 canvas that a peek frame shows: room above the pocket for eyes that pop up.
LEFT, TOP, WIDTH, HEIGHT = 35, 225, 633, 443
PX_PER_METRE = 950
NAME, VOICE, ACCENT = "Perch", None, "#9aa4b2"
INK = QColor("#141414")
# At the notch (2026-12-11): the raised corners reach up to NOTCH_TOP, which is the top edge of the screen;
# the picture runs from there to just under the pocket's bottom.
NOTCH_TOP, NOTCH_BOTTOM = 280, 662
POCKET_TOP = POCKET_RIM


def _image(height: int = HEIGHT) -> QImage:
    img = QImage(WIDTH, height, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    return img


def _painter(img: QImage, top: int = TOP) -> QPainter:
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(-LEFT, -top)
    return p


def _to_pil(img: QImage) -> Image.Image:
    img = img.convertToFormat(QImage.Format.Format_RGBA8888)
    return Image.frombuffer("RGBA", (img.width(), img.height()), bytes(img.constBits()), "raw", "RGBA", 0, 1)


def _eye_layer(pose: Pose) -> QImage:
    img = _image()
    p = _painter(img)
    draw_eyes(p, pose)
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


def _pocket_layer(blush: bool, tab_top: float = 351, top: int = TOP, height: int = HEIGHT) -> Image.Image:
    img = _image(height)
    p = _painter(img, top)
    pocket = pocket_path(tab_top)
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
        p.fillRect(QRectF(45, tab_top, 613, 658 - tab_top), QBrush(g))
    p.restore()
    p.end()
    layer = _to_pil(img)
    # Fade the glow in from the top (the icon's pocketMask), so the top edge stays dark: done by laying
    # the plain ink back over the top part with a vertical fade.
    plain = _image(height)
    p = _painter(plain, top)
    p.fillPath(pocket, INK)
    p.end()
    plain_pil = _to_pil(plain)
    fade = Image.new("L", (WIDTH, height), 0)
    for y in range(height):
        t = (y + top - 351) / (658 - 351)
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


def render(pose: Pose, opacity: float) -> Image.Image:
    """One peek frame."""
    frame = _to_pil(_eye_layer(pose))
    shade = _eye_shading(pose)
    if shade is not None:            # the grey only on the white, never over the pupil, shine or rim
        frame = Image.alpha_composite(frame, _shade_under_ink(shade, frame))
    frame = Image.alpha_composite(frame, _pocket_layer(bool(pose.blush)))
    if pose.tilt:                    # a little smaller first, so the turned corners stay in the picture
        small = frame.resize((round(WIDTH * 0.93), round(HEIGHT * 0.93)), Image.LANCZOS)
        frame = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        frame.alpha_composite(small, ((WIDTH - small.width) // 2, HEIGHT - small.height))
        frame = frame.rotate(-pose.tilt, resample=Image.BICUBIC, center=(WIDTH / 2, HEIGHT * 0.7))
    if opacity < 1:
        a = frame.getchannel("A").point(lambda v: round(v * opacity))
        frame.putalpha(a)
    return frame


def notch_pocket() -> Image.Image:
    """The pocket alone for the notch: taller raised corners, full opacity (the window fades the whole)."""
    return _pocket_layer(False, tab_top=NOTCH_TOP, top=NOTCH_TOP, height=NOTCH_BOTTOM - NOTCH_TOP)


def _shade_under_ink(shade: Image.Image, eyes: Image.Image) -> Image.Image:
    """The shading only where the eye layer is near-white (not over the pupil, shine or rim)."""
    rgb = eyes.convert("RGB").convert("L")
    white_only = rgb.point(lambda v: 255 if v > 245 else 0)
    mask = Image.composite(shade.getchannel("A"), Image.new("L", shade.size, 0), white_only)
    out = Image.new("RGBA", shade.size, (0, 0, 0, 0))
    out.paste(shade, (0, 0), mask)
    return out


def head_mark(pose: Pose) -> list[int]:
    """Between the eyes, at the top of the eye shapes."""
    return [round(351.5 - LEFT), round(305 - pose.rise - TOP)]


def neck_mark() -> list[int]:
    return [round(351.5 - LEFT), round(POCKET_TOP - TOP)]


def write(out: Path, opacity: float, sheet: bool) -> None:
    out.mkdir(parents=True, exist_ok=True)
    meta = {"model": "perch-icon", "name": NAME, "voice": VOICE, "accent": ACCENT, "pxPerMetre": PX_PER_METRE,
            "opacity": opacity, "sets": {},
            "notch": {"pocket": "notch_pocket.png", "left": LEFT, "top": NOTCH_TOP,
                      "size": [WIDTH, NOTCH_BOTTOM - NOTCH_TOP]}}
    pictures = []
    # Only the peek set: the notch draws its eyes live, and Perch has no drag pictures now (2026-12-11).
    frames = []
    for pose_name, pose in POSES.items():
        name = f"peek_{pose_name}"
        img = render(pose, opacity)
        img.save(out / f"{name}.png", optimize=True)
        pictures.append((name, img))
        frames.append({"name": name, "state": pose_name, "emotion": None,
                       "marks": {"head": head_mark(pose), "neck": neck_mark()}})
    meta["sets"]["peek"] = {"size": [WIDTH, HEIGHT], "frames": frames}
    pocket = notch_pocket()
    pocket.save(out / "notch_pocket.png", optimize=True)
    (out / "frames.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    if sheet:
        cols = 6
        rows = math.ceil(len(pictures) / cols)
        tw, th = WIDTH // 2, HEIGHT // 2
        board = Image.new("RGBA", (cols * tw, rows * th), (60, 90, 140, 255))   # a desktop-ish blue
        for i, (_, img) in enumerate(pictures):
            board.alpha_composite(img.resize((tw, th), Image.LANCZOS), ((i % cols) * tw, (i // cols) * th))
        board.save(out / "sheet.png")
    print(f"{len(pictures)} frames and the notch pocket -> {out}")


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
