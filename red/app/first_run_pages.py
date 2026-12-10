"""The first-run wizard's pages: intro, light, listening, models, PC, mic, character."""

from __future__ import annotations

from PySide6.QtWidgets import QComboBox
from PySide6.QtWidgets import QFormLayout
from PySide6.QtWidgets import QFrame
from PySide6.QtWidgets import QHBoxLayout
from PySide6.QtWidgets import QLabel
from PySide6.QtWidgets import QLineEdit
from PySide6.QtWidgets import QPlainTextEdit
from PySide6.QtWidgets import QPushButton
from PySide6.QtWidgets import QScrollArea
from PySide6.QtWidgets import QVBoxLayout
from PySide6.QtWidgets import QWizardPage
from pathlib import Path
from red import companions
from .companions_page import CHATTINESS_LABELS, HUMOUR_LABELS, SAMPLE_LINE, TEMPER_LABELS
from .model_picker import ModelPicker
from .pages import AudioSetupPage, HardwareCheckPage, _hint, assistant_check, voice_label


# How long the language model stays loaded after the last words (docs/archive/plan-v1.md 1g). RED_KEEP_LOADED; not
# set means the tier's own default (15 minutes with a graphics card, 5 without), read by Perch itself.
KEEP_LOADED_CHOICES = {
    "": ("Let Perch choose for this PC (recommended)",
         "15 minutes after we last talked if this PC has a graphics card, 5 minutes if it doesn't."),
    "always": ("Always ready: the fastest answers",
               "My brain stays in memory the whole time Perch runs, so I answer at once, but your games and "
               "other apps have less memory to use."),
    "15m": ("Ready for 15 minutes after we talk",
            "Quick answers through a conversation and a little after; then the memory is given back."),
    "5m": ("Ready for 5 minutes after we talk",
           "The memory is given back sooner, for PCs where every gigabyte counts."),
    "talking": ("Only while we talk: the lightest",
                "The memory is given back as soon as we're done. The first answer after a pause takes a "
                "couple of seconds longer while I wake up."),
}


# How Perch listens (docs/archive/plan-v1.md 1, stage 1). RED_MIC_MODE; "name" is the default.
MIC_MODES = {
    "name": ("By name (recommended)",
             "Say \"Hey Perch\" to call me when I'm hidden. Once I'm on screen, just say my name."),
    "always": ("Always listening",
               "No name needed while I'm on screen: I answer whatever sounds like it's meant for me."),
    "button": ("Only when you click",
               "I listen only after you click my microphone button or press the talk hotkey."),
}


# Dictation (docs/archive/plan-v1.md 1c): hold to talk and Perch types what you say into the app in front; double-tap to
# keep typing. RED_DICTATION_HOTKEY, in the same form as the other hotkeys; "<ctrl>+<cmd>" (Ctrl+Win)
# is the default.
DICTATION_HOTKEYS = {
    "<ctrl>+<cmd>": "Ctrl + Windows key (recommended)",
    "<ctrl_r>": "Right Ctrl",
    "<ctrl>+<alt>+d": "Ctrl + Alt + D",
    "off": "Off: no dictation",
}


DEFAULT_MIC_MODE = "name"


DEFAULT_DICTATION_HOTKEY = "<ctrl>+<cmd>"


class IntroPage(QWizardPage):
    """Who you are: your name, what you do and what you'd like help with go into the profile
    (memory/profile.md) that every reply reads; anything else becomes facts."""

    def __init__(self):
        super().__init__()
        self.setTitle("Hello")
        layout = QVBoxLayout(self)
        layout.addWidget(_hint("Perch is a friend that lives on this PC: it hears you, remembers you and does your "
                               "work. Everything stays on this computer. A few questions first; skip any of them."))
        form = QFormLayout()
        self.name = QLineEdit()
        self.name.setPlaceholderText("What should I call you?")
        self.work = QLineEdit()
        self.work.setPlaceholderText("For example: student, game developer, nurse, writer")
        self.help = QLineEdit()
        self.help.setPlaceholderText("For example: writing code, reminders, mail, finding files")
        self.about = QPlainTextEdit()
        self.about.setPlaceholderText("Anything else you'd like me to know from the start, one thing per line.")
        self.about.setFixedHeight(90)
        self.assistant = QLineEdit()
        self.assistant.setPlaceholderText("Optional: Perch, or a name of your own, like Nova")
        self.assistant.setMaxLength(16)
        self.assistant.setAccessibleName("What do you want to call your assistant")
        self.assistant_note = _hint("")
        self.assistant.textChanged.connect(self._show_assistant)
        form.addRow("Your name", self.name)
        form.addRow("What do you want to call your assistant?", self.assistant)
        form.addRow("", self.assistant_note)
        self._show_assistant()
        form.addRow("What do you do?", self.work)
        form.addRow("What would you like help with?", self.help)
        form.addRow("Anything else", self.about)
        layout.addLayout(form)
        layout.addStretch(1)

    def _show_assistant(self) -> None:
        name, line = assistant_check(self.assistant.text())
        self.assistant_note.setText(line)
        self.assistant_note.setStyleSheet("color: #b3261e;" if self.assistant.text().strip() and not name
                                          else "color: #6b6b6b;")

    def assistant_name(self) -> str:
        """The name Perch will answer to ("" when none was typed, or it can't be used)."""
        return assistant_check(self.assistant.text())[0]


