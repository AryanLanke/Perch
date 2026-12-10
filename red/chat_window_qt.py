"""The chat window's Qt widget (frosted glass, bubbles, the input)."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Callable
from .chat_bridge import Line
from .code_files import code_filename, open_in_vscode, red_code_folder, split_code, vscode_exe


log = logging.getLogger(__name__)


WIDTH, HEIGHT = 440, 640


MAX_MESSAGES = 200                 # older bubbles are dropped from the window (not from memory)


# Glass: milky white, a breath of the glow's colours at the top, no edge line.
GLASS = (246, 246, 250, 242)


GLASS_TINT = ("#bf5af2", "#5e5ce6", "#64d2ff")


INK = "#1d1d24"


MUTED = "#6b6b78"


YOU_FILL = "rgba(94, 92, 230, 0.13)"


RED_FILL = "rgba(255, 255, 255, 0.72)"


CODE_FILL = "rgba(29, 29, 36, 0.92)"


ACCENT = "#5e5ce6"


# --- the window (Qt thread only) --------------------------------------------------------

def _qt():
    from PySide6 import QtCore, QtGui, QtWidgets
    return QtCore, QtGui, QtWidgets


def frost(hwnd: int) -> None:
    """Square corners and a blur behind the window (Windows 10/11). Best effort, signed APIs."""
    if sys.platform != "win32" or not hwnd:
        return
    import ctypes
    from ctypes import wintypes
    try:
        corner = ctypes.c_int(1)                                        # DWMWCP_DONOTROUND
        ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), 33, ctypes.byref(corner),
                                                   ctypes.sizeof(corner))
    except (AttributeError, OSError):
        pass
    try:
        class ACCENT(ctypes.Structure):
            _fields_ = [("state", ctypes.c_int), ("flags", ctypes.c_int),
                        ("color", ctypes.c_uint), ("animation", ctypes.c_int)]

        class DATA(ctypes.Structure):
            _fields_ = [("attribute", ctypes.c_int), ("data", ctypes.c_void_p),
                        ("size", ctypes.c_size_t)]
        accent = ACCENT(3, 0, 0, 0)                                     # ACCENT_ENABLE_BLURBEHIND
        data = DATA(19, ctypes.cast(ctypes.byref(accent), ctypes.c_void_p), ctypes.sizeof(accent))
        ctypes.windll.user32.SetWindowCompositionAttribute(wintypes.HWND(hwnd), ctypes.byref(data))
    except (AttributeError, OSError):
        pass


def make_window_class():
    """The ChatWindow class, built on first use so importing this module needs no Qt."""
    QtCore, QtGui, QtWidgets = _qt()
    Qt = QtCore.Qt

    flat = ("QPushButton {{ border: none; background: {bg}; color: {fg}; padding: 4px 10px; "
            "font-weight: 600; }} QPushButton:hover {{ background: {hover}; }}")

    class Bubble(QtWidgets.QFrame):
        def __init__(self, who: str, parent=None):
            super().__init__(parent)
            self.who = who
            fill = {"you": YOU_FILL, "red": RED_FILL}.get(who, "transparent")
            self.setObjectName("bubble")
            self.setStyleSheet(f"#bubble {{ background: {fill}; border: none; }}")
            self.box = QtWidgets.QVBoxLayout(self)
            self.box.setContentsMargins(12, 8, 12, 8)
            self.box.setSpacing(6)

    class CodeBlock(QtWidgets.QFrame):
        def __init__(self, code: str, language: str, window, parent=None):
            super().__init__(parent)
            self.code, self.language = code, language
            self.setObjectName("code")
            self.setStyleSheet(f"#code {{ background: {CODE_FILL}; border: none; }}")
            box = QtWidgets.QVBoxLayout(self)
            box.setContentsMargins(10, 6, 10, 10)
            head = QtWidgets.QHBoxLayout()
            label = QtWidgets.QLabel(language or "code")
            label.setStyleSheet("color: #b9b9c6; font-size: 11px;")
            head.addWidget(label, 1)
            style = flat.format(bg="transparent", fg="#e6e6f0", hover="rgba(255,255,255,0.12)")
            self.copy_button = QtWidgets.QPushButton("Copy")
            self.copy_button.setStyleSheet(style)
            self.copy_button.clicked.connect(lambda: window.copy_code(self))
            self.save_button = QtWidgets.QPushButton("Save")
            self.save_button.setStyleSheet(style)
            self.save_button.clicked.connect(lambda: window.save_code(self))
            head.addWidget(self.copy_button)
            head.addWidget(self.save_button)
            box.addLayout(head)
            text = QtWidgets.QPlainTextEdit()
            text.setPlainText(code)
            text.setReadOnly(True)
            text.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)   # code keeps its lines
            text.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
            text.setStyleSheet("QPlainTextEdit { background: transparent; border: none; color: #f2f2f7; "
                               "font-family: Consolas, 'Cascadia Mono', monospace; font-size: 12px; }"
                               "QScrollBar { height: 6px; width: 6px; background: transparent; }"
                               "QScrollBar::handle { background: rgba(255,255,255,0.25); }"
                               "QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }")
            rows = min(code.count("\n") + 1, 18)
            line = QtGui.QFontMetrics(text.font()).lineSpacing()
            text.setFixedHeight(int(rows * (line + 1) + 20))
            box.addWidget(text)
            self.view = text

    class Input(QtWidgets.QPlainTextEdit):
        submit = QtCore.Signal()

        def keyPressEvent(self, event):  # noqa: N802 - Qt's name
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (
                    event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
                self.submit.emit()
                return
            super().keyPressEvent(event)

    class ChatWindow(QtWidgets.QWidget):
        submitted = QtCore.Signal(str)           # the user typed something
        action = QtCore.Signal(str, dict, str)   # a button: tool, args, what it stands for

        def __init__(self, *, save_path: Callable[[str], str | None] | None = None,
                     clipboard=None, open_file: Callable[[Path], bool] | None = open_in_vscode,
                     parent=None):
            super().__init__(parent)
            self._save_path = save_path
            self._clipboard = clipboard
            self._open_file = open_file if open_file is not open_in_vscode or vscode_exe() else None
            self.saved: list[Path] = []
            self.setWindowTitle("Perch")
            self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                                | Qt.WindowType.WindowStaysOnTopHint)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.resize(WIDTH, HEIGHT)
            self._drag: QtCore.QPoint | None = None
            self._frosted = False

            outer = QtWidgets.QVBoxLayout(self)
            outer.setContentsMargins(16, 12, 16, 14)
            outer.setSpacing(10)

            head = QtWidgets.QHBoxLayout()
            title = QtWidgets.QLabel("Perch")
            title.setStyleSheet(f"color: {INK}; font-size: 17px; font-weight: 700;")
            head.addWidget(title)
            self.status = QtWidgets.QLabel("")
            self.status.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
            head.addWidget(self.status, 1)
            self.close_button = QtWidgets.QPushButton("✕")
            self.close_button.setToolTip("Hide (Ctrl+Alt+Space brings it back)")
            self.close_button.setStyleSheet(flat.format(bg="transparent", fg=MUTED,
                                                        hover="rgba(0,0,0,0.06)"))
            self.close_button.clicked.connect(self.hide)
            head.addWidget(self.close_button)
            outer.addLayout(head)

            self.scroll = QtWidgets.QScrollArea()
            self.scroll.setWidgetResizable(True)
            self.scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
            self.scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget "
                                      "{ background: transparent; border: none; }"
                                      "QScrollBar:vertical { width: 6px; background: transparent; }"
                                      "QScrollBar::handle:vertical { background: rgba(0,0,0,0.18); }"
                                      "QScrollBar::add-line, QScrollBar::sub-line { height: 0; }")
            self.list = QtWidgets.QWidget()
            self.lines = QtWidgets.QVBoxLayout(self.list)
            self.lines.setContentsMargins(0, 0, 4, 0)
            self.lines.setSpacing(8)
            self.lines.addStretch(1)
            self.scroll.setWidget(self.list)
            outer.addWidget(self.scroll, 1)

            self.input = Input()
            self.input.setPlaceholderText("Type to Perch. Enter sends, Shift+Enter for a new line.")
            self.input.setFixedHeight(64)
            self.input.setStyleSheet(f"QPlainTextEdit {{ background: rgba(255,255,255,0.78); "
                                     f"border: none; color: {INK}; padding: 6px; font-size: 13px; }}")
            self.input.submit.connect(self._send_typed)
            outer.addWidget(self.input)
            self.bubbles: list[Bubble] = []
            self.streams: dict[str, Bubble] = {}

        # painting: milky glass, a faint wash of the glow's colours, no edge line

        def paintEvent(self, event):  # noqa: N802 - Qt's name
            p = QtGui.QPainter(self)
            try:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QtGui.QColor(*GLASS))
                p.drawRect(self.rect())
                wash = QtGui.QLinearGradient(0, 0, self.width(), 0)
                for i, colour in enumerate(GLASS_TINT):
                    c = QtGui.QColor(colour)
                    c.setAlpha(34)
                    wash.setColorAt(i / (len(GLASS_TINT) - 1), c)
                fade = QtGui.QLinearGradient(0, 0, 0, 120)
                fade.setColorAt(0, QtGui.QColor(0, 0, 0, 255))
                fade.setColorAt(1, QtGui.QColor(0, 0, 0, 0))
                band = QtGui.QImage(self.width(), 120, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
                band.fill(Qt.GlobalColor.transparent)
                bp = QtGui.QPainter(band)
                bp.fillRect(band.rect(), QtGui.QBrush(wash))
                bp.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_DestinationIn)
                bp.fillRect(band.rect(), QtGui.QBrush(fade))
                bp.end()
                p.drawImage(0, 0, band)
            finally:
                p.end()

        def showEvent(self, event):  # noqa: N802
            super().showEvent(event)
            if not self._frosted:
                self._frosted = True
                try:
                    frost(int(self.winId()))
                except Exception:  # noqa: BLE001 - plain milky glass is fine too
                    log.exception("Couldn't frost the chat window")

        # moving it: drag anywhere on the header

        def mousePressEvent(self, event):  # noqa: N802
            if event.button() == Qt.MouseButton.LeftButton and event.position().y() < 44:
                self._drag = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

        def mouseMoveEvent(self, event):  # noqa: N802
            if self._drag is not None:
                self.move(event.globalPosition().toPoint() - self._drag)

        def mouseReleaseEvent(self, event):  # noqa: N802
            self._drag = None

        def keyPressEvent(self, event):  # noqa: N802
            if event.key() == Qt.Key.Key_Escape:
                self.hide()
                return
            super().keyPressEvent(event)

        # content

        def place(self) -> None:
            screen = QtGui.QGuiApplication.primaryScreen()
            if screen is None:
                return
            area = screen.availableGeometry()
            self.move(area.right() - self.width() - 24, area.bottom() - self.height() - 24)

        def add(self, line: Line, into=None) -> None:
            if into is not None:
                bubble = into
            elif line.who == "details" and self.bubbles and self.bubbles[-1].who == "red":
                bubble = self.bubbles[-1]
            else:
                bubble = Bubble("you" if line.who == "you" else "red")
                self.lines.insertWidget(self.lines.count() - 1, bubble)
                self.bubbles.append(bubble)
            n = sum(isinstance(bubble.box.itemAt(i).widget(), CodeBlock)
                    for i in range(bubble.box.count()))
            for kind, body, language in split_code(line.text):
                if kind == "code":
                    n += 1
                    block = CodeBlock(body, language, self)
                    block.filename = code_filename(language, n)
                    bubble.box.addWidget(block)
                else:
                    label = QtWidgets.QLabel(body)
                    label.setTextFormat(Qt.TextFormat.PlainText)
                    label.setWordWrap(True)
                    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                    small = line.who == "details" and into is None
                    colour = MUTED if small else INK
                    size = 12 if small else 13
                    label.setStyleSheet(f"color: {colour}; font-size: {size}px;")
                    if line.who == "you":
                        label.setAlignment(Qt.AlignmentFlag.AlignRight)
                    bubble.box.addWidget(label)
            if line.action is not None:
                tool, args = line.action
                button = QtWidgets.QPushButton(line.action_label)
                button.setStyleSheet(flat.format(bg=ACCENT, fg="white", hover="#4b49c8"))
                button.clicked.connect(lambda: (button.setEnabled(False),
                                                self.action.emit(tool, dict(args),
                                                                 f"{line.action_label.lower()} it")))
                bubble.box.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
                bubble.action_button = button
            while len(self.bubbles) > MAX_MESSAGES:
                old = self.bubbles.pop(0)
                old.setParent(None)
                old.deleteLater()
            QtCore.QTimer.singleShot(0, self._to_bottom)

        def start_stream(self, key: str, who: str = "red") -> None:
            """A bubble whose text is replaced as it streams in (code being written)."""
            bubble = Bubble(who)
            self.lines.insertWidget(self.lines.count() - 1, bubble)
            self.bubbles.append(bubble)
            self.streams[key] = bubble

        def set_stream(self, key: str, text: str) -> None:
            bubble = self.streams.get(key)
            if bubble is None:
                return
            while bubble.box.count():
                widget = bubble.box.takeAt(0).widget()
                if widget is not None:
                    widget.setParent(None)
                    widget.deleteLater()
            self.add(Line("details", text), into=bubble)

        def _to_bottom(self) -> None:
            bar = self.scroll.verticalScrollBar()
            bar.setValue(bar.maximum())

        def set_status(self, text: str) -> None:
            self.status.setText(text)

        def _send_typed(self) -> None:
            text = self.input.toPlainText().strip()
            if not text:
                return
            self.input.clear()
            self.add(Line("you", text))
            self.submitted.emit(text)

        # code buttons

        def copy_code(self, block) -> None:
            clipboard = self._clipboard or QtGui.QGuiApplication.clipboard()
            clipboard.setText(block.code)
            self.set_status("Copied.")

        def save_code(self, block) -> Path | None:
            folder = red_code_folder()
            suggested = str(folder / getattr(block, "filename", code_filename(block.language)))
            if self._save_path is not None:
                chosen = self._save_path(suggested)
            else:
                try:
                    folder.mkdir(parents=True, exist_ok=True)
                except OSError:
                    pass
                # The dialog itself asks before replacing a file that's there.
                chosen, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save code", suggested)
            if not chosen:
                return None
            path = Path(chosen)
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(block.code + "\n", encoding="utf-8")
            except OSError as e:
                self.set_status(f"Couldn't save: {e}")
                return None
            self.saved.append(path)
            self.set_status(f"Saved {path.name}.")
            block.saved_path = path
            if self._open_file is not None and getattr(block, "open_button", None) is None:
                button = QtWidgets.QPushButton("Open in VS Code")
                button.setStyleSheet(block.copy_button.styleSheet())
                button.clicked.connect(lambda: self._open_file(block.saved_path)
                                       or self.set_status("VS Code isn't installed."))
                block.layout().itemAt(0).layout().addWidget(button)
                block.open_button = button
            return path

    return ChatWindow


_WINDOW_CLASS = None


def window_class():
    global _WINDOW_CLASS
    if _WINDOW_CLASS is None:
        _WINDOW_CLASS = make_window_class()
    return _WINDOW_CLASS
