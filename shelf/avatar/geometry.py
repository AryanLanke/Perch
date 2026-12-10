"""Shapes on the screen: where a body's edge is, the carry box, full-screen checks."""

from __future__ import annotations

import functools
import math
from pathlib import Path
from .tuning import MAX_SWING, STRETCH


def body_edge(path: Path, row: float, band: float, left: bool) -> float | None:
    """The outermost opaque column of a picture (its pixels) within `band` rows of `row`, on the left or
    the right; None if that band is empty."""
    import numpy as np
    from PySide6.QtGui import QImage
    image = QImage(str(path))
    if image.isNull():
        return None
    image = image.convertToFormat(QImage.Format.Format_RGBA8888)
    raw = np.frombuffer(image.constBits(), np.uint8, count=image.sizeInBytes())
    alpha = raw.reshape(image.height(), image.bytesPerLine())[:, : image.width() * 4][:, 3::4]
    top = max(0, int(row - band))
    bottom = min(image.height(), int(row + band) + 1)
    cols = np.flatnonzero((alpha[top:bottom] > 60).any(axis=0))
    if cols.size == 0:
        return None
    return float(cols.min() if left else cols.max())


@functools.lru_cache(maxsize=32)
def carry_box(width: float, height: float, grab_x: float, grab_y: float) -> tuple[float, float, float, float]:
    """Where a carried picture (width x height, held at grab) can reach, around the grab point, while it
    swings up to MAX_SWING either way and stretches as much as STRETCH: (left, top, right, bottom)."""
    corners = [(-grab_x, -grab_y), (width - grab_x, -grab_y), (-grab_x, height - grab_y),
               (width - grab_x, height - grab_y)]
    xs, ys = [], []
    for degrees in range(-int(MAX_SWING), int(MAX_SWING) + 1):
        a = math.radians(degrees)
        cos, sin = math.cos(a), math.sin(a)
        for s in STRETCH + (0.0,):
            sx, sy = 1 - s * 0.5, 1 + s
            for x, y in corners:
                x, y = x * sx, y * sy
                xs.append(x * cos - y * sin)
                ys.append(x * sin + y * cos)
    return min(xs), min(ys), max(xs), max(ys)


def fullscreen_app_in_front() -> bool:
    """True when the companion should stay out of the way: a game in front (even windowed), or any
    window covering its whole monitor (a video, a presentation). red.windows.foreground_app() decides."""
    try:
        from ..windows import foreground_app
        app = foreground_app()
        return app.full_screen or app.kind == "game"
    except Exception:  # noqa: BLE001 - not Windows, or the call failed: never hide by mistake
        return False
