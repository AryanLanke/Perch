"""The user's own name for the assistant: the Settings field and the wizard's question (the wake side is red.config)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from red.app.first_run import IntroPage  # noqa: E402
from red.app.pages import GeneralSettingsPage, assistant_check  # noqa: E402
from red.config import Settings  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication(["test"])


@pytest.fixture
def settings(tmp_path, monkeypatch):
    for key in [k for k in os.environ if k.startswith("RED_")]:
        monkeypatch.delenv(key)
    return Settings(home=tmp_path / "home", llm_url=None, llm_model="qwen3.5-4b", llm_backend="auto",
                    llm_gpu="auto", llm_keep_alive="5m", github_token=None)


def test_what_the_field_tells_the_user():
    assert assistant_check("") == ("", "Optional. Pick a name and “Hey <name>” wakes whoever is on duty, with no switch.")
    name, line = assistant_check("  nova ")
    assert name == "Nova" and "“Hey Nova”" in line and "restarts" in line
    for bad in ("Milo", "hey", "two words", "x", "N0va", "a" * 17):
        name, line = assistant_check(bad)
        assert name == "" and line.startswith("That won't work as a name")
    assert assistant_check("Remy")[0] == ""                       # a companion's own name


def test_the_settings_field_shows_the_saved_name_and_checks_as_you_type(app, settings):
    page = GeneralSettingsPage(settings)
    assert page.assistant.text() == "" and page.assistant.accessibleName() == "What do you want to call your assistant"
    page.assistant.setText("nova")
    assert "Hey Nova" in page.assistant_note.text() and "b3261e" not in page.assistant_note.styleSheet()
    page.assistant.setText("computer")
    assert page.assistant_note.text().startswith("That won't work") and "b3261e" in page.assistant_note.styleSheet()
    named = GeneralSettingsPage(Settings(**{**settings.__dict__, "assistant_name": "Nova"}))
    assert named.assistant.text() == "Nova"


def test_the_settings_page_saves_a_good_name_clears_it_and_ignores_a_bad_one(app, settings):
    page = GeneralSettingsPage(settings)
    page.assistant.setText("nova")
    assert page.values()["RED_ASSISTANT_NAME"] == "Nova"
    page.assistant.setText("computer")
    assert "RED_ASSISTANT_NAME" not in page.values()               # a bad one changes nothing
    page.assistant.setText("")
    assert "RED_ASSISTANT_NAME" not in page.values()               # none before, none now: nothing to write
    named = GeneralSettingsPage(Settings(**{**settings.__dict__, "assistant_name": "Nova"}))
    assert "RED_ASSISTANT_NAME" not in named.values()              # unchanged: nothing to write
    named.assistant.setText("")
    assert named.values()["RED_ASSISTANT_NAME"] == ""              # cleared: the .env key is emptied


def test_the_wizard_asks_what_to_call_the_assistant(app):
    page = IntroPage()
    assert page.assistant_name() == ""
    page.assistant.setText("nova")
    assert page.assistant_name() == "Nova" and "Hey Nova" in page.assistant_note.text()
    page.assistant.setText("hey")
    assert page.assistant_name() == "" and page.assistant_note.text().startswith("That won't work")


def test_finishing_the_wizard_writes_the_name_only_when_there_is_one(app, settings, tmp_path):
    from red.app.first_run import FirstRunWizard
    from red.app import model_cards
    pc = model_cards.PcFacts("Test GPU", 6.0, 16.0)

    def wizard():
        return FirstRunWizard(settings, hardware=lambda: [], devices=lambda: [], monitor_factory=lambda *a: None,
                              voice_preview=lambda v, t: tmp_path / "x.wav", play=lambda p: None,
                              model_catalog=lambda: (pc, model_cards.catalog(
                                  settings, pc, brain_installed=lambda i: False, ears_installed=lambda i: False)))
    env = settings.home / "config" / ".env"
    w = wizard()
    w.apply()
    assert not env.exists() or "RED_ASSISTANT_NAME=Nova" not in env.read_text(encoding="utf-8")
    assert not env.exists() or "RED_ASSISTANT_NAME=\n" in env.read_text(encoding="utf-8").replace("\r\n", "\n")
    w2 = wizard()
    w2.intro.assistant.setText("nova")
    said = w2.apply()
    assert "RED_ASSISTANT_NAME=Nova" in env.read_text(encoding="utf-8") and "assistant name" in said
