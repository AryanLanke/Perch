"""One voice Perch at a time (red/single.py): a second start stops, the launcher doesn't start one."""

import sys

import pytest

from red import background, single


class FakeKernel:
    """CreateMutexW / OpenMutexW / CloseHandle over a set of names."""

    def __init__(self, taken=()):
        self.names = set(taken)
        self.closed = []
        self.error = 0

    def CreateMutexW(self, attrs, owner, name):  # noqa: N802
        self.error = single.ERROR_ALREADY_EXISTS if name in self.names else 0
        self.names.add(name)
        return 7

    def OpenMutexW(self, access, inherit, name):  # noqa: N802
        return 9 if name in self.names else 0

    def CloseHandle(self, handle):  # noqa: N802
        self.closed.append(handle)
        return True


def test_the_first_perch_takes_it_and_a_second_is_refused():
    k = FakeKernel()
    guard = single.take("x", kernel32=k, last_error=lambda: k.error)
    assert guard is not None and guard.handle == 7
    assert single.take("x", kernel32=k, last_error=lambda: k.error) is None
    assert k.closed == [7]                       # the second one let its handle go at once
    assert single.running("x", kernel32=k) and not single.running("y", kernel32=k)
    guard.release()
    guard.release()                              # twice is harmless
    assert k.closed == [7, 9, 7]                 # running() closed what it opened, release() its own


def test_a_mutex_that_cant_be_made_never_blocks_perch():
    class Broken(FakeKernel):
        def CreateMutexW(self, *a):  # noqa: N802
            return 0
    assert single.take("x", kernel32=Broken(), last_error=lambda: 5) is not None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows mutexes")
def test_the_real_mutex():
    name = "Local\\Perch-voice-test-" + str(id(object()))     # never Perch's own name
    assert not single.running(name)
    first = single.take(name)
    assert first is not None and first.handle and single.running(name)
    assert single.take(name) is None
    first.release()
    assert not single.running(name)


def test_a_second_voice_perch_stops_before_loading_anything(tmp_path, monkeypatch):
    from red import __main__ as main_mod
    from red.config import load_settings
    for key in [k for k in __import__("os").environ if k.startswith("RED_")]:
        monkeypatch.delenv(key)
    settings = load_settings(tmp_path)
    (tmp_path / "logs").mkdir(parents=True, exist_ok=True)
    background.pid_file(tmp_path).write_text(str(__import__("os").getpid()), encoding="ascii")
    monkeypatch.setattr(single, "take", lambda *a, **k: None)          # another Perch holds it
    monkeypatch.setattr(main_mod, "connect", lambda s: pytest.fail("must not start the model"))

    class Args:
        cmd, dry_run, typed = None, False, False
    assert main_mod._run_with_model(Args(), settings) == 0
    assert not background.pid_file(tmp_path).exists()   # the watchdog must not take it for a crash


def test_typed_mode_never_asks(tmp_path, monkeypatch):
    from red import __main__ as main_mod
    asked = []
    monkeypatch.setattr(single, "take", lambda *a, **k: asked.append(1))

    class Args:
        cmd, dry_run, typed = None, False, True
    monkeypatch.setattr(main_mod, "connect", lambda s: (_ for _ in ()).throw(main_mod.LLMError("stop here")))
    from red.config import load_settings
    for key in [k for k in __import__("os").environ if k.startswith("RED_")]:
        monkeypatch.delenv(key)
    main_mod._run_with_model(Args(), load_settings(tmp_path))
    assert asked == []


def test_the_launcher_starts_nothing_when_a_perch_is_on(tmp_path, monkeypatch):
    started = []
    monkeypatch.setattr(single, "running", lambda *a, **k: True)
    assert background._start_if_needed(tmp_path, popen=lambda *a, **k: started.append(a)) is False
    assert started == []


def test_the_watchdog_leaves_a_running_perch_alone(tmp_path, monkeypatch):
    background.pid_file(tmp_path).parent.mkdir(parents=True, exist_ok=True)
    background.pid_file(tmp_path).write_text("424242", encoding="ascii")
    monkeypatch.setattr(background, "is_running", lambda pid, runner=None: False)
    monkeypatch.setattr(single, "running", lambda *a, **k: True)
    dog = background.Watchdog(tmp_path, popen=lambda *a, **k: pytest.fail("must not start Perch"))
    assert dog.check(0.0) is False
    assert not background.pid_file(tmp_path).exists()
