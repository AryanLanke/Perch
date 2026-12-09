"""The Perch app: one window, nine pages, one Save button."""

from __future__ import annotations

from PySide6.QtWidgets import (QHBoxLayout, QLabel, QMainWindow, QPushButton, QTabWidget,
                               QVBoxLayout, QWidget)

from red.chat import write_personality
from red.config import Settings
from red.listener import normalize_hotkey

from . import env_file
from .env_file import save_values
from .companions_page import CompanionsPage
from .model_picker import ModelPicker
from .pages import (AudioSetupPage, GeneralSettingsPage, HardwareCheckPage, MemoryPage,
                    ModelStatusPage, PluginsPage, VoiceSettingsPage)
from .system_check import SystemCheckPage

_OFF = {"", "off", "none", "0", "no", "false", "disabled"}
TITLES = ("Hardware Check", "System Check", "Models", "Audio Setup", "Voice Settings", "General Settings",
          "Companions", "Memory", "Plugins")

# What each setting is called when the Save line lists what changed. Perch reads config\.env when it starts,
# so these take effect after a restart; the companion's own look, size and place (the Companions page) are
# picked up by the running companion at once.
SETTING_NAMES = {
    "RED_HOTKEY": "hotkey", "RED_MIC_MODE": "listening mode", "RED_OVERLAY": "overlay", "RED_CHATTINESS": "chattiness",
    "RED_ASSISTANT_NAME": "the assistant's name", "RED_LLM_MODEL": "language model",
    "RED_WHISPER_MODEL": "speech model", "RED_WHISPER_DEVICE": "speech model", "RED_MIC_DEVICE": "microphone",
    "RED_TTS": "voice engine", "RED_VOICE": "voice", "RED_VOICE_SPEED": "voice speed",
    "RED_KEEP_LOADED": "how long the brain stays loaded",
}


def env_values(text: str) -> dict[str, str]:
    """KEY=value pairs of a .env text (comments and quotes dropped), for telling what a Save changed."""
    found: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in line:
            continue
        key, rest = line.split("=", 1)
        value, _ = env_file._split_comment(rest)
        found[key.strip()] = value.strip().strip("'\"")
    return found


def changed_settings(before: str, values: dict[str, str]) -> list[str]:
    """The names of the settings a Save changes, in words and without repeats."""
    old = env_values(before)
    names: list[str] = []
    for key, value in values.items():
        if str(value) != old.get(key, ""):
            name = SETTING_NAMES.get(key, key.removeprefix("RED_").lower().replace("_", " "))
            if name not in names:
                names.append(name)
    return names


class MainWindow(QMainWindow):
    """Setup and settings without editing .env by hand."""

    def __init__(self, settings: Settings, *, save=save_values, hardware=None, model_rows=None,
                 devices=None, monitor_factory=None, memory=None, discover_plugins=None,
                 voice_preview=None, sound_api="default", play=None, model_catalog=None,
                 model_download=None, model_remove=None, system_checks=None, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._save = save
        self.setWindowTitle("Perch — Setup & Settings")
        self.resize(780, 600)
        self.setMinimumSize(640, 480)

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(18, 14, 18, 14)
        heading = QLabel("Perch")
        heading.setStyleSheet("font-size: 22px; font-weight: 700;")
        layout.addWidget(heading)
        subtitle = QLabel("Everything Perch needs to sound good and act right — no .env archaeology.")
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet("color: #6b6b6b;")
        layout.addWidget(subtitle)

        self.tabs = QTabWidget()
        self.hardware_page = HardwareCheckPage(hardware=hardware, home=settings.home)
        # The model cards read this PC and Ollama: the real app has them; a test that fakes the rows
        # gets them only by passing its own catalog.
        picker = None
        if model_catalog is not None or model_rows is None:
            picker = ModelPicker(settings, catalog=model_catalog, download=model_download, remove=model_remove)
        self.models_page = ModelStatusPage(settings, model_rows=model_rows, picker=picker)
        # System Check looks at the PC when its tab is first opened (a few checks ask local servers). A test
        # that fakes the rows runs it only by passing its own checks.
        self._system_auto = system_checks is not None or model_rows is None
        self.system_page = SystemCheckPage(settings, checks=system_checks, threaded=system_checks is None,
                                           auto_run=False)
        self.audio_page = AudioSetupPage(settings, devices=devices, monitor_factory=monitor_factory)
        self.voice_page = VoiceSettingsPage(settings)
        self.general_page = GeneralSettingsPage(settings)
        self.companions_page = CompanionsPage(settings, voice_preview=voice_preview, sound_api=sound_api,
                                              play=play)
        self.memory_page = MemoryPage(settings, memory=memory)
        self.plugins_page = PluginsPage(settings, discover=discover_plugins)
        for page, title in zip((self.hardware_page, self.system_page, self.models_page, self.audio_page,
                                self.voice_page, self.general_page, self.companions_page,
                                self.memory_page, self.plugins_page), TITLES):
            self.tabs.addTab(page, title)
        self.tabs.currentChanged.connect(self._opened)
        layout.addWidget(self.tabs, 1)

        bottom = QHBoxLayout()
        self.status = QLabel("")
        self.status.setWordWrap(True)
        bottom.addWidget(self.status, 1)
        self.save_button = QPushButton("Save settings")
        self.save_button.setObjectName("save")
        self.save_button.clicked.connect(self.save)
        bottom.addWidget(self.save_button)
        layout.addLayout(bottom)
        self.setCentralWidget(central)

    def _opened(self, index: int) -> None:
        """The System Check tab checks the PC the first time it is looked at."""
        if self._system_auto and self.tabs.widget(index) is self.system_page and not self.system_page.results:
            self.system_page.run()

    @property
    def pages(self) -> dict[str, QWidget]:
        return {self.tabs.tabText(i): self.tabs.widget(i) for i in range(self.tabs.count())}

    def values(self) -> dict[str, str]:
        values: dict[str, str] = {}
        for page in (self.models_page, self.audio_page, self.voice_page, self.general_page):
            values.update(page.values())
        return values

    def save(self) -> bool:
        values = self.values()
        hotkey = values["RED_HOTKEY"].strip()
        if hotkey.lower() not in _OFF:
            try:
                values["RED_HOTKEY"] = normalize_hotkey(hotkey)
            except ValueError as e:
                self.status.setStyleSheet("color: #b3261e;")
                self.status.setText(str(e))
                return False
        changed = changed_settings(env_file.read_env(self.settings.config_dir / ".env"), values)
        try:
            path = self._save(self.settings, values)
            write_personality(self.settings.home, self.general_page.personality_text())
            self.companions_page.save()
            self.memory_page.save()
            self.plugins_page.save()
        except ValueError as e:                      # a companion's edit that the pack's schema refuses
            self.status.setStyleSheet("color: #b3261e;")
            self.status.setText(str(e))
            return False
        except OSError as e:
            self.status.setStyleSheet("color: #b3261e;")
            self.status.setText(f"Couldn't save your settings: {e}")
            return False
        self.status.setStyleSheet("color: #2e7d32;")
        needs = (f" Perch uses the new {', '.join(changed)} after it restarts." if changed
                 else " Nothing here needs a restart.")
        self.status.setText(f"Saved to {path}.{needs} The companion's look, size and place apply right away.")
        return True

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt's name
        self.audio_page.stop_test()
        super().closeEvent(event)
