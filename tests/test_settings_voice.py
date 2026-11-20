import os
from pathlib import Path

import pytest

from red.config import load_settings

VOICE_VARS = ("RED_HOTKEY", "RED_WAKEWORD", "RED_WAKEWORD_THRESHOLD", "RED_WHISPER_MODEL",
              "RED_WHISPER_DEVICE", "RED_PIPER_VOICE", "RED_MIC_DEVICE")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in VOICE_VARS:
        monkeypatch.delenv(name, raising=False)
    yield
    for name in VOICE_VARS:  # load_dotenv puts .env values into os.environ
        os.environ.pop(name, None)


def test_voice_defaults(tmp_path):
    s = load_settings(tmp_path)
    assert s.hotkey == "<ctrl>+<alt>+r"
    assert s.wakeword == "hey_red"
    assert s.wakeword_threshold == 0.5
    assert s.whisper_model == "small" and s.whisper_device == "cpu"
    assert s.piper_voice == "en_US-lessac-medium"
    assert s.mic_device is None
    assert s.repos_path == tmp_path / "config" / "repos.toml"
    assert s.allowlist_path == tmp_path / "config" / "allowlist.toml"
    assert s.command_log_path == tmp_path / "logs" / "commands.jsonl"


def test_voice_settings_from_env_file_and_env(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / ".env").write_text(
        "RED_HOTKEY=Ctrl+Shift+Space\nRED_WAKEWORD=off\nRED_WHISPER_DEVICE=AUTO\n"
        "RED_MIC_DEVICE=USB\nRED_WAKEWORD_THRESHOLD=0.35\n", encoding="utf-8")
    s = load_settings(tmp_path)
    assert s.hotkey == "Ctrl+Shift+Space"
    assert s.wakeword is None
    assert s.whisper_device == "auto"
    assert s.mic_device == "USB"
    assert s.wakeword_threshold == 0.35


def test_empty_values_mean_defaults(tmp_path, monkeypatch):
    monkeypatch.setenv("RED_HOTKEY", "")
    monkeypatch.setenv("RED_WAKEWORD", " ")
    s = load_settings(tmp_path)
    assert s.hotkey == "<ctrl>+<alt>+r" and s.wakeword == "hey_red"


@pytest.mark.parametrize("name, value", [("RED_WHISPER_DEVICE", "tpu"),
                                         ("RED_WAKEWORD_THRESHOLD", "loud"),
                                         ("RED_WAKEWORD_THRESHOLD", "1.5")])
def test_bad_voice_values(tmp_path, monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=name):
        load_settings(tmp_path)


def test_repos_file_uses_settings(tmp_path, monkeypatch):
    from red.tools import git_sync
    monkeypatch.setenv("RED_HOME", str(tmp_path))
    assert git_sync.repos_file() == tmp_path / "config" / "repos.toml"


def test_search_engine_and_contacts_settings(tmp_path, monkeypatch):
    monkeypatch.delenv("RED_SEARCH_ENGINE", raising=False)
    s = load_settings(tmp_path)
    assert s.search_engine == "google"
    assert s.contacts_path == tmp_path / "config" / "contacts.toml"
    monkeypatch.setenv("RED_SEARCH_ENGINE", "DuckDuckGo")
    assert load_settings(tmp_path).search_engine == "duckduckgo"
    monkeypatch.setenv("RED_SEARCH_ENGINE", "altavista")
    assert load_settings(tmp_path).search_engine == "google"


def test_contacts_example_parses():
    from red.tools.mail import load_contacts
    example = Path(__file__).resolve().parent.parent / "contacts.example.toml"
    assert load_contacts(example) == {"mom": "mom@example.com"}


def test_tools_with_details_expose_last_details():
    from red.tools import default_registry
    registry = default_registry()
    for name in ("find_file", "check_repos"):
        assert getattr(registry.get(name), "last_details", None) == ""


def test_the_microphone_shortcut_setting(monkeypatch, tmp_path):
    from red.config import load_settings
    monkeypatch.delenv("RED_MIC_HOTKEY", raising=False)
    assert load_settings(tmp_path).mic_hotkey == "<ctrl>+<alt>+m"
    monkeypatch.setenv("RED_MIC_HOTKEY", "off")
    assert load_settings(tmp_path).mic_hotkey is None
    monkeypatch.setenv("RED_MIC_HOTKEY", "Ctrl+Shift+M")
    assert load_settings(tmp_path).mic_hotkey == "Ctrl+Shift+M"


A2G_VARS = ("RED_UNFINISHED_WAIT", "RED_TAKE_BACK_SECONDS", "RED_CUT_LOG_SECONDS",
            "RED_PAUSE_LEARNING", "RED_MIC_MODE")


@pytest.fixture
def clean_a2g(monkeypatch):
    for name in A2G_VARS:
        monkeypatch.delenv(name, raising=False)
    yield
    for name in A2G_VARS:
        os.environ.pop(name, None)


def test_never_cut_off_defaults(tmp_path, clean_a2g):
    s = load_settings(tmp_path)
    assert s.unfinished_wait_seconds == 2.5
    assert s.take_back_seconds == 2.5
    assert s.cut_log_seconds == 3.0
    assert s.pause_learning is True
    assert s.mic_mode == "name"


def test_never_cut_off_from_env(tmp_path, monkeypatch, clean_a2g):
    monkeypatch.setenv("RED_UNFINISHED_WAIT", "3.0")
    monkeypatch.setenv("RED_TAKE_BACK_SECONDS", "2.0")
    monkeypatch.setenv("RED_CUT_LOG_SECONDS", "1.0")
    monkeypatch.setenv("RED_PAUSE_LEARNING", "off")
    monkeypatch.setenv("RED_MIC_MODE", "button")
    s = load_settings(tmp_path)
    assert s.unfinished_wait_seconds == 3.0 and s.take_back_seconds == 2.0
    assert s.cut_log_seconds == 1.0 and s.pause_learning is False and s.mic_mode == "button"


@pytest.mark.parametrize("name, value", [("RED_UNFINISHED_WAIT", "0.5"),
                                         ("RED_UNFINISHED_WAIT", "9"),
                                         ("RED_UNFINISHED_WAIT", "soon"),
                                         ("RED_TAKE_BACK_SECONDS", "-1"),
                                         ("RED_CUT_LOG_SECONDS", "6"),
                                         ("RED_MIC_MODE", "telepathy")])
def test_bad_never_cut_off_values(tmp_path, monkeypatch, clean_a2g, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=name):
        load_settings(tmp_path)


def test_mic_mode_accepts_the_three_ways(tmp_path, monkeypatch, clean_a2g):
    for mode in ("name", "always", "button"):
        monkeypatch.setenv("RED_MIC_MODE", mode)
        assert load_settings(tmp_path).mic_mode == mode
