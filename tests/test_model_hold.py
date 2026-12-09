"""red/light.py ModelHold (docs/archive/plan-v1.md A2c2 step 3): the model leaves memory when nobody needs it, and comes
back on the wake. A fake clock, fake windows and fake VRAM: no Ollama, no real windows."""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import pytest

from red import light, llm
from red.config import load_settings
from red.light import BUSY_GRACE_SECONDS, OTHER_GPU_MIN, TALKING_GRACE_SECONDS, ModelHold, keep_seconds

GB = 1 << 30
RUNNER = 20


class PC:
    """A fake PC: the model's runner on the GPU, the window in front, other programs' VRAM."""

    def __init__(self, keep=900.0):
        self.now = 0.0
        self.front = SimpleNamespace(kind="editor", exe="code.exe", full_screen=False)
        self.vram = {RUNNER: int(2.9 * GB), 300: int(0.2 * GB)}
        self.exes = {300: "chrome.exe"}
        self.requests = 0
        self.busy = False
        self.unloaded = 0
        self.loaded = threading.Event()
        self.fail_unload = False
        self.last_input = None             # the clock time of the last keyboard or mouse input; None: unknown
        self.hold = ModelHold(keep, unload=self.unload, load=self.loaded.set, foreground=lambda: self.front,
                              gpu_by_pid=lambda: dict(self.vram), own_pids=lambda: [RUNNER],
                              exe_of=self.exes.get, requests=lambda: self.requests,
                              busy=lambda: self.busy, clock=lambda: self.now,
                              input_idle=lambda: None if self.last_input is None else self.now - self.last_input)

    def unload(self):
        if self.fail_unload:
            raise OSError("Ollama is busy")
        self.unloaded += 1

    def at(self, seconds):
        self.now = seconds
        return self.hold.tick()


def test_keep_seconds_reads_the_wizards_choices():
    assert keep_seconds("", gpu=True) == 15 * 60          # Standard and Plus
    assert keep_seconds("", gpu=False) == 5 * 60          # Lite
    assert keep_seconds("always", gpu=True) is None
    assert keep_seconds("talking", gpu=True) == TALKING_GRACE_SECONDS
    assert keep_seconds("15m", gpu=False) == 900 and keep_seconds("5m", gpu=True) == 300
    assert keep_seconds("90s", gpu=True) == 90 and keep_seconds("1h", gpu=True) == 3600
    assert keep_seconds("2", gpu=True) == 120              # a bare number is minutes


def test_it_goes_after_the_set_time_with_no_words():
    pc = PC(keep=900)
    assert pc.at(899) is None and pc.unloaded == 0 and pc.hold.wanted()
    assert "nobody talked for 15 min" in pc.at(900)
    assert pc.unloaded == 1 and not pc.hold.wanted()
    assert pc.at(2000) is None and pc.unloaded == 1        # once


def test_never_during_a_turn_and_the_time_counts_from_its_end():
    pc = PC(keep=300)
    pc.busy = True
    assert pc.at(1000) is None                             # a long conversation
    pc.busy = False
    assert pc.at(1299) is None
    assert pc.at(1300) is not None


def test_any_prompt_means_it_is_loaded_and_in_use():
    pc = PC(keep=300)
    pc.at(300)
    assert not pc.hold.wanted()
    pc.requests += 1                                       # the memory learner, a typed message
    assert pc.at(310) is None and pc.hold.wanted()
    assert pc.at(609) is None and pc.at(610) is not None


@pytest.mark.parametrize("front", [
    SimpleNamespace(kind="game", exe="eldenring.exe", full_screen=True),
    SimpleNamespace(kind="full_screen", exe="vlc.exe", full_screen=True),
    SimpleNamespace(kind="editor", exe="code.exe", full_screen=True),     # an editor in F11
])
def test_a_game_or_full_screen_gives_the_gpu_back_even_when_always_loaded(front):
    pc = PC(keep=None)
    pc.front = front
    assert pc.at(BUSY_GRACE_SECONDS - 1) is None           # just talked: a follow-up may come
    reason = pc.at(BUSY_GRACE_SECONDS)
    assert reason and "in front" in reason and front.exe in reason
    assert pc.unloaded == 1


def test_a_call_or_an_editor_in_front_keeps_it():
    pc = PC(keep=None)
    for kind in ("call", "editor", "browser", "desktop", "none"):
        pc.front = SimpleNamespace(kind=kind, exe="x.exe", full_screen=False)
        assert pc.at(pc.now + 100) is None
    assert pc.unloaded == 0


def test_another_program_on_the_graphics_card_gets_it():
    pc = PC(keep=None)
    pc.vram[400] = OTHER_GPU_MIN + GB // 2
    pc.exes[400] = "blender.exe"
    assert "blender.exe is using 1.5 GB of the graphics card" == pc.at(60)


