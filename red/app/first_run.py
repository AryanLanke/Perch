"""The first-run wizard: the first time Perch starts from the installer.

Nine pages: hello (your name, what you do, what you'd like help with: into the profile) · your PC ·
faster answers or a lighter PC (how long the brain stays loaded, RED_KEEP_LOADED) · brain and ears (the
model cards, red/app/model_picker.py: the ones that suit this PC are chosen, the user can change them) · microphone · how
Perch listens (RED_MIC_MODE, the dictation key RED_DICTATION_HOTKEY) · who is Perch for you (companion
pick, voice with a ▶ sample, humour, chattiness, temper and a persona) · downloads · done (how to call
the companion you picked). Nothing is written until Finish, and a setting left at its default isn't
written at all. The companion and personality go through the same code as the app's
Companions page (red/app/companions_page.py), so the files are the same and can be changed there later.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from PySide6.QtCore import QProcess, QProcessEnvironment, Qt
from PySide6.QtWidgets import (QComboBox, QFrame, QLabel, QLineEdit, QPlainTextEdit, QProgressBar, QPushButton,
                               QScrollArea, QVBoxLayout, QWizard, QWizardPage, QHBoxLayout, QFormLayout)

from red import companions
from red.memory import Memory

from . import env_file
from .companions_page import (CHATTINESS_LABELS, HUMOUR_LABELS, SAMPLE_LINE, TEMPER_LABELS,
                              default_play, default_voice_preview, save_companion, shipped_companion)
from .launch import mark_first_run_done
from .model_picker import ModelPicker
from .pages import AudioSetupPage, HardwareCheckPage, _hint, _title, assistant_check, voice_label

log = logging.getLogger(__name__)


PROFILE_FIELD_MAX = 200


def set_profile_field(memory: Memory, field: str, value: str) -> bool:
    """Write one "Field: value" line of profile.md (replacing that field's line, or adding it after the
    name). One line, at most PROFILE_FIELD_MAX characters. False when there's nothing to write."""
    import re
    from red.memory import PROFILE_TEMPLATE
    value = " ".join((value or "").split())[:PROFILE_FIELD_MAX]
    if not value:
        return False
    text = memory.profile() or PROFILE_TEMPLATE
    line = f"{field}: {value}"
    pattern = rf"^[ \t]*{re.escape(field)}:.*$"
    if re.search(pattern, text, re.M):
        text = re.sub(pattern, lambda _: line, text, count=1, flags=re.M)
    else:
        # Right after the name (and after "Work:", so the wizard's lines keep their order).
        for anchor in ("Work", "Name"):
            after = rf"^([ \t]*{anchor}:.*)$"
            if anchor != field and re.search(after, text, re.M):
                text = re.sub(after, lambda m: f"{m.group(1)}\n{line}", text, count=1, flags=re.M)
                break
        else:
            text = f"{line}\n{text}"
    memory.save_profile(text)
    return True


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


