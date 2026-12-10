"""Shared Perch application icon for Qt windows and the system tray."""

from __future__ import annotations

from pathlib import Path


ICON_PNG = Path(__file__).with_name("assets") / "perch-icon.png"


def set_application_icon(app) -> None:
    """Set the icon used by Perch's Qt windows and taskbar entry."""
    from PySide6.QtGui import QIcon

    app.setWindowIcon(QIcon(str(ICON_PNG)))