def test_windows_compositor_and_small_programs_dont_count():
    pc = PC(keep=None)
    pc.vram[500] = 2 * GB
    pc.exes[500] = "dwm.exe"
    pc.vram[300] = OTHER_GPU_MIN - 1
    assert pc.at(60) is None


def test_on_the_cpu_another_gpu_program_is_no_reason():
    pc = PC(keep=None)
    pc.vram[RUNNER] = 0                                    # Lite: the model is in RAM
    pc.vram[400] = 3 * GB
    assert pc.at(60) is None


def test_the_wake_loads_it_again_in_the_background():
    pc = PC(keep=300)
    pc.at(300)
    pc.now = 400
    thread = pc.hold.wake()
    assert thread is not None and pc.loaded.wait(2)
    thread.join(2)
    assert pc.hold.wanted() and pc.hold.loads == 1 and pc.hold.last_used == 400
    assert pc.hold.wake() is None and pc.hold.loads == 1   # already loaded: nothing to do
    assert pc.at(699) is None and pc.at(700) is not None   # the time starts again at the wake


def test_no_unload_while_it_loads():
    pc = PC(keep=None)
    pc.hold.loaded = False
    gate = threading.Event()
    pc.hold.load = gate.wait
    pc.hold.wake()
    pc.front = SimpleNamespace(kind="game", exe="game.exe", full_screen=True)
    assert pc.at(100) is None                              # it's still loading for the user
    gate.set()
    pc.hold._loading.join(2)
    assert pc.at(200) is not None


def test_a_failed_unload_is_tried_again():
    pc = PC(keep=60)
    pc.fail_unload = True
    assert pc.at(60) is None and pc.hold.wanted()
    pc.fail_unload = False
    assert pc.at(65) is not None and pc.unloaded == 1


def test_the_watch_ticks_the_hold_and_the_trim():
    ticks = []

    class Part:
        def __init__(self, name):
            self.name = name

        def tick(self):
            ticks.append(self.name)
            if self.name == "hold":
                raise RuntimeError("boom")              # one failing part never stops the other

    w = light.Watch(Part("trim"), hold=Part("hold"))
    w.tick()
    assert ticks == ["hold", "trim"]


def test_make_hold_follows_the_setting_and_the_tier(tmp_path, monkeypatch):
    monkeypatch.delenv("RED_KEEP_LOADED", raising=False)
    client = SimpleNamespace(unload=lambda: None, warm=lambda: None, requests=0)
    monkeypatch.setattr(light, "_has_gpu", lambda s: True)
    assert light.make_hold(load_settings(tmp_path), client).keep == 900
    monkeypatch.setattr(light, "_has_gpu", lambda s: False)
    assert light.make_hold(load_settings(tmp_path), client).keep == 300
    monkeypatch.setenv("RED_KEEP_LOADED", "always")
    assert light.make_hold(load_settings(tmp_path), client).keep is None
    monkeypatch.setenv("RED_KEEP_LOADED", "talking")
    assert light.make_hold(load_settings(tmp_path), client).keep == TALKING_GRACE_SECONDS


def test_has_gpu_reads_the_tier_file(tmp_path, monkeypatch):
    import json
    settings = load_settings(tmp_path)
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "config" / "tier.json").write_text(json.dumps({"tier": {"name": "lite"}}), encoding="utf-8")
    assert light._has_gpu(settings) is False
    (tmp_path / "config" / "tier.json").write_text(json.dumps({"tier": {"name": "plus"}}), encoding="utf-8")
    assert light._has_gpu(settings) is True


@pytest.mark.parametrize("value, kept", [("always", "always"), ("Talking", "talking"), ("15m", "15m"),
                                         ("90 s", "90s"), ("", "")])
def test_red_keep_loaded_setting(tmp_path, monkeypatch, value, kept):
    monkeypatch.setenv("RED_KEEP_LOADED", value)
    assert load_settings(tmp_path).keep_loaded == kept


def test_red_keep_loaded_rejects_nonsense(tmp_path, monkeypatch):
    monkeypatch.setenv("RED_KEEP_LOADED", "forever")
    with pytest.raises(ValueError, match="RED_KEEP_LOADED"):
        load_settings(tmp_path)


def test_ollama_unload_asks_for_keep_alive_zero(monkeypatch):
    posts = []
    monkeypatch.setattr(llm, "_post_json", lambda url, body, timeout=None: posts.append((url, body)) or {})
    client = llm.OllamaClient("http://127.0.0.1:5000/", "qwen3.5:4b-q4_K_M-text",
                              vision_model="qwen3.5:4b-q4_K_M")
    client.unload()
    assert posts == [("http://127.0.0.1:5000/api/generate", {"model": "qwen3.5:4b-q4_K_M-text", "keep_alive": 0})]
    assert client.requests == 0                            # an unload isn't a prompt


