"""The companion's pictures, scaled for the screen and shared by every window."""

from __future__ import annotations

from pathlib import Path
from typing import Callable
from . import Sprites, WINDOW_SETS


# Pictures, scaled for the screen, shared by every window: a companion seen before, or preloaded, comes
# back without reading a file (switching in well under 1 s). (path, px per metre, dpr) -> QPixmap.
_PIXMAPS: dict[tuple[str, float, float], object] = {}


def _pixmap(path: Path, scale: float, dpr: float):
    """The picture at `path`, scaled by `scale` for a screen with `dpr`, from the cache or the disk."""
    key = (str(path), round(scale, 6), dpr)
    pm = _PIXMAPS.get(key)
    if pm is None:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QPixmap
        pm = QPixmap(str(path))
        if not pm.isNull():
            pm = pm.scaled(round(pm.width() * scale * dpr), round(pm.height() * scale * dpr),
                           Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            pm.setDevicePixelRatio(dpr)
        _PIXMAPS[key] = pm
    return pm


def forget_pixmaps(keep: Callable[[tuple], bool]) -> None:
    """Drop the cached pictures `keep` says no to (another size, a companion that isn't preloaded)."""
    for key in [k for k in _PIXMAPS if not keep(k)]:
        del _PIXMAPS[key]


class Frames:
    """A companion's pictures for the window: name -> QPixmap, loaded on first use (from the cache)."""

    def __init__(self, sprites: Sprites, scale: float, dpr: float):
        self.sprites, self.scale, self.dpr = sprites, scale, dpr

    def __contains__(self, name: str) -> bool:
        frame = self.sprites.frames.get(name)
        return frame is not None and frame.set in WINDOW_SETS

    def get(self, name: str, default=None):
        if name not in self:
            return default
        pm = _pixmap(self.sprites.frames[name].path, self.scale, self.dpr)
        return default if pm.isNull() else pm

    def __getitem__(self, name: str):
        pm = self.get(name)
        if pm is None:
            raise KeyError(name)
        return pm

    def loaded(self, name: str) -> bool:
        return (str(self.sprites.frames[name].path), round(self.scale, 6), self.dpr) in _PIXMAPS
