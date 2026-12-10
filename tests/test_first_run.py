"""The first-run wizard and the Start menu launcher, offscreen and with fakes."""

import json
import os
import sys
import time

import pytest

# Written for several companions with Milo on duty: run in that world (tests/conftest.py with_shelf).
pytestmark = pytest.mark.usefixtures("with_shelf")


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from red import companions  # noqa: E402
from red.app import launch  # noqa: E402
from red.app.first_run import FirstRunWizard  # noqa: E402
from red.config import Settings  # noqa: E402
from red.memory import Memory  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication(["test"])


@pytest.fixture
def settings(tmp_path, monkeypatch):
    for key in [k for k in os.environ if k.startswith("RED_")]:
        monkeypatch.delenv(key)
    return Settings(home=tmp_path / "home", llm_url=None, llm_model="qwen3.5-4b", llm_backend="auto",
                    llm_gpu="auto", llm_keep_alive="5m")


class Monitor:
    def __init__(self, on_level, device):
        pass

    def start(self):
        pass

    def stop(self):
        pass


def make_wizard(settings, tmp_path, **kw):
    played = []
    wav = tmp_path / "sample.wav"
    wav.write_bytes(b"RIFF")
    from red.app import model_cards
    pc = model_cards.PcFacts("Test GPU", 6.0, 16.0)
    wizard = FirstRunWizard(settings, hardware=lambda: [("CPU", "Test CPU"), ("GPU", "Test GPU"), ("VRAM", "6 GB"),
                                                        ("RAM", "16 GB"), ("Perch's pick", "qwen3.5-4b")],
                            devices=lambda: [(0, "Built-in Mic"), (2, "USB Mic")], monitor_factory=Monitor,
                            voice_preview=lambda v, t: wav, play=played.append,
                            model_catalog=lambda: (pc, model_cards.catalog(
                                settings, pc, brain_installed=lambda i: False, ears_installed=lambda i: False)),
                            **kw)
    wizard.played = played
    return wizard


def test_the_wizard_has_its_pages_in_order(app, settings, tmp_path):
    w = make_wizard(settings, tmp_path)
    titles = [w.page(i).title() for i in w.pageIds()]
    assert titles == ["Hello", "Your PC", "Faster answers or a lighter PC?", "Brain and ears", "Microphone",
                      "How should I listen?", "Who is Perch for you?", "Download Perch's brain and voice", "All set"]
    assert w.character.companion.count() == 6        # Perch and the shelf (with_shelf)
    assert not w.grab().isNull()


def test_finishing_saves_name_companion_voice_and_personality(app, settings, tmp_path):
    w = make_wizard(settings, tmp_path)
    w.intro.name.setText("Aryan")
    w.intro.about.setPlainText("I build robots\n\nI like tea")
    page = w.character
    page.companion.setCurrentIndex(page.companion.findData("remy"))
    page.voice.setCurrentIndex(page.voice.findData("af_nicole") if page.voice.findData("af_nicole") >= 0 else 1)
    chosen_voice = page.voice.currentData()
    page.humour.setCurrentIndex(page.humour.findData("cheeky"))
    page.temper.setCurrentIndex(page.temper.findData("high"))
    page.persona.setPlainText("Remy, but she teases more.")
    w.mic.page.device_combo.setCurrentIndex(w.mic.page.device_combo.findData(2))
    said = w.apply()
    assert "name: Aryan" in said and "companion: remy" in said
    assert Memory(settings.home).name() == "Aryan"
    assert sorted(f.text for f in Memory(settings.home).facts()) == ["I build robots", "I like tea"] or \
        len(Memory(settings.home).facts()) == 2
    remy = companions.load("remy", home=settings.home)
    assert (remy.humour, remy.temper, remy.voice_id) == ("cheeky", "high", chosen_voice)
    assert remy.persona == "Remy, but she teases more."
    assert companions.active_id(settings.home) == "remy"
    assert "RED_MIC_DEVICE=2" in (settings.home / "config" / ".env").read_text(encoding="utf-8")
    assert launch.first_run_done(settings.home)
    marker = json.loads(launch.marker_path(settings.home).read_text(encoding="utf-8"))
    assert marker["companion"] == "remy"


