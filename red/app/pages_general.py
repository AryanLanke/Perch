"""The general settings pages: general, plugins and memory."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox
from PySide6.QtWidgets import QComboBox
from PySide6.QtWidgets import QFrame
from PySide6.QtWidgets import QGridLayout
from PySide6.QtWidgets import QHBoxLayout
from PySide6.QtWidgets import QLabel
from PySide6.QtWidgets import QLineEdit
from PySide6.QtWidgets import QListWidget
from PySide6.QtWidgets import QListWidgetItem
from PySide6.QtWidgets import QPlainTextEdit
from PySide6.QtWidgets import QPushButton
from PySide6.QtWidgets import QVBoxLayout
from PySide6.QtWidgets import QWidget
from red.chat import MAX_PERSONALITY
from red.chat import read_personality
from red.config import Settings
from .pages_voice import assistant_check, pretty_hotkey
from .widgets import _clear, _hint, _title


class GeneralSettingsPage(QWidget):
    """The hotkey and how Perch shows what it's doing."""

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.addWidget(_title("General Settings"))
        layout.addWidget(_hint("Changes are picked up the next time Perch starts."))
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(12)

        grid.addWidget(QLabel("Hotkey"), 0, 0)
        self.hotkey = QLineEdit(pretty_hotkey(settings.hotkey))
        self.hotkey.setMinimumWidth(240)
        grid.addWidget(self.hotkey, 0, 1)
        grid.addWidget(_hint("For example Ctrl+Alt+R. Type off to wake Perch by voice only."), 1, 1)

        grid.addWidget(QLabel("Listening"), 2, 0)
        self.mic_mode = QComboBox()
        self.mic_mode.addItem("By name: say \"Hey Perch\" (default)", "name")
        self.mic_mode.addItem("Always listening", "always")
        self.mic_mode.addItem("Only when you click: tap to start, tap to end", "button")
        index = self.mic_mode.findData(getattr(settings, "mic_mode", "name"))
        self.mic_mode.setCurrentIndex(index if index >= 0 else 0)
        grid.addWidget(self.mic_mode, 2, 1)
        grid.addWidget(_hint("Button mode: press the hotkey or click the microphone button to talk, "
                             "and again when you're done. A pause never ends it."), 3, 1)

        grid.addWidget(QLabel("Overlay"), 4, 0)
        self.overlay = QComboBox()
        self.overlay.addItem("A companion peeking over the screen edge", "companion")
        self.overlay.addItem("Glow around the screen edges", "glow")
        self.overlay.addItem("A small corner card", "card")
        self.overlay.addItem("Windows notifications", "notify")
        self.overlay.addItem("Off", "off")
        index = self.overlay.findData(settings.overlay)
        self.overlay.setCurrentIndex(index if index >= 0 else 0)
        grid.addWidget(self.overlay, 4, 1)

        grid.addWidget(QLabel("Chattiness"), 5, 0)
        self.chattiness = QComboBox()
        self.chattiness.addItem("Quiet: only answers", "quiet")
        self.chattiness.addItem("Friendly: says hello (default)", "friendly")
        self.chattiness.addItem("Chatty: hellos and the odd one-liner", "chatty")
        index = self.chattiness.findData(getattr(settings, "chattiness", "friendly"))
        self.chattiness.setCurrentIndex(index if index >= 0 else 1)
        grid.addWidget(self.chattiness, 5, 1)
        grid.addWidget(_hint("Never meetings, mail or to-dos unless you ask, and never over a "
                             "full-screen game or app."), 6, 1)

        grid.addWidget(QLabel("Personality"), 7, 0, Qt.AlignmentFlag.AlignTop)
        self.personality = QPlainTextEdit(read_personality(settings.home))
        self.personality.setPlaceholderText(
            "Optional. Tune how Perch talks, in your own words: \"Fewer jokes\", "
            "\"Roast my code\", \"Talk like a calm coach\".")
        self.personality.setMaximumHeight(110)
        grid.addWidget(self.personality, 7, 1)
        grid.addWidget(_hint(f"Added to Perch's own character. Up to {MAX_PERSONALITY} characters."), 8, 1)

        grid.addWidget(QLabel("Assistant's name"), 9, 0)
        self._saved_assistant = getattr(settings, "assistant_name", "") or ""
        self.assistant = QLineEdit(self._saved_assistant)
        self.assistant.setPlaceholderText("What do you want to call your assistant?")
        self.assistant.setMaxLength(16)
        self.assistant.setAccessibleName("What do you want to call your assistant")
        grid.addWidget(self.assistant, 9, 1)
        self.assistant_note = _hint("")
        self.assistant_note.setAccessibleName("About the assistant's name")
        grid.addWidget(self.assistant_note, 10, 1)
        self.assistant.textChanged.connect(self._show_assistant)
        self._show_assistant()
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)
        layout.addStretch(1)

    def personality_text(self) -> str:
        return self.personality.toPlainText().strip()[:MAX_PERSONALITY]

    def _show_assistant(self) -> None:
        name, line = assistant_check(self.assistant.text())
        bad = bool(self.assistant.text().strip()) and not name
        self.assistant_note.setText(line)
        self.assistant_note.setStyleSheet("color: #b3261e;" if bad else "color: #6b6b6b;")

    def values(self) -> dict[str, str]:
        values = {"RED_HOTKEY": self.hotkey.text().strip() or "off",
                  "RED_MIC_MODE": self.mic_mode.currentData(),
                  "RED_OVERLAY": self.overlay.currentData(),
                  "RED_CHATTINESS": self.chattiness.currentData()}
        name, _ = assistant_check(self.assistant.text())
        typed = bool(self.assistant.text().strip())
        if (name or not typed) and name != self._saved_assistant:    # a new name, or cleared; a bad one, or no change, writes nothing
            values["RED_ASSISTANT_NAME"] = name
        return values


