"""The model picker (W5 step 1): the Settings "Model Status" page's cards, and the wizard's model step.

One line for this PC, then a card per language model and per speech model: name, size, what it adds in plain
words, how it fits this PC, how fast it is, and an explicit choice: Download, Use this, Remove (asks twice).
Nothing happens until a button is pressed. "Use this" is written to config\\.env by the app's Save button
(`values()`), like the other settings; Download runs `python -m red setup` for that model alone.

Every control has an accessible name ("Download Qwen3.5 9B"), so a screen reader or an automation tool
(W10) can use the page. The data is `red/app/model_cards.py`; the look is `red/ui_theme.py`.
"""

from __future__ import annotations

import logging
import sys
from typing import Callable

from PySide6.QtCore import QProcess, QProcessEnvironment, Qt
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget)

from red import ui_theme
from red.config import Settings

from . import model_cards as mc

log = logging.getLogger(__name__)

GROUPS = (
    (mc.BRAIN, "Brain",
     "The language model is what understands you and writes the answers. A bigger one understands more and "
     "writes better code, but answers slower and needs more memory. All of it runs on this PC."),
    (mc.EARS, "Ears",
     "The speech model turns your voice into words. A better one mishears less, especially names and short "
     "answers, but needs more from this PC."),
)


def _clear(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()
        elif item.layout() is not None:
            _clear(item.layout())


class ModelPicker(QWidget):
    """This PC, and the cards. `catalog` -> (PcFacts, [Card]); `download(card, done)` starts a download and
    calls `done(ok, text)`; `remove(card)` -> a line. All three are injected in tests."""

    def __init__(self, settings: Settings, *, catalog: Callable | None = None, download: Callable | None = None,
                 remove: Callable | None = None, accent: str | None = None, downloads: bool = True,
                 prefer_best: bool = False, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.downloads = downloads                    # False (the wizard): choose only; the next step downloads
        self.prefer_best = prefer_best                # start with the card that is best for this PC chosen
        self._catalog = catalog or (lambda: mc.default_catalog(settings))
        self._download = download or self._spawn_download
        self._remove = remove or (lambda card: mc.remove_model(settings, card))
        self.setObjectName("modelPicker")
        self.setStyleSheet(ui_theme.card_style(accent))
        self.setAccessibleName("Models")
        self.pc: mc.PcFacts | None = None
        self.cards: dict[str, QFrame] = {}
        self.buttons: dict[str, dict[str, QPushButton]] = {}
        self.data: dict[str, mc.Card] = {}
        self.chosen: dict[str, str] = {}              # kind -> the value picked (what Save will write)
        self._explicit: set[str] = set()              # kinds the user pressed "Use this" for
        self.armed: str | None = None                 # the card whose Remove was pressed once
        self.busy_key: str | None = None
        self.process: QProcess | None = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.pc_line = QLabel("")
        self.pc_line.setObjectName("pcLine")
        self.pc_line.setWordWrap(True)
        self.pc_line.setAccessibleName("This PC")
        outer.addWidget(self.pc_line)
        self.body = QVBoxLayout()
        self.body.setSpacing(8)
        outer.addLayout(self.body)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1)
        self.bar.setTextVisible(False)
        self.bar.setMaximumHeight(6)
        self.bar.setVisible(False)
        outer.addWidget(self.bar)
        self.status = QLabel("")
        self.status.setObjectName("cardLine")
        self.status.setWordWrap(True)
        self.status.setAccessibleName("Model status")
        outer.addWidget(self.status)
        self.refresh()

    # --- building the cards -------------------------------------------------------------

    def refresh(self) -> None:
        _clear(self.body)
        self.cards, self.buttons, self.data, self.armed = {}, {}, {}, None
        try:
            self.pc, cards = self._catalog()
        except Exception as e:  # noqa: BLE001 - show it instead of closing the app
            log.exception("The model catalog failed")
            self.pc_line.setText(f"Couldn't check this PC: {e}")
            return
        self.pc_line.setText(self.pc.line())
        for card in cards:
            self.data[card.key] = card
            if card.state == mc.IN_USE:
                self.chosen.setdefault(card.kind, card.value)
        if self.prefer_best:
            for card in cards:
                if card.fit == mc.BEST and card.kind not in self._explicit:
                    self.chosen[card.kind] = card.value
        for kind, title, explainer in GROUPS:
            group = [c for c in cards if c.kind == kind]
            if not group:
                continue
            heading = QLabel(title)
            heading.setObjectName("groupTitle")
            heading.setAccessibleName(f"{title} models")
            self.body.addWidget(heading)
            hint = QLabel(explainer)
            hint.setObjectName("cardLine")
            hint.setWordWrap(True)
            self.body.addWidget(hint)
            for card in group:
                self.body.addWidget(self._build(card))
        self._paint_states()

    def _build(self, card: mc.Card) -> QFrame:
        frame = QFrame()
        frame.setObjectName("card")
        frame.setAccessibleName(f"{card.name}, {card.label}")
        frame.setAccessibleDescription(f"{card.fit_text}. {card.size_text}. {card.adds}")
        row = QHBoxLayout(frame)
        row.setContentsMargins(14, 12, 14, 12)
        text = QVBoxLayout()
        text.setSpacing(3)
        top = QHBoxLayout()
        title = QLabel(card.name)
        title.setObjectName("cardTitle")
        chip = QLabel(card.label)
        chip.setObjectName("cardChip")
        chip.setProperty("best", "true" if card.fit == mc.BEST else "false")
        size = QLabel(card.size_text)
        size.setObjectName("cardLine")
        top.addWidget(title)
        top.addWidget(chip)
        top.addWidget(size)
        top.addStretch(1)
        text.addLayout(top)
        adds = QLabel(card.adds)
        adds.setObjectName("cardLine")
        adds.setWordWrap(True)
        text.addWidget(adds)
        fit = QLabel(card.fit_text)
        fit.setObjectName({mc.BEST: "fitgood", mc.GOOD: "fitgood", mc.SLOW: "fitslow", mc.NO: "fitno"}[card.fit])
        fit.setAccessibleName(f"Fit for {card.name}")
        text.addWidget(fit)
        speed = QLabel(card.speed_text)
        speed.setObjectName("cardLine")
        speed.setWordWrap(True)
        text.addWidget(speed)
        row.addLayout(text, 1)
        side = QVBoxLayout()
        side.setSpacing(6)
        state = QLabel("")
        state.setObjectName("cardLine")
        state.setAlignment(Qt.AlignmentFlag.AlignRight)
        state.setAccessibleName(f"State of {card.name}")
        side.addWidget(state)
        buttons = {}
        for name, label, object_name in (("download", "Download", "primary"), ("use", "Use this", "primary"),
                                         ("remove", "Remove", "quiet")):
            button = QPushButton(label)
            button.setObjectName(object_name)
            button.setAccessibleName(f"{label} {card.name}")
            button.clicked.connect(lambda _=False, k=card.key, n=name: self._press(k, n))
            side.addWidget(button)
            buttons[name] = button
        side.addStretch(1)
        row.addLayout(side)
        frame.state_label = state
        self.cards[card.key] = frame
        self.buttons[card.key] = buttons
        return frame

    def _paint_states(self) -> None:
        """Each card's border, state line and buttons, from what is here and what is chosen."""
        for key, card in self.data.items():
            frame, buttons = self.cards[key], self.buttons[key]
            picked = self.chosen.get(card.kind) == card.value
            here = card.state != mc.MISSING
            now = card.state == mc.IN_USE
            if picked and now:
                text = "In use"
            elif picked and not here:
                text = "Chosen: downloads in the next step"
            elif picked:
                text = "Chosen: applies when you save"
            elif here:
                text = "Here, not in use"
            else:
                text = "Not downloaded"
            frame.state_label.setText(text)
            frame.setProperty("state", "use" if picked else "off" if card.fit == mc.NO and not here else "")
            frame.style().unpolish(frame)
            frame.style().polish(frame)
            busy = self.busy_key is not None
            buttons["download"].setVisible(not here and self.downloads)
            buttons["download"].setEnabled(not busy and card.fit != mc.NO)
            buttons["use"].setVisible((here or not self.downloads) and not picked)
            buttons["use"].setEnabled(not busy and (here or card.fit != mc.NO))
            buttons["remove"].setVisible(self.downloads and here and not now and not picked)
            buttons["remove"].setEnabled(not busy)
            buttons["remove"].setText("Click again to remove" if self.armed == key else "Remove")

    # --- the choices --------------------------------------------------------------------

    def _press(self, key: str, action: str) -> None:
        card = self.data.get(key)
        if card is None or self.busy_key is not None:
            return
        if action != "remove":
            self.armed = None
        if action == "use":
            self.chosen[card.kind] = card.value
            self._explicit.add(card.kind)
            self.status.setText(f"{card.name} will be used after you save the settings.")
            self._paint_states()
        elif action == "download":
            self._start_download(card)
        elif action == "remove":
            if self.armed != key:
                self.armed = key
                self.status.setText(f"Remove {card.name} from this PC? Press Remove again to confirm.")
                self._paint_states()
                return
            self.armed = None
            try:
                self.status.setText(self._remove(card))
            except Exception as e:  # noqa: BLE001 - say what happened instead of failing silently
                self.status.setText(f"Couldn't remove {card.name}: {e}")
                return
            self.refresh()

    def values(self) -> dict[str, str]:
        """The settings the choices change (nothing when they match what is in use now)."""
        out: dict[str, str] = {}
        for card in self.data.values():
            if self.chosen.get(card.kind) == card.value and card.state != mc.IN_USE:
                out.update(mc.setting_values(card))
        return out

    # --- downloading --------------------------------------------------------------------

    def _start_download(self, card: mc.Card) -> None:
        self.busy_key = card.key
        self.bar.setRange(0, 0)
        self.bar.setVisible(True)
        self.status.setText(f"Downloading {card.name} ({card.size_text}). You can keep using Perch; this can resume if it stops.")
        self._paint_states()
        self._download(card, lambda ok, text="": self._download_done(card, ok, text))

    def _download_done(self, card: mc.Card, ok: bool, text: str = "") -> None:
        self.busy_key = None
        self.bar.setRange(0, 1)
        self.bar.setVisible(False)
        self.refresh()
        self.status.setText(text or (f"{card.name} is here. Press Use this to switch to it." if ok else
                                     f"The download of {card.name} didn't finish. You can try again."))

    def _spawn_download(self, card: mc.Card, done: Callable) -> None:
        process = QProcess(self)
        process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("RED_HOME", str(self.settings.home))
        for k, v in mc.download_env(card).items():
            env.insert(k, v)
        process.setProcessEnvironment(env)
        state = {"done": False}

        def finish(code, _status=None):
            if state["done"]:
                return
            state["done"] = True
            done(code == 0)
        process.finished.connect(finish)
        process.errorOccurred.connect(lambda *_: finish(-1))
        self.process = process
        process.start(sys.executable, ["-m", "red", "--home", str(self.settings.home), "setup"])