class LightPage(QWizardPage):
    """Faster answers or a lighter PC: how long Perch's brain (the language model) stays loaded."""

    def __init__(self, settings):
        super().__init__()
        self.setTitle("Faster answers or a lighter PC?")
        layout = QVBoxLayout(self)
        layout.addWidget(_hint("My brain is a language model that runs on this PC, never online. While it's "
                               "loaded I answer in about a second, but it holds a few gigabytes of memory (on the "
                               "graphics card if there is one). How long should I keep it loaded after we talk?"))
        self.choice = QComboBox()
        for value, (label, _) in KEEP_LOADED_CHOICES.items():
            self.choice.addItem(label, value)
        current = str(getattr(settings, "keep_loaded", "") or "")
        self.choice.setCurrentIndex(max(0, self.choice.findData(current)))
        layout.addWidget(self.choice)
        self.explain = _hint("")
        layout.addWidget(self.explain)
        layout.addWidget(_hint("You can change this any time in Perch's settings."))
        layout.addStretch(1)
        self.choice.currentIndexChanged.connect(lambda *_: self.show_choice())
        self.show_choice()

    def show_choice(self) -> None:
        self.explain.setText(KEEP_LOADED_CHOICES[self.choice.currentData()][1])

    def values(self) -> dict[str, str]:
        """RED_KEEP_LOADED, only when it isn't Perch's own choice."""
        value = self.choice.currentData()
        return {"RED_KEEP_LOADED": value} if value else {}


class ListeningPage(QWizardPage):
    """How Perch listens (mic mode) and the dictation hotkey."""

    def __init__(self, settings):
        super().__init__()
        self.setTitle("How should I listen?")
        layout = QVBoxLayout(self)
        layout.addWidget(_hint("What I hear stays on this PC. I never keep recordings unless you ask me to."))
        form = QFormLayout()
        self.mode = QComboBox()
        for value, (label, _) in MIC_MODES.items():
            self.mode.addItem(label, value)
        current = str(getattr(settings, "mic_mode", "") or DEFAULT_MIC_MODE)
        self.mode.setCurrentIndex(max(0, self.mode.findData(current)))
        form.addRow("Listening", self.mode)
        self.mode_note = _hint("")
        form.addRow("", self.mode_note)
        self.dictation = QComboBox()
        for value, label in DICTATION_HOTKEYS.items():
            self.dictation.addItem(label, value)
        current = str(getattr(settings, "dictation_hotkey", "") or DEFAULT_DICTATION_HOTKEY)
        index = self.dictation.findData(current)
        if index < 0:                                    # a key of the user's own: keep it
            self.dictation.addItem(current, current)
            index = self.dictation.count() - 1
        self.dictation.setCurrentIndex(index)
        form.addRow("Dictation key", self.dictation)
        form.addRow("", _hint("Hold it and talk: I type exactly what you say into the app in front, "
                              "nothing rewritten and nothing sent anywhere. Tap it twice to keep typing, "
                              "and once more to stop."))
        layout.addLayout(form)
        layout.addStretch(1)
        self.mode.currentIndexChanged.connect(lambda *_: self.show_mode())
        self.show_mode()

    def show_mode(self) -> None:
        self.mode_note.setText(MIC_MODES[self.mode.currentData()][1])

    def values(self) -> dict[str, str]:
        """RED_MIC_MODE and RED_DICTATION_HOTKEY, only the ones that differ from the defaults."""
        out = {}
        if self.mode.currentData() != DEFAULT_MIC_MODE:
            out["RED_MIC_MODE"] = self.mode.currentData()
        if self.dictation.currentData() != DEFAULT_DICTATION_HOTKEY:
            out["RED_DICTATION_HOTKEY"] = self.dictation.currentData()
        return out

    def hotkey_words(self) -> str | None:
        """The dictation key as shown ("Ctrl + Windows key"), or None when dictation is off."""
        value = self.dictation.currentData()
        if value == "off":
            return None
        return self.dictation.currentText().replace(" (recommended)", "")


class ModelsPage(QWizardPage):
    """Brain and ears: the model cards (red/app/model_picker.py), with the one that suits this PC chosen.
    Only a choice here: the next steps download what was picked, and Finish writes it."""

    def __init__(self, settings, catalog=None):
        super().__init__()
        self.setTitle("Brain and ears")
        layout = QVBoxLayout(self)
        layout.addWidget(_hint("Perch thinks and hears with models that run on this PC. The ones that suit it are "
                               "picked; change them if you like. Nothing is downloaded until the step after "
                               "next."))
        self.picker = ModelPicker(settings, catalog=catalog, downloads=False, prefer_best=True)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(self.picker)
        layout.addWidget(scroll)

    def values(self) -> dict[str, str]:
        return self.picker.values()


