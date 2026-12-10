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

from PySide6.QtWidgets import QLabel, QVBoxLayout, QWizard, QWizardPage

from red import companions
from red.memory import Memory

from . import env_file
from .companions_page import default_play, default_voice_preview, save_companion
from .launch import mark_first_run_done

from .first_run_pages import (  # noqa: F401 - still read from here by the tests and other modules
    CharacterPage, DEFAULT_DICTATION_HOTKEY, DEFAULT_MIC_MODE, DICTATION_HOTKEYS, IntroPage, KEEP_LOADED_CHOICES,
    LightPage, ListeningPage, MIC_MODES, MicPage, ModelsPage, PcPage
)
from .first_run_download import (  # noqa: F401 - still read from here by the tests and other modules
    DownloadPage
)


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


def done_text(name: str, mic_mode: str = DEFAULT_MIC_MODE, dictation: str | None = None) -> str:
    """The last page's words: how to call the companion you picked, given how it listens."""
    if mic_mode == "button":
        call = f"Click {name}'s microphone button or press Ctrl+Alt+R when you want to talk."
    elif mic_mode == "always":
        call = (f"\"Hey Perch\" calls {name} when hidden; on screen, {name} hears you without a name. "
                f"Ctrl+Alt+R works too.")
    else:
        call = (f"\"Hey Perch\" calls {name}; then just say \"{name}\". Ctrl+Alt+R works too.")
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
        name, mode, dictation = "Perch", DEFAULT_MIC_MODE, DICTATION_HOTKEYS[DEFAULT_DICTATION_HOTKEY]
        if isinstance(wizard, FirstRunWizard):
            name = wizard.character.packs[wizard.character.companion.currentData()].name or "Perch"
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
    from red.app_icon import set_application_icon
    app = QApplication.instance() or QApplication(sys.argv[:1])
    set_application_icon(app)
    wizard = FirstRunWizard(settings, **kwargs)
    wizard.show()
    app.exec()
    return wizard.applied