def test_an_untouched_wizard_writes_almost_nothing(app, settings, tmp_path):
    w = make_wizard(settings, tmp_path)
    w.apply()
    assert not (settings.home / "companions").exists() or not any((settings.home / "companions").rglob("*.toml"))
    assert Memory(settings.home).name() in (None, "")
    assert companions.active_id(settings.home) == "red"
    env = (settings.home / "config" / ".env")
    text = env.read_text(encoding="utf-8") if env.exists() else ""
    for key in ("RED_KEEP_LOADED", "RED_MIC_MODE", "RED_DICTATION_HOTKEY"):
        assert not any(line.startswith(key + "=") for line in text.splitlines())   # defaults stay Perch's own


def test_what_you_do_and_want_help_with_go_into_the_profile(app, settings, tmp_path):
    w = make_wizard(settings, tmp_path)
    w.intro.name.setText("Sam")
    w.intro.work.setText("  game   developer ")
    w.intro.help.setText("writing code\nand reminders")
    said = w.apply()
    assert "what you do" in said and "what you'd like help with" in said
    memory = Memory(settings.home)
    profile = memory.profile_for_prompt().splitlines()
    assert profile[:3] == ["Name: Sam", "Work: game developer", "Help with: writing code and reminders"]
    assert memory.facts() == []                         # profile lines, not facts


def test_profile_fields_replace_their_own_line(tmp_path):
    from red.app.first_run import set_profile_field
    memory = Memory(tmp_path)
    memory.save_profile("# About you\n\nName: Sam\nWork: student\nLikes: tea\n")
    assert set_profile_field(memory, "Work", "nurse")
    assert not set_profile_field(memory, "Help with", "   ")
    assert set_profile_field(memory, "Help with", "x" * 500)
    text = memory.profile()
    assert "Work: nurse" in text and "student" not in text and "Likes: tea" in text
    assert text.count("Help with:") == 1 and len(text.split("Help with: ")[1].splitlines()[0]) == 200


def test_keep_the_brain_loaded_in_plain_words(app, settings, tmp_path):
    w = make_wizard(settings, tmp_path)
    page = w.light
    assert page.choice.currentData() == "" and page.values() == {}       # Perch picks for the PC
    labels = [page.choice.itemText(i) for i in range(page.choice.count())]
    assert labels[0].endswith("(recommended)") and any("lightest" in t for t in labels)
    page.choice.setCurrentIndex(page.choice.findData("talking"))
    assert "couple of seconds longer" in page.explain.text()
    w.apply()
    assert "RED_KEEP_LOADED=talking" in (settings.home / "config" / ".env").read_text(encoding="utf-8")


def test_mic_mode_and_dictation_key(app, settings, tmp_path):
    w = make_wizard(settings, tmp_path)
    page = w.listening
    assert page.mode.currentData() == "name" and page.values() == {}
    assert page.hotkey_words() == "Ctrl + Windows key"
    page.mode.setCurrentIndex(page.mode.findData("button"))
    page.dictation.setCurrentIndex(page.dictation.findData("off"))
    assert page.hotkey_words() is None
    w.apply()
    env = (settings.home / "config" / ".env").read_text(encoding="utf-8")
    assert "RED_MIC_MODE=button" in env and "RED_DICTATION_HOTKEY=off" in env


def test_the_last_page_says_how_to_call_the_companion_you_picked(app, settings, tmp_path):
    from red.app.first_run import done_text
    w = make_wizard(settings, tmp_path)
    w.character.companion.setCurrentIndex(w.character.companion.findData("asha"))
    w.done.initializePage()
    text = w.done.text.text()
    assert "\"Hey Perch\" calls Asha; then just say \"Asha\"" in text
    assert "hold Ctrl + Windows key and talk" in text
    assert "microphone button" in done_text("Remy", "button", None) and "hold" not in done_text("Remy", "button")


def test_the_new_settings_are_listed_in_env_example():
    from red.app.env_file import EXAMPLE_ENV
    example = EXAMPLE_ENV.read_text(encoding="utf-8")
    for key in ("RED_KEEP_LOADED", "RED_MIC_MODE", "RED_DICTATION_HOTKEY"):
        assert key in example


def test_the_voice_sample_button_plays_what_the_helper_makes(app, settings, tmp_path):
    w = make_wizard(settings, tmp_path)
    w.character.sample.click()
    assert [p.name for p in w.played] == ["sample.wav"]

    def missing(voice, text):
        raise FileNotFoundError("kokoro.onnx")
    w.character.voice_preview = missing
    w.character.sample.click()
    assert "kokoro.onnx" in w.character.note.text() and len(w.played) == 1


