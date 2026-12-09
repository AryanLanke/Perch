"""The microphone level meter used by the audio page and the first-run wizard."""

from __future__ import annotations

from PySide6.QtCore import QRectF
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QWidget
from red import audio as audio_mod


# A microphone's RMS is small even when you talk; this makes the bar move.
LEVEL_GAIN = 8.0


# --- audio ---------------------------------------------------------------------------

def input_devices() -> list[tuple[int, str]]:
    """The microphones Windows offers, as (device index, name)."""
    import sounddevice as sd
    return [(i, str(device.get("name", f"Input {i}")))
            for i, device in enumerate(sd.query_devices())
            if device.get("max_input_channels", 0) > 0]


def open_input_stream(callback, device, samplerate: int, block_seconds: float):
    import sounddevice as sd
    stream = sd.InputStream(samplerate=samplerate, channels=1, dtype="float32",
                            blocksize=int(samplerate * block_seconds), device=device,
                            callback=callback)
    stream.start()
    return stream


class MicLevelMonitor:
    """The microphone, open just long enough for the level meter test."""

    def __init__(self, on_level, device=None, *, samplerate: int = 16_000,
                 block_seconds: float = 0.05, stream_factory=open_input_stream):
        self._on_level = on_level
        self.device = device
        self.samplerate = samplerate
        self.block_seconds = block_seconds
        self._stream_factory = stream_factory
        self._stream = None

    def start(self) -> None:
        self._stream = self._stream_factory(self._callback, self.device,
                                            self.samplerate, self.block_seconds)

    def stop(self) -> None:
        stream, self._stream = self._stream, None
        if stream is not None:
            stream.stop()
            stream.close()

    def _callback(self, indata, frames, time_info, status) -> None:
        try:
            self._on_level(min(1.0, audio_mod.rms(indata[:, 0]) * LEVEL_GAIN))
        except Exception:  # noqa: BLE001 - a meter must never break the stream
            pass


class LevelMeter(QWidget):
    """A simple bar that follows the microphone's loudness (0 to 1)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.level = 0.0
        self.setMinimumHeight(20)
        self.setMinimumWidth(220)

    def set_level(self, level: float) -> None:
        self.level = max(0.0, min(1.0, float(level)))
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt's name
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#e6e6e6"))
            painter.drawRoundedRect(QRectF(self.rect()), 10, 10)
            width = self.width() * self.level
            if width > 0:
                painter.setBrush(QColor("#d63c3f"))
                painter.drawRoundedRect(QRectF(0, 0, width, self.height()), 10, 10)
        finally:
            painter.end()