class PcPage(QWizardPage):
    def __init__(self, hardware, home=None):
        super().__init__()
        self.setTitle("Your PC")
        layout = QVBoxLayout(self)
        layout.addWidget(_hint("This is what Perch found, and what it will run on. A short speed test after the "
                               "downloads picks the tier."))
        self.page = HardwareCheckPage(hardware=hardware, home=home)
        layout.addWidget(self.page)


class MicPage(QWizardPage):
    def __init__(self, settings, devices, monitor_factory):
        super().__init__()
        self.setTitle("Microphone")
        layout = QVBoxLayout(self)
        layout.addWidget(_hint("Speak and watch the bar move. If it doesn't, pick another microphone."))
        self.page = AudioSetupPage(settings, devices=devices, monitor_factory=monitor_factory)
        layout.addWidget(self.page)

    def cleanupPage(self):  # noqa: N802
        self.page.stop_test()

    def validatePage(self):  # noqa: N802
        self.page.stop_test()
        return True


class CharacterPage(QWizardPage):
    """Who Perch is for you: the companion, its voice, and a little personality."""

    def __init__(self, settings, voice_preview, play):
        super().__init__()
        self.settings = settings
        self.voice_preview = voice_preview
        self.play = play
        self.setTitle("Who is Perch for you?")
        self.packs = companions.load_all(settings.home)
        self.picture_ids: set[str] = set()
        try:
            from red.avatar import available_companions
            self.picture_ids = set(available_companions(settings.models_dir))
        except Exception:  # noqa: BLE001
            pass
        layout = QVBoxLayout(self)
        layout.addWidget(_hint("Pick who is on duty, how they sound and how they talk. You can change all of it later "
                               "in Perch's settings, on the Companions tab."))
        form = QFormLayout()
        self.companion = QComboBox()
        for cid, comp in self.packs.items():
            note = "" if comp.avatar in self.picture_ids or cid in self.picture_ids else "  (no picture yet)"
            self.companion.addItem(f"{comp.name}: {comp.tagline}{note}" if comp.tagline else f"{comp.name}{note}", cid)
        self.companion.setMinimumWidth(380)
        form.addRow("Companion", self.companion)
        self.voice = QComboBox()
        self.sample = QPushButton("▶")
        self.sample.setFixedWidth(40)
        self.sample.clicked.connect(self.play_voice)
        row = QHBoxLayout()
        row.addWidget(self.voice, 1)
        row.addWidget(self.sample)
        form.addRow("Voice", row)
        self.humour = self._combo(HUMOUR_LABELS)
        self.chattiness = self._combo(CHATTINESS_LABELS)
        self.temper = self._combo(TEMPER_LABELS)
        form.addRow("Humour", self.humour)
        form.addRow("Chattiness", self.chattiness)
        form.addRow("Temper", self.temper)
        layout.addLayout(form)
        layout.addWidget(QLabel("Persona: who they are and how they talk"))
        self.persona = QPlainTextEdit()
        self.persona.setFixedHeight(130)
        layout.addWidget(self.persona)
        self.note = _hint("")
        layout.addWidget(self.note)
        self.companion.currentIndexChanged.connect(lambda *_: self.show_companion())
        index = self.companion.findData(companions.active_id(settings.home))
        self.companion.setCurrentIndex(max(0, index))
        self.show_companion()

    @staticmethod
    def _combo(labels):
        box = QComboBox()
        for value, label in labels.items():
            box.addItem(label, value)
        return box

    def show_companion(self) -> None:
        comp = self.packs[self.companion.currentData()]
        self.voice.clear()
        for v in dict.fromkeys([*comp.voices, comp.voice_id]):
            self.voice.addItem(voice_label(v), v)
        for box, value in ((self.voice, comp.voice_id), (self.humour, comp.humour),
                           (self.chattiness, comp.chattiness), (self.temper, comp.temper)):
            box.setCurrentIndex(max(0, box.findData(value)))
        self.persona.setPlainText(comp.persona)

    def play_voice(self) -> None:
        voice = self.voice.currentData()
        if not voice:
            return
        self.note.setText("Getting the sample ready…")
        try:
            path = self.voice_preview(voice, SAMPLE_LINE)
        except Exception as e:  # noqa: BLE001 - the voice models may not be downloaded yet
            self.note.setText(f"I can't play a sample yet ({e}). The voices download on the next page.")
            return
        self.note.setText("")
        if path is not None:
            self.play(Path(path))

    def form(self) -> dict:
        comp = self.packs[self.companion.currentData()]
        return {"voice": self.voice.currentData() or "", "sounds": comp.sounds,
                "humour": self.humour.currentData(), "chattiness": self.chattiness.currentData(),
                "temper": self.temper.currentData(), "idle": dict(comp.idle),
                "persona": self.persona.toPlainText().strip()}
