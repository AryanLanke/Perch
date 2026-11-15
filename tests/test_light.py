"""red/light.py: the runner's copy of the model file goes back after a load, and only then."""

from __future__ import annotations

import sys

import pytest

from red import light
from red.light import GPU_MIN, SETTLE_SECONDS, TRIM_GAP_SECONDS, RunnerMemory, RunnerTrim

GB = 1 << 30


class Box:
    """A fake PC: Ollama 10 with runners, their memory and VRAM, a clock."""

    def __init__(self):
        self.now = 0.0
        self.ollama: int | None = 10
        self.kids = {10: [(20, "llama-server.exe"), (21, "conhost.exe")]}
        self.mem = {20: RunnerMemory(int(2.6 * GB), int(0.15 * GB))}
        self.gpu = {20: int(2.9 * GB)}
        self.trimmed: list[int] = []

    def trim(self, pid):
        self.trimmed.append(pid)
        m = self.mem[pid]
        self.mem[pid] = RunnerMemory(m.private_working_set, m.private_working_set)
        return True

    def make(self):
        return RunnerTrim(lambda: self.ollama, children=lambda pid: self.kids.get(pid, []),
                          memory=self.mem.get, vram=lambda: dict(self.gpu), trim=self.trim,
                          clock=lambda: self.now)


def test_a_loaded_runner_is_trimmed_once_its_load_settled():
    box = Box()
    t = box.make()
    assert t.tick() == []                     # just seen: it may still be loading
    box.now = SETTLE_SECONDS - 1
    assert t.tick() == []
    box.now = SETTLE_SECONDS
    assert t.tick() == [20] and box.trimmed == [20] and t.trims == 1
    box.now += 5
    assert t.tick() == []                     # nothing left to give back
    assert box.trimmed == [20]


def test_a_runner_on_the_cpu_is_left_alone():
    box = Box()
    box.gpu = {20: int(0.2 * GB)}             # Lite: it reads the mapped weights every token
    t = box.make()
    t.tick()
    box.now = SETTLE_SECONDS
    assert t.tick() == [] and box.trimmed == []


def test_pages_that_come_back_are_trimmed_again_only_after_the_gap():
    box = Box()
    t = box.make()
    t.tick()
    box.now = SETTLE_SECONDS
    assert t.tick() == [20]
    box.mem[20] = RunnerMemory(int(1.0 * GB), int(0.15 * GB))     # describe_screen, a reload in place
    box.now += 60
    assert t.tick() == []
    box.now = SETTLE_SECONDS + TRIM_GAP_SECONDS
    assert t.tick() == [20] and box.trimmed == [20, 20]


def test_a_small_working_set_or_a_private_one_is_not_trimmed():
    box = Box()
    box.mem[20] = RunnerMemory(int(1.2 * GB), int(1.1 * GB))      # its prompt cache: private, in use
    t = box.make()
    t.tick()
    box.now = SETTLE_SECONDS
    assert t.tick() == [] and box.trimmed == []


def test_a_new_runner_after_a_reload_waits_for_its_own_load():
    box = Box()
    t = box.make()
    t.tick()
    box.now = SETTLE_SECONDS
    assert t.tick() == [20]
    box.kids[10] = [(30, "llama-server.exe")]                   # Ollama loaded the model again
    box.mem[30] = RunnerMemory(int(2.6 * GB), int(0.15 * GB))
    box.gpu = {30: GPU_MIN}
    box.now += 5
    assert t.tick() == []
    assert 20 not in t.first_seen
    box.now += SETTLE_SECONDS
    assert t.tick() == [30]


def test_no_ollama_while_it_restarts_is_fine():
    box = Box()
    box.ollama = None
    t = box.make()
    box.now = 100
    assert t.tick() == [] and t.runners() == []


def test_the_watch_ticks_and_survives_an_error():
    calls = []

    class Trim:
        def tick(self):
            calls.append(1)
            raise RuntimeError("boom")

    w = light.Watch(Trim(), every=0.01).start()
    import time
    deadline = time.monotonic() + 2
    while len(calls) < 3 and time.monotonic() < deadline:
        time.sleep(0.01)
    w.stop()
    assert len(calls) >= 3


def test_watch_follows_the_keepers_current_server(monkeypatch):
    started = []
    monkeypatch.setattr(light.Watch, "start", lambda self: started.append(self) or self)

    class Server:
        pid = 42

    class Keeper:
        server = Server()

    w = light.watch(Keeper())
    if sys.platform != "win32":
        assert w is None
        return
    assert w.runner_trim.ollama_pid() == 42
    Keeper.server = None                                          # mid-restart
    assert w.runner_trim.ollama_pid() is None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_this_process_memory_reads():
    import os
    m = light.runner_memory(os.getpid())
    assert m is not None and m.working_set > 0 and 0 < m.private_working_set <= m.working_set
