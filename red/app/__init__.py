"""The Perch app: a PySide6 window for setup and settings.

    python -m red app

It reads the same RED_HOME\\config\\.env as Perch and saves your changes there,
leaving comments and keys it doesn't manage alone.
"""

from __future__ import annotations

import sys
from typing import Callable


def main(settings=None, *, run: Callable | None = None) -> int:
    """Open the app. `run(window)` replaces the Qt event loop (for tests)."""
    try:
        from PySide6.QtWidgets import QApplication

        from red.app_icon import set_application_icon
        from .main_window import MainWindow
    except ImportError as e:
        print(f"The Perch app needs PySide6 ({e}). Install it with: "
              f"pip install PySide6-Essentials==6.11.3", file=sys.stderr)
        return 1
    if settings is None:
        from red.config import load_settings
        settings = load_settings()
    app = QApplication.instance() or QApplication(sys.argv[:1])
    set_application_icon(app)
    if run is not None:
        return run(MainWindow(settings))
    from .single import SingleInstance
    opened: list = []
    single = SingleInstance(settings.home, lambda: opened and show_window(opened[0]))
    if not single.claim():                         # one is open already: it was told to come to the front
        print("Perch's settings are already open; brought them to the front.")
        return 0
    window = MainWindow(settings)
    opened.append(window)
    window.show()
    code = app.exec()
    single.close()
    return code


def show_window(window) -> None:
    """Bring an open app window to the front, un-minimised."""
    from PySide6.QtCore import Qt
    window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized | Qt.WindowState.WindowActive)
    window.show()
    window.raise_()
    window.activateWindow()
