"""The settings pages about this PC: hardware check and model status."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame
from PySide6.QtWidgets import QGridLayout
from PySide6.QtWidgets import QHBoxLayout
from PySide6.QtWidgets import QLabel
from PySide6.QtWidgets import QPushButton
from PySide6.QtWidgets import QScrollArea
from PySide6.QtWidgets import QVBoxLayout
from PySide6.QtWidgets import QWidget
from red.config import Settings
from . import status
from .widgets import _clear, _hint, _title


STATE_COLORS = {"ready": "#2e7d32", "missing": "#b26a00", "unknown": "#6b6b6b", "off": "#6b6b6b"}


# --- pages ---------------------------------------------------------------------------

class HardwareCheckPage(QWidget):
    """What this PC has, and the model Perch would pick for it."""

    NAMES = ("CPU", "GPU", "VRAM", "RAM", "Perch's pick", "Tier")

    def __init__(self, *, hardware=None, home=None, parent=None):
        super().__init__(parent)
        self._rows = hardware or (lambda: status.hardware_rows(home=home))
        layout = QVBoxLayout(self)
        layout.addWidget(_title("Hardware Check"))
        layout.addWidget(_hint("Perch only looks here. Nothing is installed or changed."))
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(10)
        self.values: dict[str, QLabel] = {}
        for row, name in enumerate(self.NAMES):
            grid.addWidget(QLabel(name), row, 0, Qt.AlignmentFlag.AlignTop)
            value = QLabel("...")
            value.setWordWrap(True)
            grid.addWidget(value, row, 1)
            self.values[name] = value
        layout.addLayout(grid)
        self.refresh_button = QPushButton("Check again")
        self.refresh_button.clicked.connect(self.refresh)
        layout.addWidget(self.refresh_button, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addStretch(1)
        self.refresh()

    def refresh(self) -> None:
        try:
            rows = dict(self._rows())
        except Exception as e:  # noqa: BLE001 - show it instead of closing the app
            for value in self.values.values():
                value.setText(f"Couldn't read it: {e}")
            return
        for name, value in self.values.items():
            value.setText(rows.get(name, "—"))


class ModelStatusPage(QWidget):
    """Which models are on disk, and where to get the ones that aren't."""

    def __init__(self, settings: Settings, *, model_rows=None, picker=None, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._rows = model_rows or status.model_rows
        self.picker = picker                      # the model cards (red/app/model_picker.py), or None
        self._picker_ready = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        layout = QVBoxLayout(inner)
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        layout.addWidget(_title("Models"))
        layout.addWidget(_hint("Every model runs on this PC. Nothing is downloaded or changed until you press a "
                               "button on its card." if picker is not None else
                               "Every model runs on this PC. Missing ones are one setup away."))
        if picker is not None:
            layout.addWidget(picker)
            layout.addWidget(_title("Files on this PC"))
        self.list_layout = QVBoxLayout()
        self.list_layout.setSpacing(8)
        layout.addLayout(self.list_layout)
        self.refresh_button = QPushButton("Check again")
        self.refresh_button.clicked.connect(self.refresh)
        layout.addWidget(self.refresh_button, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addStretch(1)
        self.rows: list[tuple[QLabel, QLabel, QLabel]] = []
        self.refresh()

    def values(self) -> dict[str, str]:
        """The settings the model cards changed (RED_LLM_MODEL, RED_WHISPER_MODEL, RED_WHISPER_DEVICE)."""
        return self.picker.values() if self.picker is not None else {}

    def refresh(self) -> None:
        if self.picker is not None and self._picker_ready:
            self.picker.refresh()                 # "Check again": the cards read this PC and Ollama again
        self._picker_ready = True                 # (the picker read them itself when it was built)
        _clear(self.list_layout)
        self.rows = []
        try:
            rows = self._rows(self.settings)
        except Exception as e:  # noqa: BLE001 - show it instead of closing the app
            label = QLabel(f"Couldn't check the models: {e}")
            label.setWordWrap(True)
            self.list_layout.addWidget(label)
            return
        for row in rows:
            frame = QFrame()
            frame.setFrameShape(QFrame.Shape.StyledPanel)
            line = QHBoxLayout(frame)
            text = QVBoxLayout()
            name = QLabel(row.name)
            name.setStyleSheet("font-weight: 600;")
            detail = QLabel(row.detail)
            detail.setWordWrap(True)
            detail.setStyleSheet("color: #6b6b6b;")
            text.addWidget(name)
            text.addWidget(detail)
            line.addLayout(text, 1)
            state = QLabel(status_label(row.state))
            state.setStyleSheet(f"color: {STATE_COLORS.get(row.state, '#6b6b6b')}; font-weight: 600;")
            line.addWidget(state, 0, Qt.AlignmentFlag.AlignTop)
            self.list_layout.addWidget(frame)
            self.rows.append((name, state, detail))


def status_label(state: str) -> str:
    return {"ready": "Ready", "missing": "Missing", "unknown": "Not checked",
            "off": "Off"}.get(state, state)
