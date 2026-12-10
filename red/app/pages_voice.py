"""The settings pages about voice: audio setup and the voice settings."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox
from PySide6.QtWidgets import QGridLayout
from PySide6.QtWidgets import QHBoxLayout
from PySide6.QtWidgets import QLabel
from PySide6.QtWidgets import QPushButton
from PySide6.QtWidgets import QSlider
from PySide6.QtWidgets import QVBoxLayout
from PySide6.QtWidgets import QWidget
from red.config import Settings
from red.tts import PIPER_VOICES
from red.tts_kokoro import DEFAULT_VOICE, PERCH_VOICES
from .mic_test import LevelMeter, MicLevelMonitor, input_devices
from .widgets import _hint, _title


VOICE_HINTS = {"af": "American woman", "am": "American man",
               "bf": "British woman", "bm": "British man"}


def pretty_hotkey(hotkey: str | None) -> str:
    """"<ctrl>+<alt>+r" -> "Ctrl+Alt+R"; None or off -> "off"."""
    if not hotkey or hotkey.strip().lower() in {"off", "none", "0", "no", "false", "disabled"}:
        return "off"
    return "+".join(part.strip("<>").capitalize() if len(part) > 1 else part.upper()
                    for part in hotkey.split("+"))


def assistant_check(text: str) -> tuple[str, str]:
    """(the name Perch will use or "", what to tell the user) for what was typed in the assistant-name field.
    Nothing typed is fine (the field is optional); a name Perch can't use says why, in plain words."""
    from red.config import assistant_name
    typed = " ".join((text or "").split())
    if not typed:
        return "", "Optional. Pick a name and “Hey <name>” wakes whoever is on duty, with no switch."
    name = assistant_name(typed)
    if name:
        return name, f"Say “Hey {name}”, or just “{name}”. Perch hears a new name after it restarts."
    return "", ("That won't work as a name: use one word of letters, and not Perch, a companion's name "
                "or a word that comes up all the time.")


def voice_label(name: str) -> str:
    if name in PERCH_VOICES:
        return PERCH_VOICES[name]                  # "Bella (woman, default)", "Echo (man)"
    hint = VOICE_HINTS.get(name[:2])
    return f"{name} ({hint})" if hint else name


class AudioSetupPage(QWidget):
    """Pick the microphone, and watch the meter while you talk."""

    level = Signal(float)

    def __init__(self, settings: Settings, *, devices=None, monitor_factory=None, parent=None):
        super().__init__(parent)
        self._settings = settings
        self._devices = devices or input_devices
        self._monitor_factory = monitor_factory or MicLevelMonitor
        self.monitor = None

        layout = QVBoxLayout(self)
        layout.addWidget(_title("Audio Setup"))
        layout.addWidget(_hint("Talk at your mic: if the bar wakes up, Perch can hear you."))

        row = QHBoxLayout()
        row.addWidget(QLabel("Microphone"))
        self.device_combo = QComboBox()
        self.device_combo.setMinimumWidth(320)
        row.addWidget(self.device_combo, 1)
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(self.refresh_devices)
        row.addWidget(self.refresh_button)
        layout.addLayout(row)

        test_row = QHBoxLayout()
        self.meter = LevelMeter()
        test_row.addWidget(self.meter, 1)
        self.audio_test = QPushButton("Test microphone")
        self.audio_test.setObjectName("audio_test")
        self.audio_test.clicked.connect(self.toggle_test)
        test_row.addWidget(self.audio_test)
        layout.addLayout(test_row)

        self.level_label = QLabel("Level: 0%")
        layout.addWidget(self.level_label)
        self.error = QLabel("")
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color: #b3261e;")
        layout.addWidget(self.error)
        layout.addStretch(1)

        self.level.connect(self._show_level)
        self.refresh_devices()

    def refresh_devices(self) -> None:
        wanted = str(self.device_combo.currentData() or self._settings.mic_device or "")
        self.device_combo.clear()
        self.device_combo.addItem("System default", "")
        try:
            devices = self._devices()
        except Exception as e:  # noqa: BLE001 - no sound system at all
            self.error.setText(f"Couldn't list microphones: {e}")
            devices = []
        for index, name in devices:
            self.device_combo.addItem(str(name), str(index))
        index = self.device_combo.findData(wanted) if wanted else 0
        if index < 0:
            self.device_combo.addItem(f"{wanted} (from .env)", wanted)
            index = self.device_combo.count() - 1
        self.device_combo.setCurrentIndex(index)

    def toggle_test(self) -> None:
        if self.monitor is None:
            self.start_test()
        else:
            self.stop_test()

    def start_test(self) -> None:
        device = self.device_combo.currentData() or None
        if isinstance(device, str) and device.isdigit():
            device = int(device)
        try:
            monitor = self._monitor_factory(self._on_level, device)
            monitor.start()
        except Exception as e:  # noqa: BLE001 - no mic, or another app is using it
            self.error.setText(f"Couldn't open the microphone: {e}")
            return
        self.error.setText("")
        self.monitor = monitor
        self.audio_test.setText("Stop")

    def stop_test(self) -> None:
        monitor, self.monitor = self.monitor, None
        if monitor is not None:
            try:
                monitor.stop()
            except Exception as e:  # noqa: BLE001 - it's only a test meter
                self.error.setText(f"Couldn't close the microphone: {e}")
        self.audio_test.setText("Test microphone")
        self.level.emit(0.0)

    def _on_level(self, value: float) -> None:
        # Runs on the audio thread; a signal carries it to the UI thread.
        self.level.emit(float(value))

    def _show_level(self, value: float) -> None:
        self.meter.set_level(value)
        self.level_label.setText(f"Level: {round(self.meter.level * 100)}%")

    def values(self) -> dict[str, str]:
        return {"RED_MIC_DEVICE": str(self.device_combo.currentData() or "")}


