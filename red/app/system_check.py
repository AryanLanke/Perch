"""System Check (W5 step 4): is Perch running, and does everything it needs work? One screen, plain words.

It shows what `python -m red doctor` finds (red/doctor.py: Python and packages, the home folder, the language
model server, the GPU, the microphone and speaker, the voice and wake models, the config files, web search),
with whether Perch itself is running put first. Problems come first, then warnings, then what is fine. Every
check only looks: nothing is started, recorded, played, downloaded or changed. The checks run off the screen's
thread (a few of them ask local servers), so the window never freezes. Every row has an accessible name
("Problem: …") for screen readers and automation.
"""

from __future__ import annotations

import threading
from typing import Callable

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from red import doctor, ui_theme
from red.config import Settings

LABEL = {doctor.FAIL: "Problem", doctor.WARN: "Warning", doctor.OK: "Fine"}
COLOUR = {doctor.FAIL: ui_theme.BAD, doctor.WARN: ui_theme.WARN, doctor.OK: ui_theme.GOOD}
ORDER = {doctor.FAIL: 0, doctor.WARN: 1, doctor.OK: 2}


def red_running(home) -> doctor.Check:
    """Whether Perch's background process is up (its pid file and a live process). Only looks."""
    try:
        from red import background
        pid = background.read_pid(home)
        if pid is not None and background.is_running(pid):
            return doctor.Check(doctor.OK, f"Perch is running (process {pid})")
    except Exception:  # noqa: BLE001 - not being able to tell is "not running" for this screen
        pass
    return doctor.Check(doctor.WARN, "Perch isn't running", "Start it from the Start menu (Perch), or with python -m red background")


def default_checks(settings: Settings) -> list[doctor.Check]:
    return [red_running(settings.home)] + doctor.run_checks(settings=settings)


def summary(checks: list[doctor.Check]) -> str:
    fails = sum(c.status == doctor.FAIL for c in checks)
    warns = sum(c.status == doctor.WARN for c in checks)
    if not checks:
        return "Not checked yet."
    if not fails and not warns:
        return f"All good: {len(checks)} things checked."
    parts = []
    if fails:
        parts.append(f"{fails} problem{'s' if fails != 1 else ''}")
    if warns:
        parts.append(f"{warns} warning{'s' if warns != 1 else ''}")
    return " and ".join(parts) + f", {len(checks) - fails - warns} fine."


class _Done(QObject):
    ready = Signal(object)


class SystemCheckPage(QWidget):
    """The System Check tab. `checks()` -> [doctor.Check]; `threaded=False` runs it on the caller (tests);
    `auto_run=False` waits for the button (a test that mustn't read the PC)."""

    def __init__(self, settings: Settings, *, checks: Callable[[], list] | None = None, threaded: bool = True,
                 auto_run: bool = True, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._checks = checks or (lambda: default_checks(settings))
        self._threaded = threaded
        self.results: list[doctor.Check] = []
        self.rows: list[tuple[QLabel, QLabel]] = []
        self._done = _Done()
        self._done.ready.connect(self._show)
        self.running = False
        self.setStyleSheet(ui_theme.card_style())
        outer = QVBoxLayout(self)
        title = QLabel("System Check")
        title.setObjectName("groupTitle")
        outer.addWidget(title)
        hint = QLabel("Perch only looks here. Nothing is started, recorded, downloaded or changed.")
        hint.setObjectName("cardLine")
        outer.addWidget(hint)
        top = QHBoxLayout()
        self.summary = QLabel("Not checked yet.")
        self.summary.setObjectName("pcLine")
        self.summary.setAccessibleName("System check result")
        top.addWidget(self.summary, 1)
        self.button = QPushButton("Check again")
        self.button.setObjectName("primary")
        self.button.setAccessibleName("Check again")
        self.button.clicked.connect(self.run)
        top.addWidget(self.button)
        outer.addLayout(top)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        holder = QWidget()
        self.list_layout = QVBoxLayout(holder)
        self.list_layout.setSpacing(6)
        self.list_layout.addStretch(1)
        scroll.setWidget(holder)
        outer.addWidget(scroll, 1)
        if auto_run:
            self.run()

    def run(self) -> None:
        if self.running:
            return
        self.running = True
        self.button.setEnabled(False)
        self.summary.setText("Checking…")
        if not self._threaded:
            self._finish(self._safe())
            return
        threading.Thread(target=lambda: self._done.ready.emit(self._safe()), daemon=True,
                         name="system-check").start()

    def _safe(self) -> list:
        try:
            return list(self._checks())
        except Exception as e:  # noqa: BLE001 - show it instead of leaving "Checking…" forever
            return [doctor.Check(doctor.FAIL, f"The check itself failed: {e}")]

    def _show(self, checks) -> None:
        self._finish(checks)

    def _finish(self, checks: list) -> None:
        self.results = sorted(checks, key=lambda c: ORDER.get(c.status, 3))
        self.running = False
        self.button.setEnabled(True)
        self.summary.setText(summary(self.results))
        while self.list_layout.count() > 1:
            item = self.list_layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self.rows = []
        for check in self.results:
            frame = QFrame()
            frame.setObjectName("card")
            frame.setAccessibleName(f"{LABEL.get(check.status, check.status)}: {check.title}")
            line = QHBoxLayout(frame)
            line.setContentsMargins(12, 8, 12, 8)
            state = QLabel(LABEL.get(check.status, check.status))
            state.setStyleSheet(f"color: {COLOUR.get(check.status, ui_theme.MUTED)}; font-weight: 600;")
            state.setMinimumWidth(64)
            text = QVBoxLayout()
            title = QLabel(check.title)
            title.setWordWrap(True)
            text.addWidget(title)
            fix = QLabel(f"Fix: {check.fix}" if check.fix and check.status != doctor.OK else "")
            fix.setObjectName("cardLine")
            fix.setWordWrap(True)
            fix.setVisible(bool(fix.text()))
            text.addWidget(fix)
            line.addWidget(state, 0, Qt.AlignmentFlag.AlignTop)
            line.addLayout(text, 1)
            self.list_layout.insertWidget(self.list_layout.count() - 1, frame)
            self.rows.append((state, title))