def wait_for(app, condition, seconds=20):
    end = time.time() + seconds
    while time.time() < end and not condition():
        app.processEvents()
        time.sleep(0.02)
    assert condition()


def test_the_download_page_runs_setup_and_shows_its_output(app, settings, tmp_path):
    w = make_wizard(settings, tmp_path,
                    download_command=[sys.executable, "-c", "print('Downloading model 1 of 2'); print('done')"])
    page = w.downloads
    page.start()
    wait_for(app, lambda: not page.running())
    app.processEvents()
    assert page.finished_ok and "Downloading model 1 of 2" in page.log.toPlainText()
    assert "Everything Perch needs is here" in page.status.text()
    failing = make_wizard(settings, tmp_path, download_command=[sys.executable, "-c", "raise SystemExit(3)"])
    failing.downloads.start()
    wait_for(app, lambda: not failing.downloads.running())
    app.processEvents()
    assert not failing.downloads.finished_ok and "later" in failing.downloads.status.text()


def test_after_the_downloads_the_speed_test_picks_the_tier(app, settings, tmp_path):
    w = make_wizard(settings, tmp_path, download_command=[sys.executable, "-c", "print('done')"],
                    bench_command=[sys.executable, "-c",
                                   "import os; print('Tier: Plus (a 6 GB GPU). Model qwen3.5-4b.'); "
                                   "print(os.environ['RED_HOME'])"])
    page = w.downloads
    page.start()
    wait_for(app, lambda: not page.running())
    app.processEvents()
    assert page.finished_ok and page.step == 1
    assert "Tier: Plus (a 6 GB GPU)" in page.status.text()
    assert str(settings.home) in page.log.toPlainText()          # the test runs on this RED_HOME
    slow = make_wizard(settings, tmp_path, download_command=[sys.executable, "-c", "print('done')"],
                       bench_command=[sys.executable, "-c", "raise SystemExit(2)"])
    slow.downloads.start()
    wait_for(app, lambda: not slow.downloads.running())
    app.processEvents()
    # The models are there, so the page is done; Perch starts with the hardware's pick.
    assert slow.downloads.finished_ok and "speed test didn't finish" in slow.downloads.status.text()


def test_the_real_wizard_runs_the_speed_test_after_setup(app, settings, tmp_path):
    from red.app.first_run import DownloadPage
    page = DownloadPage(settings)
    assert [s[-1] for s in page.steps] == ["setup", "--apply"]
    assert page.steps[1][1:3] == ["-m", "red.bench"]


# --- the launcher ---------------------------------------------------------------------------------------

def test_install_root_is_found_from_the_embedded_python(tmp_path):
    (tmp_path / "python").mkdir()
    (tmp_path / "app" / "red").mkdir(parents=True)
    exe = tmp_path / "python" / "pythonw.exe"
    exe.write_bytes(b"")
    assert launch.install_root(str(exe)) == tmp_path.resolve()
    other = tmp_path / "somewhere" / "python.exe"
    other.parent.mkdir()
    other.write_bytes(b"")
    assert launch.install_root(str(other)) is None


def test_first_launch_runs_the_wizard_then_starts_red(tmp_path, monkeypatch):
    for key in [k for k in os.environ if k.startswith("RED_")]:
        monkeypatch.delenv(key)
    monkeypatch.setenv("RED_HOME", str(tmp_path))
    calls = []
    code = launch.main(wizard=lambda s: calls.append("wizard") or True, start=lambda: calls.append("start"),
                       running=lambda: False)
    assert code == 0 and calls == ["wizard", "start"]
    launch.mark_first_run_done(tmp_path)
    calls.clear()
    launch.main(wizard=lambda s: calls.append("wizard") or True, start=lambda: calls.append("start"),
                running=lambda: False)
    assert calls == ["start"]                                # done once: no wizard again


def test_closing_the_wizard_starts_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("RED_HOME", str(tmp_path))
    calls = []
    launch.main(wizard=lambda s: False, start=lambda: calls.append("start"), running=lambda: False)
    assert calls == [] and not launch.first_run_done(tmp_path)


def test_when_red_is_running_the_start_menu_opens_the_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("RED_HOME", str(tmp_path))
    launch.mark_first_run_done(tmp_path)
    calls = []
    code = launch.main(start=lambda: calls.append("start"), running=lambda: True,
                       open_settings=lambda s: calls.append("settings") or 0)
    assert code == 0 and calls == ["settings"]