class VoiceSettingsPage(QWidget):
    """Kokoro by default; Piper stays available as the lighter fallback."""

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self._filling = False
        self._engine = "piper" if settings.tts == "piper" else "kokoro"
        self._picks = {"kokoro": settings.voice or DEFAULT_VOICE,
                       "piper": settings.piper_voice}

        layout = QVBoxLayout(self)
        layout.addWidget(_title("Voice Settings"))
        layout.addWidget(_hint("Kokoro is Perch's default voice. Piper is the lightweight fallback."))
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(12)

        grid.addWidget(QLabel("Voice engine"), 0, 0)
        self.engine = QComboBox()
        self.engine.addItem("Kokoro (natural, default)", "kokoro")
        self.engine.addItem("Piper (lighter fallback)", "piper")
        self.engine.setCurrentIndex(1 if self._engine == "piper" else 0)
        grid.addWidget(self.engine, 0, 1)

        grid.addWidget(QLabel("Voice"), 1, 0)
        self.voice = QComboBox()
        self.voice.setMinimumWidth(280)
        grid.addWidget(self.voice, 1, 1)

        grid.addWidget(QLabel("Speed"), 2, 0)
        speed_row = QHBoxLayout()
        self.speed = QSlider(Qt.Orientation.Horizontal)
        self.speed.setRange(70, 150)
        self.speed.setSingleStep(5)
        self.speed.setPageStep(10)
        self.speed.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.speed.setTickInterval(10)
        self.speed.setValue(int(round(settings.voice_speed * 100)))
        speed_row.addWidget(self.speed, 1)
        self.speed_label = QLabel(f"{self.speed.value() / 100:.2f}×")
        speed_row.addWidget(self.speed_label)
        grid.addLayout(speed_row, 2, 1)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)
        layout.addStretch(1)

        self.engine.currentIndexChanged.connect(lambda *_: self._engine_changed())
        self.voice.currentIndexChanged.connect(lambda *_: self._remember())
        self.speed.valueChanged.connect(self._show_speed)
        self._fill_voices(self._picks[self._engine])

    def _choices(self) -> list[tuple[str, str]]:
        if self.engine.currentData() == "piper":
            return [(name, name) for name in sorted(PIPER_VOICES)]
        return list(PERCH_VOICES.items())          # Bella (default) or Echo

    def _fill_voices(self, preferred: str = "") -> None:
        self._filling = True
        try:
            self.voice.clear()
            for value, label in self._choices():
                self.voice.addItem(label, value)
            index = self.voice.findData(preferred) if preferred else -1
            self.voice.setCurrentIndex(index if index >= 0 else 0)
        finally:
            self._filling = False

    def _engine_changed(self) -> None:
        chosen = self.engine.currentData()
        if chosen == self._engine:
            return
        if self._engine and self.voice.currentData():
            self._picks[self._engine] = self.voice.currentData()   # the old engine's pick
        self._engine = chosen
        self._fill_voices(self._picks.get(chosen, ""))

    def _remember(self) -> None:
        if self._filling:
            return
        voice = self.voice.currentData()
        if self._engine and voice:
            self._picks[self._engine] = voice

    def _show_speed(self, value: int) -> None:
        self.speed_label.setText(f"{value / 100:.2f}×")

    def values(self) -> dict[str, str]:
        return {"RED_TTS": self.engine.currentData(),
                "RED_VOICE": self._picks["kokoro"],
                "RED_PIPER_VOICE": self._picks["piper"],
                "RED_VOICE_SPEED": f"{self.speed.value() / 100:.2f}"}
