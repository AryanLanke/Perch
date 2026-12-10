"""The status card: a small frosted window with the state and its words."""

from __future__ import annotations

import functools
from .overlay_base import HIDE_AFTER_IDLE_SECONDS, LABELS, Overlay, _check_state, _clean


# Dot colour for each state (dark-background friendly).
COLORS = {
    "idle": "#8b8d98",
    "listening": "#e5484d",   # a red dot reads as "recording"
    "thinking": "#8e8cff",
    "confirm": "#3e9bff",
    "speaking": "#30a46c",
    "error": "#f5a524",
}


WIDTH = 360            # pixels (Qt scales for high DPI)


MARGIN = 24            # pixels from the screen edges


# --------------------------------------------------------------------------
# Qt window
# --------------------------------------------------------------------------

@functools.cache
def _window_class():
    """Build the Qt window class. Imported lazily so Perch runs without PySide6."""
    from PySide6.QtCore import QRectF, Qt, QTimer, Signal, Slot
    from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen
    from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

    class Dot(QWidget):
        def __init__(self, parent=None):
            super().__init__(parent)
            self.setFixedSize(12, 12)
            self.color = QColor(COLORS["idle"])

        def paintEvent(self, event):  # noqa: N802 (Qt name)
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self.color)
            p.drawEllipse(self.rect().adjusted(1, 1, -1, -1))

    class OverlayWindow(QWidget):
        # Emitted from any thread; delivered on the Qt thread (queued).
        requested = Signal(str, str)
        # Emitted by the worker thread when it's done, to quit the app.
        finished = Signal()

        def __init__(self, hide_after: float = HIDE_AFTER_IDLE_SECONDS):
            flags = (Qt.WindowType.FramelessWindowHint
                     | Qt.WindowType.WindowStaysOnTopHint
                     | Qt.WindowType.Tool                     # no taskbar button
                     | Qt.WindowType.WindowDoesNotAcceptFocus
                     | Qt.WindowType.WindowTransparentForInput)
            super().__init__(None, flags)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.setWindowTitle("Perch")
            self.setFixedWidth(WIDTH)

            self.state = "idle"
            self.text = ""
            self.hide_after = hide_after

            self.dot = Dot(self)
            self.title = QLabel(self)
            self.title.setStyleSheet("color: #f2f2f5; font-size: 11pt; font-weight: 600;")
            self.body = QLabel(self)
            self.body.setWordWrap(True)
            self.body.setTextFormat(Qt.TextFormat.PlainText)
            self.body.setStyleSheet("color: #c9cad1; font-size: 10pt;")

            text_col = QVBoxLayout()
            text_col.setContentsMargins(0, 0, 0, 0)
            text_col.setSpacing(2)
            text_col.addWidget(self.title)
            text_col.addWidget(self.body)
            text_col.addStretch(1)

            row = QHBoxLayout(self)
            row.setContentsMargins(16, 12, 16, 12)
            row.setSpacing(10)
            row.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignTop)
            row.addLayout(text_col, 1)
            # Keep the dot level with the title's first line.
            self.dot.setContentsMargins(0, 4, 0, 0)

            self.hide_timer = QTimer(self)
            self.hide_timer.setSingleShot(True)
            self.hide_timer.timeout.connect(self.hide)

            self.requested.connect(self.apply, Qt.ConnectionType.QueuedConnection)
            self.apply("idle", "")

        def paintEvent(self, event):  # noqa: N802 (Qt name)
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(QColor(255, 255, 255, 36), 1))
            p.setBrush(QColor(22, 22, 28, 228))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 14, 14)

        @Slot(str, str)
        def apply(self, state: str, text: str) -> None:
            self.state, self.text = state, text
            self.title.setText(LABELS[state])
            self.body.setText(text)
            self.body.setVisible(bool(text))
            self.dot.color = QColor(COLORS[state])
            self.dot.update()
            # Word-wrapped labels need height-for-width; adjustSize() gets it wrong.
            self.layout().activate()
            self.setFixedHeight(max(self.layout().totalHeightForWidth(WIDTH),
                                    self.layout().totalMinimumSize().height()))
            self.place()

            if state == "idle":
                if text and not self.isVisible():
                    self.show()
                if self.isVisible():
                    self.hide_timer.start(int(self.hide_after * 1000))
            else:
                self.hide_timer.stop()
                if not self.isVisible():
                    self.show()
                self.update()

        def place(self) -> None:
            screen = QGuiApplication.primaryScreen()
            if screen is None:
                return
            area = screen.availableGeometry()   # leaves the taskbar uncovered
            self.move(area.x() + area.width() - self.width() - MARGIN,
                      area.y() + area.height() - self.height() - MARGIN)

    return OverlayWindow


class QtOverlay(Overlay):
    """The real overlay window. Create it on the Qt thread after QApplication."""

    def __init__(self, hide_after: float = HIDE_AFTER_IDLE_SECONDS):
        self.window = _window_class()(hide_after)
        self._closed = False

    def set_state(self, state: str, text: str = "") -> None:
        _check_state(state)
        if self._closed:
            return
        try:
            self.window.requested.emit(state, _clean(text))
        except RuntimeError:     # the window was already deleted at shutdown
            self._closed = True

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self.window.hide_timer.stop()
            self.window.close()
