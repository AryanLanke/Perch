"""The pages of the Perch app: hardware, models, audio, voice, general and memory."""

from __future__ import annotations




from .widgets import (  # noqa: F401 - still read from here by the tests and other modules
    _clear, _hint, _title
)
from .mic_test import (  # noqa: F401 - still read from here by the tests and other modules
    LEVEL_GAIN, LevelMeter, MicLevelMonitor, input_devices, open_input_stream
)
from .pages_system import (  # noqa: F401 - still read from here by the tests and other modules
    HardwareCheckPage, ModelStatusPage, STATE_COLORS, status_label
)
from .pages_voice import (  # noqa: F401 - still read from here by the tests and other modules
    AudioSetupPage, VOICE_HINTS, VoiceSettingsPage, assistant_check, pretty_hotkey, voice_label
)
from .pages_general import (  # noqa: F401 - still read from here by the tests and other modules
    GeneralSettingsPage, MemoryPage, PluginsPage
)
