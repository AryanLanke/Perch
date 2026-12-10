import sys
from pathlib import Path

import pytest

# Make the red package importable when running pytest from the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class _NoWindows:
    """Tests never look at or activate real windows (see red.windows)."""

    def __init__(self, target):
        self.target = target

    def add_pid(self, pid):
        pass

    def __call__(self):
        return False


@pytest.fixture(autouse=True)
def _no_real_one_perch_mutex(monkeypatch, request):
    """Tests never take or look at the real one-Perch mutex (red/single.py): a Perch running on the
    developer's PC must not change what a test sees. tests/test_single.py checks the functions themselves
    (with a fake kernel32, and a test-only mutex name)."""
    import red.single
    if request.module.__name__.endswith("test_single"):
        return
    monkeypatch.setattr(red.single, "take", lambda *a, **k: red.single.Guard())
    monkeypatch.setattr(red.single, "running", lambda *a, **k: False)


@pytest.fixture(autouse=True)
def _no_window_fronting(monkeypatch):
    import red.windows
    monkeypatch.setattr(red.windows, "watch", _NoWindows)


@pytest.fixture(autouse=True)
def _no_real_song_picks(monkeypatch, tmp_path):
    """No test reads or writes the user's last song picks (RED_HOME\\cache\\taste.json)."""
    import red.taste
    monkeypatch.setattr(red.taste, "_state_path",
                        lambda home: (Path(home) if home else tmp_path) / "cache" / "taste.json")


@pytest.fixture(autouse=True)
def _no_real_searxng(monkeypatch):
    """No test starts Milo's SearXNG, even with RED_HOME pointing at a real install."""
    import red.searxng

    def refuse(settings, **kwargs):
        raise RuntimeError("tests never start SearXNG")

    def no_install(settings, **kwargs):
        pass                    # setup tests: no download, no venv, no pip

    monkeypatch.setattr(red.searxng, "start", refuse)
    monkeypatch.setattr(red.searxng, "install", no_install)


@pytest.fixture(autouse=True)
def _two_calls_unless_asked(monkeypatch):
    """The test fakes answer the router's and the chat's prompts, so tests run the two-call path
    (RED_ONE_CALL=off, still Milo's fallback). tests/test_understand.py turns the one call on."""
    monkeypatch.setenv("RED_ONE_CALL", "off")


@pytest.fixture(autouse=True)
def _always_connected(monkeypatch):
    """Look-ups behave the same whether or not the test machine is online."""
    import red.tools.online
    monkeypatch.setattr(red.tools.online, "connected", lambda: True)


@pytest.fixture(autouse=True)
def _no_real_memory(monkeypatch, tmp_path):
    """No test reads or writes the user's own memory (RED_HOME\\memory), and no learner thread runs."""
    import red.memory
    monkeypatch.setattr(red.memory, "memory_dir", lambda home: tmp_path / "memory")
    monkeypatch.setattr(red.memory.Learner, "start", lambda self: None)
    import red.greeter
    monkeypatch.setattr(red.greeter.Greeter, "start", lambda self: None)   # no real idle checks or hellos
    import red.idle
    monkeypatch.setattr(red.idle.IdleLife, "start", lambda self: None)     # no idle life, no real songs
    import red.plugins
    monkeypatch.setattr(red.plugins, "user_plugins_dir", lambda home: tmp_path / "plugins")   # never the user's
    monkeypatch.setattr(red.plugins, "state_path", lambda home: tmp_path / "config" / "plugins.json")
    import red.conversation
    monkeypatch.setattr(red.conversation.OtherAppGuard, "start", lambda self: self)   # no real mic polling
    import red.chat_window
    monkeypatch.setattr(red.chat_window, "attach_chat_window", lambda app: None)   # no window, no hotkey
    monkeypatch.setattr(red.chat_window, "start_hotkey", _no_hotkey)
    import red.dictation
    monkeypatch.setattr(red.dictation, "attach_dictation", lambda app: None)   # no keyboard hook
    monkeypatch.setattr(red.dictation.KeyWatch, "start", lambda self: _no_hotkey(None, None))


def _no_hotkey(hotkey, callback):
    raise RuntimeError("tests never hook the keyboard")


@pytest.fixture(autouse=True)
def _no_real_browser(monkeypatch):
    """No test finds (and so starts) a real browser; the Windows-default opener is a fake."""
    import red.browser
    monkeypatch.setattr(red.browser, "find_exe", lambda exe: None)


@pytest.fixture(scope="session")
def _packs_with_shelf(tmp_path_factory):
    """Perch's pack and the shelved ones (shelf/companions) side by side, copied once per run."""
    import shutil
    from red import companions
    packs = tmp_path_factory.mktemp("packs-with-shelf")
    for root in (companions.SHIPPED_DIR, companions.SHELF_DIR):
        for folder in root.iterdir():
            if folder.is_dir():
                shutil.copytree(folder, packs / folder.name, ignore=shutil.ignore_patterns("look"))
    return packs


def _shelf_world(monkeypatch, packs) -> None:
    from red import companions, wakeword
    monkeypatch.setattr(companions, "SHIPPED_DIR", packs)
    monkeypatch.setattr(companions, "_NAME_CACHE", {})
    monkeypatch.setattr(companions, "DEFAULT_ID", "red")
    monkeypatch.setattr(wakeword, "NAMES", {**wakeword.NAMES, **wakeword.SHELVED_NAMES})
    monkeypatch.setattr(wakeword, "_MERGED", {**wakeword._MERGED, **wakeword.SHELVED_MERGED})
    monkeypatch.setattr(wakeword, "DEFAULT_CALLED", "red")
    monkeypatch.setattr(wakeword, "WAKE_HOTWORDS", "Hey Milo")


@pytest.fixture
def with_shelf(monkeypatch, _packs_with_shelf):
    """The world before the shelf (2026-12-10): Milo, Remy, Asha, Bruno and Winston shipped (Perch too),
    Milo on duty and "Hey Milo" the wake phrase. The tests of several companions (switching, names, taste,
    voices) run here, so that machinery and the shelved packs stay sound until they come back."""
    _shelf_world(monkeypatch, _packs_with_shelf)
    return _packs_with_shelf


@pytest.fixture(scope="module")
def with_shelf_module(_packs_with_shelf):
    """with_shelf for a module-scoped fixture (the replay runs once per module)."""
    with pytest.MonkeyPatch.context() as mp:
        _shelf_world(mp, _packs_with_shelf)
        yield _packs_with_shelf