class PluginsPage(QWidget):
    """Every plugin, on or off (docs/archive/plan-v1.md B1). Reads plugin.toml only: no plugin code runs here."""

    def __init__(self, settings: Settings, *, discover=None, parent=None):
        super().__init__(parent)
        from red import plugins as plugins_mod
        self._settings = settings
        self._discover = discover or (lambda: plugins_mod.discover(settings.home))
        layout = QVBoxLayout(self)
        layout.addWidget(_title("Plugins"))
        layout.addWidget(_hint("Perch grows through plugins: a folder with plugin.toml and tools.py in "
                               f"{plugins_mod.user_plugins_dir(settings.home)}. Changes apply when "
                               "Perch starts again."))
        self.list_layout = QVBoxLayout()
        self.list_layout.setSpacing(8)
        layout.addLayout(self.list_layout)
        layout.addStretch(1)
        self.boxes: dict[str, QCheckBox] = {}
        self.refresh()

    def refresh(self) -> None:
        from red import plugins as plugins_mod
        _clear(self.list_layout)
        self.boxes = {}
        try:
            found = self._discover()
        except Exception as e:  # noqa: BLE001 - show it instead of closing the app
            self.list_layout.addWidget(QLabel(f"Couldn't look for plugins: {e}"))
            return
        if not found:
            self.list_layout.addWidget(_hint("No plugins yet."))
            return
        state = plugins_mod.read_state(self._settings.home)
        for plugin in found:
            frame = QFrame()
            frame.setFrameShape(QFrame.Shape.StyledPanel)
            row = QHBoxLayout(frame)
            text = QVBoxLayout()
            head = f"{plugin.name} {plugin.version}".strip()
            box = QCheckBox(head)
            box.setStyleSheet("font-weight: 600;")
            box.setChecked(plugins_mod.is_enabled(state, plugin.name, plugin.default_on)
                           and not plugin.error)
            box.setEnabled(not plugin.error)
            text.addWidget(box)
            detail = plugin.error and f"Can't load: {plugin.error}" or plugin.description
            extra = [f"by {plugin.author}"] if plugin.author else []
            extra += [f"needs {', '.join(plugin.needs)}"] if plugin.needs else []
            extra += ["built in"] if plugin.builtin else []
            label = QLabel(" · ".join([detail] + extra) if detail else " · ".join(extra))
            label.setWordWrap(True)
            label.setStyleSheet("color: #b3261e;" if plugin.error else "color: #6b6b6b;")
            text.addWidget(label)
            row.addLayout(text, 1)
            self.list_layout.addWidget(frame)
            if not plugin.error:
                self.boxes[plugin.name] = box

    def save(self) -> None:
        from red import plugins as plugins_mod
        state = plugins_mod.read_state(self._settings.home)
        found = {p.name: p for p in self._discover()}
        for name, box in self.boxes.items():
            plugin = found.get(name)
            default = plugin.default_on if plugin else True
            if box.isChecked() != plugins_mod.is_enabled(state, name, default):
                plugins_mod.set_enabled(self._settings.home, name, box.isChecked())


