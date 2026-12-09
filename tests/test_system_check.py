"""W5 step 4: System Check, one app window at a time, and what a Save says it changed."""

import os
import time
import uuid

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from red import doctor  # noqa: E402
from red.app import system_check as sc  # noqa: E402
from red.app.main_window import TITLES, MainWindow, changed_settings, env_values  # noqa: E402
from red.app.single import SingleInstance, pipe_name  # noqa: E402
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


def spin(app, until, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not until():
        app.processEvents()
        time.sleep(0.01)
    return until()


CHECKS = [doctor.Check(doctor.OK, "Python 3.11.9"), doctor.Check(doctor.FAIL, "Ollama isn't answering", "Start Perch once"),
          doctor.Check(doctor.WARN, "No microphone found", "Plug one in"), doctor.Check(doctor.OK, "Voice models are here")]


# --- System Check ----------------------------------------------------------------------------

def test_problems_come_first_then_warnings_then_what_is_fine(app, settings):
    page = sc.SystemCheckPage(settings, checks=lambda: list(CHECKS), threaded=False, auto_run=False)
    assert page.summary.text() == "Not checked yet."
    page.run()
    assert [c.status for c in page.results] == ["fail", "warn", "ok", "ok"]
    assert page.summary.text() == "1 problem and 1 warning, 2 fine."
    assert [state.text() for state, _ in page.rows] == ["Problem", "Warning", "Fine", "Fine"]
    assert page.button.isEnabled() and not page.running
    frames = page.findChildren(QtWidgets.QFrame, "card")
    assert [f.accessibleName() for f in frames][:2] == ["Problem: Ollama isn't answering",
                                                         "Warning: No microphone found"]
    assert not page.grab().isNull()


def test_all_good_says_so(app, settings):
    page = sc.SystemCheckPage(settings, checks=lambda: [doctor.Check(doctor.OK, "A"), doctor.Check(doctor.OK, "B")],
                              threaded=False, auto_run=False)
    page.run()
    assert page.summary.text() == "All good: 2 things checked."


def test_a_broken_check_is_shown_not_left_checking(app, settings):
    def boom():
        raise RuntimeError("no nvidia-smi")
    page = sc.SystemCheckPage(settings, checks=boom, threaded=False, auto_run=False)
    page.run()
    assert page.results[0].status == "fail" and "no nvidia-smi" in page.results[0].title
    assert page.button.isEnabled() and not page.running


def test_the_checks_run_off_the_screens_thread(app, settings):
    import threading
    seen = []

    def slow():
        seen.append(threading.current_thread().name)
        return list(CHECKS)
    page = sc.SystemCheckPage(settings, checks=slow, threaded=True, auto_run=False)
    page.run()
    assert page.summary.text() == "Checking…" and not page.button.isEnabled()
    assert spin(app, lambda: bool(page.results))
    assert seen == ["system-check"] and page.button.isEnabled()
    page.run()
    page.run()                                                     # a second press while running does nothing
    assert spin(app, lambda: not page.running)
    assert seen == ["system-check", "system-check"]


def test_red_running_looks_at_the_pid_file_only(settings, monkeypatch):
    from red import background
    monkeypatch.setattr(background, "read_pid", lambda home: 4242)
    monkeypatch.setattr(background, "is_running", lambda pid: pid == 4242)
    assert sc.red_running(settings.home) == doctor.Check(doctor.OK, "Perch is running (process 4242)")
    monkeypatch.setattr(background, "is_running", lambda pid: False)
    check = sc.red_running(settings.home)
    assert check.status == doctor.WARN and "Start menu" in check.fix
    monkeypatch.setattr(background, "read_pid", lambda home: None)
    assert sc.red_running(settings.home).status == doctor.WARN


def test_the_tab_checks_the_pc_the_first_time_it_is_opened(app, settings):
    ran = []
    window = MainWindow(settings, hardware=lambda: [], model_rows=lambda s: [], devices=lambda: [],
                        system_checks=lambda: ran.append(1) or list(CHECKS))
    assert window.tabs.tabText(1) == "System Check" and TITLES[1] == "System Check"
    assert ran == []                                               # not before it is looked at
    window.tabs.setCurrentIndex(1)
    assert spin(app, lambda: bool(window.system_page.results))
    window.tabs.setCurrentIndex(0)
    window.tabs.setCurrentIndex(1)
    assert ran == [1]                                              # and not again by just coming back
    quiet = MainWindow(settings, hardware=lambda: [], model_rows=lambda s: [], devices=lambda: [])
    quiet.tabs.setCurrentIndex(1)
    assert quiet.system_page.results == []                         # a test that fakes the rows never reads the PC


# --- one window at a time --------------------------------------------------------------------

def test_a_second_launch_tells_the_first_to_show_and_does_not_open_another(app):
    name = f"red-test-{uuid.uuid4().hex}"
    shown = []
    first = SingleInstance("x", lambda: shown.append(1), name=name)
    second = SingleInstance("x", lambda: shown.append(2), name=name)
    import threading

    def claim_in_another_thread(instance):
        """The second launch is another process: it blocks on its own while the first one's loop runs."""
        result = []
        worker = threading.Thread(target=lambda: result.append(instance.claim()))
        worker.start()
        assert spin(app, lambda: not worker.is_alive(), seconds=5)
        worker.join()
        return result[0]
    try:
        assert first.claim() is True
        assert claim_in_another_thread(second) is False            # it asked the first to show, and is told no
        assert spin(app, lambda: shown == [1])
        assert second.server is None
        third = SingleInstance("x", lambda: shown.append(3), name=name)
        assert claim_in_another_thread(third) is False
        assert spin(app, lambda: shown == [1, 1])
    finally:
        first.close()
    again = SingleInstance("x", lambda: None, name=name)           # the first is gone: the next launch is the first
    try:
        assert again.claim() is True
    finally:
        again.close()


def test_the_pipe_is_named_for_the_home():
    assert pipe_name("D:\\RED") == pipe_name("d:\\red") and pipe_name("D:\\RED") != pipe_name("D:\\other")
    assert pipe_name("D:\\RED").startswith("red-app-")


def test_the_app_shows_the_open_window_instead_of_opening_a_second(app, settings, monkeypatch, capsys):
    from red import app as red_app
    from red.app import single as single_mod
    name = f"red-test-{uuid.uuid4().hex}"
    monkeypatch.setattr(single_mod, "pipe_name", lambda home: name)
    holder = SingleInstance(settings.home, lambda: None, name=name)
    assert holder.claim()
    try:
        assert red_app.main(settings) == 0                         # no event loop: it never got past the claim
        assert "already open" in capsys.readouterr().out
    finally:
        holder.close()


# --- what a Save says -------------------------------------------------------------------------

def test_env_values_reads_keys_without_comments_or_quotes():
    text = "# a comment\nRED_HOTKEY=<ctrl>+<alt>+r  # the key\nRED_VOICE='af_heart'\n\nNOT A LINE\nRED_EMPTY=\n"
    assert env_values(text) == {"RED_HOTKEY": "<ctrl>+<alt>+r", "RED_VOICE": "af_heart", "RED_EMPTY": ""}


def test_changed_settings_lists_only_what_changed_in_words():
    before = "RED_HOTKEY=<ctrl>+<alt>+r\nRED_VOICE=af_heart\n"
    values = {"RED_HOTKEY": "<ctrl>+<alt>+r", "RED_VOICE": "af_bella", "RED_WHISPER_MODEL": "small.en",
              "RED_WHISPER_DEVICE": "cpu", "RED_ASSISTANT_NAME": "", "RED_SOMETHING_NEW": "1"}
    assert changed_settings(before, values) == ["voice", "speech model", "something new"]


def test_the_save_line_names_what_needs_a_restart(app, settings, tmp_path):
    saved = {}
    window = MainWindow(settings, save=lambda s, v: saved.update(v) or tmp_path / ".env",
                        hardware=lambda: [], model_rows=lambda s: [], devices=lambda: [])
    window.general_page.hotkey.setText("Ctrl+Alt+K")
    assert window.save()
    text = window.status.text()
    assert "Perch uses the new" in text and "hotkey" in text and "after it restarts" in text
    assert "look, size and place apply right away" in text