# How Perch listens (docs/archive/plan-v1.md 1, stage 1). RED_MIC_MODE; "name" is the default.
MIC_MODES = {
    "name": ("By name (recommended)",
             "Say \"Hey Milo\" to call me when I'm hidden. Once I'm on screen, just say my name."),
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


class DownloadPage(QWizardPage):
    """Runs `red setup` (the models: language model, speech, voice, wake word), then the tier benchmark
    (`red bench --apply`, red/bench.py: about 20 s, writes the tier and its model), and shows their output.
    A custom `command` (the tests) runs alone unless a `bench_command` is given too."""

    def __init__(self, settings, command=None, bench_command=None, env_provider=None):
        super().__init__()
        self.settings = settings
        self.env_provider = env_provider or (lambda: {})     # the models picked on the Brain and ears page
        self.setTitle("Download Perch's brain and voice")
        if command is None:
            command = [sys.executable, "-m", "red", "--home", str(settings.home), "setup"]
            bench_command = bench_command or [sys.executable, "-m", "red.bench", "--apply"]
        self.command = command
        self.steps = [command] + ([bench_command] if bench_command else [])
        self.step = 0
        self.tier_line = ""
        self.busy = False
        self.process: QProcess | None = None
        self.finished_ok = False
        layout = QVBoxLayout(self)
        layout.addWidget(_hint("Perch downloads its language model, speech recognition, voice and wake word once: "
                               "about 3.5 to 6 GB depending on your PC, checked against known checksums. "
                               "It can stop and resume. You can also do it later from the settings."))
        self.button = QPushButton("Download now")
        self.button.clicked.connect(self.start)
        layout.addWidget(self.button, 0, Qt.AlignmentFlag.AlignLeft)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1)
        layout.addWidget(self.bar)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(500)
        layout.addWidget(self.log)
        self.status = _hint("")
        layout.addWidget(self.status)

    def running(self) -> bool:
        """True from Download until the last step is done (setup, then the speed test)."""
        return self.busy or (self.process is not None and self.process.state() != QProcess.ProcessState.NotRunning)

    def start(self) -> None:
        if self.running():
            return
        self.log.clear()
        self.finished_ok = False
        self.step = 0
        self.tier_line = ""
        self.busy = True
        self.button.setEnabled(False)
        self._run_step()

    def _run_step(self) -> None:
        command = self.steps[self.step]
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("RED_HOME", str(self.settings.home))
        for key, value in self.env_provider().items():       # setup fetches the picked models
            env.insert(key, value)
        self.process.setProcessEnvironment(env)
        self.process.readyReadStandardOutput.connect(self._read)
        self.process.finished.connect(self._step_done)
        self.process.errorOccurred.connect(lambda *_: self._step_done(-1, None))
        self.bar.setRange(0, 0)
        self.status.setText("Downloading…" if self.step == 0 else "Testing how fast this PC is (about 20 s)…")
        self.process.start(command[0], command[1:])

    def _step_done(self, code, _status) -> None:
        if self.process is not None and self.process.property("handled"):
            return                                   # finished and errorOccurred can both come
        if self.process is not None:
            self.process.setProperty("handled", True)
        if code == 0 and self.step + 1 < len(self.steps):
            self.step += 1
            self._run_step()
            return
        if self.step > 0 and code != 0:
            # The downloads worked; only the speed test didn't. Perch starts with the hardware's pick.
            self.tier_line = "The speed test didn't finish; Perch uses the model picked for your hardware."
            code = 0
        self._done(code, _status)

    def _read(self) -> None:
        text = bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace")
        for line in text.replace("\r", "\n").splitlines():
            if line.strip():
                self.log.appendPlainText(line.rstrip())
                if line.startswith("Tier: "):
                    self.tier_line = line.strip()

    def _done(self, code, _status) -> None:
        self.busy = False
        self.bar.setRange(0, 1)
        self.bar.setValue(1 if code == 0 else 0)
        self.finished_ok = code == 0
        self.button.setEnabled(True)
        self.button.setText("Download again" if code == 0 else "Try again")
        self.status.setText(" ".join(filter(None, ["Everything Perch needs is here.", self.tier_line])) if code == 0 else
                            "That didn't finish. You can try again, or carry on and do it later from the settings.")
        self.completeChanged.emit()

    def cleanupPage(self):  # noqa: N802
        pass


def done_text(name: str, mic_mode: str = DEFAULT_MIC_MODE, dictation: str | None = None) -> str:
    """The last page's words: how to call the companion you picked, given how it listens."""
    if mic_mode == "button":
        call = f"Click {name}'s microphone button or press Ctrl+Alt+R when you want to talk."
    elif mic_mode == "always":
        call = (f"\"Hey Milo\" calls {name} when hidden; on screen, {name} hears you without a name. "
                f"Ctrl+Alt+R works too.")
    else:
        call = (f"\"Hey Milo\" calls {name}; then just say \"{name}\". Ctrl+Alt+R works too.")
    parts = ["Press Finish and Perch starts. It takes about ten seconds to load.", call]
    if dictation:
        parts.append(f"To type by voice into any app, hold {dictation} and talk.")
    parts.append("Right-click the companion for everything else, and Ctrl+Alt+H shows or hides it. To make "
                 "it recognise your voice, run \"python -m red voice-setup\" later from the settings.")
    return " ".join(parts)