class MemoryPage(QWidget):
    """Everything Perch remembers about you: see it, edit it, delete it (docs/archive/plan-v1.md A2)."""

    def __init__(self, settings: Settings, *, memory=None, parent=None):
        super().__init__(parent)
        from red.memory import Memory
        self.memory = memory or Memory(settings.home)
        layout = QVBoxLayout(self)
        layout.addWidget(_title("Memory"))
        layout.addWidget(_hint("What Perch knows about you. It stays on this PC, in "
                               f"{self.memory.dir}. Double-click a fact to edit it."))

        layout.addWidget(QLabel("About you"))
        self.profile = QPlainTextEdit()
        self.profile.setMaximumHeight(130)
        layout.addWidget(self.profile)

        layout.addWidget(QLabel("Things Perch remembers"))
        self.facts = QListWidget()
        self.facts.setWordWrap(True)
        self.facts.setSpacing(3)
        layout.addWidget(self.facts, 1)

        row = QHBoxLayout()
        self.new_fact = QLineEdit()
        self.new_fact.setPlaceholderText("Add something, in your words: \"My sister is Priya\"")
        row.addWidget(self.new_fact, 1)
        self.add_button = QPushButton("Add")
        self.add_button.clicked.connect(self.add_fact)
        row.addWidget(self.add_button)
        self.delete_button = QPushButton("Delete selected")
        self.delete_button.clicked.connect(self.delete_selected)
        row.addWidget(self.delete_button)
        layout.addLayout(row)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.refresh()

    def refresh(self) -> None:
        from red.memory import PROFILE_TEMPLATE
        self.profile.setPlainText(self.memory.profile() or PROFILE_TEMPLATE)
        self.facts.clear()
        for fact in self.memory.facts():
            item = QListWidgetItem(fact.text)
            item.setData(Qt.ItemDataRole.UserRole, fact.id)
            item.setToolTip(f"{fact.source}, {fact.when[:16].replace('T', ' ')}"
                            + (f"\nFrom: {fact.said}" if fact.said else ""))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
            self.facts.addItem(item)

    def add_fact(self) -> None:
        text = self.new_fact.text().strip()
        if not text:
            return
        try:
            fact = self.memory.add(text, source="app")
        except OSError as e:
            self.status.setText(f"Couldn't save it: {e}")
            return
        self.status.setText("" if fact else "Perch already knows that, or it looks like a password "
                                              "or a code, which Perch never keeps.")
        self.new_fact.clear()
        self.refresh()

    def delete_selected(self) -> None:
        for item in self.facts.selectedItems():
            self.memory.delete(item.data(Qt.ItemDataRole.UserRole))
        self.refresh()

    def save(self) -> None:
        """Called by the window's Save: the profile and any edited facts."""
        from red.memory import PROFILE_TEMPLATE
        profile = self.profile.toPlainText().strip()
        if profile and profile != PROFILE_TEMPLATE.strip():
            self.memory.save_profile(profile)
        known = {f.id: f.text for f in self.memory.facts()}
        for i in range(self.facts.count()):
            item = self.facts.item(i)
            fact_id = item.data(Qt.ItemDataRole.UserRole)
            if fact_id in known and item.text().strip() != known[fact_id]:
                self.memory.update(fact_id, item.text())
        self.refresh()