def test_keep_model_warm_skips_the_ping_while_unloaded():
    import red.__main__ as cli
    calls, wanted, stop = [], [False], threading.Event()
    seen = threading.Event()

    class LLM:
        def warm(self):
            calls.append(1)

    def is_wanted():
        seen.set()
        return wanted[0]

    thread = cli.keep_model_warm(LLM(), stop, every=0.01, wanted=is_wanted)
    assert seen.wait(2)
    time.sleep(0.05)
    assert calls == []
    wanted[0] = True
    deadline = time.monotonic() + 2
    while not calls and time.monotonic() < deadline:
        time.sleep(0.01)
    stop.set()
    thread.join(2)
    assert calls


# --- coming back to the PC (A2c3) ----------------------------------------------------------------------

def away_then_back(pc, unload_at=900, away_until=1500):
    """The user stops talking at 0, keeps working until 600, leaves; the idle rule unloads at 900."""
    pc.last_input = 600
    assert "nobody talked" in pc.at(unload_at)
    assert pc.at(unload_at + 5) is None and not pc.hold.wanted()      # away: still unloaded
    pc.last_input = away_until                                       # back: a key or the mouse
    return pc.at(away_until + 2)


def test_coming_back_after_an_idle_unload_loads_it_before_they_speak():
    pc = PC(keep=900)
    assert away_then_back(pc) is None
    assert pc.hold.wanted() and pc.loaded.wait(2) and pc.hold.comebacks == 1
    pc.hold._loading.join(2)
    assert pc.at(1502 + 899) is None                                 # the idle time starts again
    assert "nobody talked" in pc.at(1502 + 900)                      # they didn't talk: given back again


def test_working_at_the_pc_all_along_waits_for_the_wake():
    pc = PC(keep=900)
    pc.last_input = 899                                              # typing, not talking
    assert pc.at(900) is not None
    for t in range(905, 1200, 5):
        pc.last_input = t - 1
        assert pc.at(t) is None
    assert not pc.hold.wanted() and pc.hold.comebacks == 0


def test_never_on_coming_back_to_a_game_or_after_a_gpu_unload():
    pc = PC(keep=900)
    pc.last_input = 600
    pc.at(900)
    pc.at(905)
    pc.front = SimpleNamespace(kind="game", exe="eldenring.exe", full_screen=True)   # back, into a game
    pc.last_input = 1500
    assert pc.at(1502) is None and not pc.hold.wanted()

    pc = PC(keep=900)
    pc.vram[400] = 2 * GB                                            # another program on the graphics card
    pc.exes[400] = "blender.exe"
    pc.last_input = 600
    pc.at(900)
    pc.at(905)
    pc.vram[RUNNER] = 0                                              # unloaded: Milo holds no VRAM now
    pc.last_input = 1500
    assert pc.at(1502) is None and not pc.hold.wanted()

    pc = PC(keep=900)
    pc.front = SimpleNamespace(kind="game", exe="eldenring.exe", full_screen=True)
    pc.last_input = 0
    assert "a game" in pc.at(5)                                      # unloaded for the game
    pc.front = SimpleNamespace(kind="editor", exe="code.exe", full_screen=False)
    pc.at(600)
    pc.last_input = 900
    assert pc.at(902) is None and not pc.hold.wanted()              # the wake loads it, not coming back


def test_not_with_only_while_talking_or_always_or_without_the_input_clock():
    pc = PC(keep=TALKING_GRACE_SECONDS)
    pc.last_input = 0
    pc.at(TALKING_GRACE_SECONDS)
    pc.at(300)
    pc.last_input = 400
    assert pc.at(402) is None and not pc.hold.wanted()

    pc = PC(keep=900)                                                # no GetLastInputInfo: as before
    pc.at(900)
    pc.at(1500)
    assert not pc.hold.wanted() and pc.hold.comebacks == 0


def test_reds_own_whisper_on_the_gpu_is_never_another_program():
    """red.log 03:08:36: 'pythonw.exe is using 1.2 GB of the graphics card' was Milo's own Whisper."""
    pc = PC(keep=900)
    red = 77
    pc.hold.red_pids = lambda: [red]
    pc.vram[red] = int(1.2 * GB)
    pc.exes[red] = "pythonw.exe"
    assert pc.at(60) is None and pc.unloaded == 0
    pc.vram[500] = int(1.2 * GB)                                     # a real other program still counts
    pc.exes[500] = "blender.exe"
    assert "blender.exe" in pc.at(65)