class DonePage(QWizardPage):
    def __init__(self):
        super().__init__()
        self.setTitle("All set")
        self.setFinalPage(True)
        layout = QVBoxLayout(self)
        self.text = QLabel("")
        self.text.setWordWrap(True)
        layout.addWidget(self.text)

    def initializePage(self):  # noqa: N802
        self.setFinalPage(True)
        wizard = self.wizard()
        name, mode, dictation = "Milo", DEFAULT_MIC_MODE, DICTATION_HOTKEYS[DEFAULT_DICTATION_HOTKEY]
        if isinstance(wizard, FirstRunWizard):
            name = wizard.character.packs[wizard.character.companion.currentData()].name or "Milo"
            mode = wizard.listening.mode.currentData()
            dictation = wizard.listening.hotkey_words()
        self.text.setText(done_text(name, mode, dictation))


class FirstRunWizard(QWizard):
    def __init__(self, settings, *, hardware=None, devices=None, monitor_factory=None, voice_preview=None,
                 play=None, download_command=None, bench_command=None, model_catalog=None, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("Welcome to Perch")
        self.setWizardStyle(QWizard.WizardStyle.ModernStyle)
        self.setOption(QWizard.WizardOption.NoCancelButtonOnLastPage, False)
        self.setMinimumSize(720, 560)
        self.intro = IntroPage()
        self.pc = PcPage(hardware, settings.home)
        self.light = LightPage(settings)
        self.models = ModelsPage(settings, model_catalog)
        self.mic = MicPage(settings, devices, monitor_factory)
        self.listening = ListeningPage(settings)
        self.character = CharacterPage(settings, voice_preview or default_voice_preview(settings),
                                       play or default_play)
        self.downloads = DownloadPage(settings, download_command, bench_command, env_provider=self.models.values)
        self.done = DonePage()
        for page in (self.intro, self.pc, self.light, self.models, self.mic, self.listening, self.character,
                     self.downloads, self.done):
            self.addPage(page)
        self.applied = False

    def apply(self) -> list[str]:
        """Write everything the pages collected. Returns what was written, in words."""
        said: list[str] = []
        memory = Memory(self.settings.home)
        name = self.intro.name.text().strip()
        if name:
            memory.set_name(name)
            said.append(f"name: {name}")
        if set_profile_field(memory, "Work", self.intro.work.text()):
            said.append("what you do")
        if set_profile_field(memory, "Help with", self.intro.help.text()):
            said.append("what you'd like help with")
        for line in self.intro.about.toPlainText().splitlines():
            if line.strip():
                memory.add(line.strip(), source="told")
                said.append("a fact about you")
        values = self.mic.page.values()
        if values:
            env_file.save_values(self.settings, values)
            said.append("microphone")
        choices = {**self.light.values(), **self.models.values(), **self.listening.values()}
        if self.intro.assistant_name():                      # a left-alone default writes nothing
            choices["RED_ASSISTANT_NAME"] = self.intro.assistant_name()
        if choices:
            env_file.save_values(self.settings, choices)
            said.extend(k.removeprefix("RED_").lower().replace("_", " ") for k in choices)
        cid = self.character.companion.currentData()
        form = self.character.form()
        save_companion(self.settings.home, cid, form)
        companions.set_active(cid, self.settings.home)
        said.append(f"companion: {cid}")
        mark_first_run_done(self.settings.home, companion=cid)
        self.applied = True
        return said

    def accept(self) -> None:
        try:
            self.apply()
        except (OSError, ValueError) as e:
            log.exception("First run couldn't save")
            self.done.text.setText(f"Couldn't save your choices: {e}")
            return
        super().accept()


def run_wizard(settings, **kwargs) -> bool:
    """Show the wizard and wait. True when it was finished."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])
    wizard = FirstRunWizard(settings, **kwargs)
    wizard.show()
    app.exec()
    return wizard.applied
