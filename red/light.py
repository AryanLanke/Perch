"""Light on the PC (plan.md 1g, A2c and A2c2): what Red does while it runs so the PC stays fast.

Two things, on one Watch thread: the model runner's copy of the model file goes back to Windows after
a load (`RunnerTrim`), and the model itself leaves memory when nobody needs it and comes back on the
wake (`ModelHold`, the unload rules, further down).

Red's own Ollama loads the weights memory-mapped (`use_mmap`, red/llm.py OWN_OLLAMA_OPTIONS), so
they are no longer copied into 0.5 GB of pinned memory that nothing else can use. But reading them
onto the GPU leaves the whole 2.5 GB file in the runner's working set, though it never touches those
pages again: the GPU has the weights. `RunnerTrim` empties the runner's working set once its load is
done. The file pages are clean, so they go to Windows' standby list (free for any app, nothing is
written to disk). Measured 2026-11-15 on the RTX 4050: working set 3.09 -> 0.20 GB, the prompt
re-read 0.09 s and 50 tokens/s before and after.

A runner that keeps reading its mapped weights (a model on the CPU, the Lite tier) would only fault
them back in, so a runner is trimmed only with most of the model in VRAM, and at most every
TRIM_GAP_SECONDS.
"""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass, field
from typing import Callable

log = logging.getLogger(__name__)

RUNNER_EXES = {"llama-server.exe", "ollama_llama_server.exe"}
TICK_SECONDS = 5.0
SETTLE_SECONDS = 15.0          # a load here takes 2-12 s; trimming during one only slows it
FILE_PAGES_MIN = 256 << 20     # mapped pages in the working set worth giving back
GPU_MIN = 1 << 30              # the weights are on the GPU: the runner holds at least this much VRAM
TRIM_GAP_SECONDS = 600.0       # the same runner again only after this long


@dataclass
class RunnerMemory:
    working_set: int           # bytes
    private_working_set: int   # bytes; the rest of the working set is file pages (the mapped model)

    @property
    def file_pages(self) -> int:
        return max(0, self.working_set - self.private_working_set)


@dataclass
class RunnerTrim:
    """Trims each model runner under Red's Ollama once its load is done (see the module docstring).

    Everything that touches Windows is injected, so tests need no processes:
    `ollama_pid()` is Red's Ollama now (None while it restarts), `children(pid)` gives
    [(pid, exe)] of a process's children, `memory(pid)` a RunnerMemory or None, `vram()` the
    dedicated GPU memory by pid, and `trim(pid)` empties a working set (True if it did).
    """
    ollama_pid: Callable[[], int | None]
    children: Callable[[int], list[tuple[int, str]]] = None
    memory: Callable[[int], RunnerMemory | None] = None
    vram: Callable[[], dict[int, int]] = None
    trim: Callable[[int], bool] = None
    clock: Callable[[], float] = time.monotonic
    first_seen: dict[int, float] = field(default_factory=dict)
    last_trim: dict[int, float] = field(default_factory=dict)
    trims: int = 0

    def __post_init__(self):
        self.children = self.children or children_of
        self.memory = self.memory or runner_memory
        self.vram = self.vram or dedicated_vram
        self.trim = self.trim or empty_working_set

    def runners(self) -> list[int]:
        pid = self.ollama_pid()
        if pid is None:
            return []
        return [p for p, exe in self.children(pid) if exe.lower() in RUNNER_EXES]

    def tick(self) -> list[int]:
        """Look once; returns the runners trimmed now."""
        now = self.clock()
        live = self.runners()
        for gone in set(self.first_seen) - set(live):
            self.first_seen.pop(gone, None)
            self.last_trim.pop(gone, None)
        due = []
        for pid in live:
            seen = self.first_seen.setdefault(pid, now)
            if now - seen < SETTLE_SECONDS:
                continue
            last = self.last_trim.get(pid)
            if last is not None and now - last < TRIM_GAP_SECONDS:
                continue
            mem = self.memory(pid)
            if mem is not None and mem.file_pages >= FILE_PAGES_MIN:
                due.append((pid, mem))
        if not due:
            return []
        vram = self.vram()
        done = []
        for pid, mem in due:
            if vram.get(pid, 0) < GPU_MIN:          # on the CPU it reads those pages every token
                self.last_trim[pid] = now
                continue
            self.last_trim[pid] = now
            if self.trim(pid):
                self.trims += 1
                done.append(pid)
                log.info("Gave back the model runner's copy of the model file: %.2f GB of its %.2f GB "
                         "working set (process %d)", mem.file_pages / 2**30, mem.working_set / 2**30, pid)
        return done


# ---- the unload rules (A2c2) ----------------------------------------------------------------------
#
# A loaded model holds 2.9 GB of VRAM (and as much commit) all day, so games and other GPU apps get
# what's left. Red gives it back (`ModelHold`, ticked on the Watch thread every TICK_SECONDS):
#   - after the user's RED_KEEP_LOADED time with no words (always, 15m, 5m, talking);
#   - whatever that setting, when a game or a full-screen app is in front, or another program holds
#     OTHER_GPU_MIN of VRAM, once BUSY_GRACE_SECONDS have passed since the last words;
#   - never during a turn (a conversation, a follow-up, a typed message).
# While it's unloaded nothing loads it in the background (keep-warm and the prompt priming ask
# `wanted()`), and the wake ("Hey Red", a name, the hotkey, a typed message) loads it again while the
# user is still talking (`wake()`).

KEEP_DEFAULT_GPU = "15m"       # Standard and Plus
KEEP_DEFAULT_CPU = "5m"        # Lite: the model is in RAM there, which every app wants
TALKING_GRACE_SECONDS = 45.0   # "only while talking": the memory learner reads the chat 20 s after it
BUSY_GRACE_SECONDS = 5.0       # a game in front unloads only this long after the last words (plus
                               # one tick: within 10 s, plan.md 1g)
OTHER_GPU_MIN = 1 << 30        # another program with this much VRAM wants the graphics card
NOT_GPU_APPS = frozenset({"dwm.exe"})   # Windows' compositor always holds some
BUSY_KINDS = frozenset({"game", "full_screen"})


def keep_seconds(choice: str, *, gpu: bool) -> float | None:
    """Seconds the model stays loaded after the last words for RED_KEEP_LOADED; None means always."""
    choice = (choice or "").strip().lower().replace(" ", "") or (KEEP_DEFAULT_GPU if gpu else KEEP_DEFAULT_CPU)
    if choice == "always":
        return None
    if choice == "talking":
        return TALKING_GRACE_SECONDS
    unit = {"s": 1, "m": 60, "h": 3600}.get(choice[-1])
    try:
        return float(choice[:-1]) * unit if unit else float(choice) * 60
    except ValueError:
        log.warning("RED_KEEP_LOADED=%r isn't a time; using %s", choice, KEEP_DEFAULT_GPU)
        return keep_seconds("", gpu=True)


def _nothing_in_front():
    from types import SimpleNamespace
    return SimpleNamespace(kind="none", exe="", full_screen=False)


@dataclass
class ModelHold:
    """Decides when the model leaves memory, and brings it back on the wake (see the notes above).

    Everything is injected, so tests need no Ollama and no windows: `unload()` and `load()` act on
    the model (load also re-reads the prompt), `foreground()` is red.windows.foreground_app(),
    `gpu_by_pid()` the dedicated VRAM by pid, `own_pids()` the runner's pids, `exe_of(pid)` a name,
    `requests()` how many prompts the client has sent (any of them means the model is loaded), and
    `busy()` whether a turn is running.
    """
    keep: float | None
    unload: Callable[[], object]
    load: Callable[[], object]
    foreground: Callable[[], object] = _nothing_in_front
    gpu_by_pid: Callable[[], dict[int, int]] = dict
    own_pids: Callable[[], list[int]] = list
    exe_of: Callable[[int], str] = lambda pid: ""
    requests: Callable[[], int | None] = lambda: None
    busy: Callable[[], bool] = lambda: False
    clock: Callable[[], float] = time.monotonic
    loaded: bool = True
    last_used: float | None = None
    unloads: int = 0
    loads: int = 0
    last_reason: str = ""
    _seen: int | None = None
    _loading: threading.Thread | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def __post_init__(self):
        if self.last_used is None:
            self.last_used = self.clock()
        self._seen = self.requests()

    def wanted(self) -> bool:
        """May the model be loaded (or kept loaded) now? False after an unload, until the wake."""
        return self.loaded

    def used(self) -> None:
        """The user is talking to Red: the idle time starts again."""
        self.last_used = self.clock()

    def wake(self) -> threading.Thread | None:
        """The user called Red: load the model again (in the background) if it was given back."""
        with self._lock:
            self.last_used = self.clock()
            if self.loaded:
                return None
            self.loaded = True
            self.loads += 1
            thread = self._loading = threading.Thread(target=self._load, name="red-model-load", daemon=True)
        thread.start()
        return thread

    def _load(self) -> None:
        began = time.perf_counter()
        try:
            self.load()
            log.info("The model is loaded again, %.1f s after the wake", time.perf_counter() - began)
        except Exception as e:  # noqa: BLE001 - the turn's own request loads it instead
            log.warning("Couldn't load the model on the wake: %s", e)

    def tick(self) -> str | None:
        """Look once; returns why the model was unloaded now, or None."""
        now = self.clock()
        count = self.requests()
        if count is not None and count != self._seen:
            self._seen = count
            self.loaded, self.last_used = True, now       # a prompt went out: Ollama loaded it
        if self.busy():
            self.last_used = now
            return None
        loading = self._loading
        if not self.loaded or (loading is not None and loading.is_alive()):
            return None
        used = self.last_used
        reason = self.reason(now)
        if reason is None:
            return None
        with self._lock:
            if not self.loaded or self.last_used != used:
                return None                                # woken while we looked
            self.loaded = False
        try:
            self.unload()
        except Exception as e:  # noqa: BLE001 - try again on the next tick
            self.loaded = True
            log.warning("Couldn't give the model's memory back (%s): %s", reason, e)
            return None
        self.unloads += 1
        self.last_reason = reason
        log.info("Gave the model's memory back: %s", reason)
        return reason

    def reason(self, now: float) -> str | None:
        """Why the model should go now, or None to keep it."""
        idle = now - self.last_used
        if self.keep is not None and idle >= self.keep:
            return f"nobody talked for {_minutes(idle)}"
        if idle < BUSY_GRACE_SECONDS:
            return None
        front = self.foreground()
        kind = getattr(front, "kind", "none")
        if kind in BUSY_KINDS or getattr(front, "full_screen", False):
            what = "a game" if kind == "game" else "a full-screen app"
            return f"{what} is in front ({getattr(front, 'exe', '') or 'unknown'})"
        return self._other_gpu_app()

    def _other_gpu_app(self) -> str | None:
        vram = self.gpu_by_pid()
        own = set(self.own_pids())
        if sum(vram.get(p, 0) for p in own) < GPU_MIN:      # the model isn't on the GPU (Lite)
            return None
        big = [(pid, b) for pid, b in vram.items() if pid not in own and b >= OTHER_GPU_MIN]
        for pid, b in sorted(big, key=lambda x: -x[1]):
            exe = (self.exe_of(pid) or "").lower()
            if exe in NOT_GPU_APPS:
                continue
            return f"{exe or f'process {pid}'} is using {b / 2**30:.1f} GB of the graphics card"
        return None


def _minutes(seconds: float) -> str:
    return f"{seconds:.0f} s" if seconds < 90 else f"{seconds / 60:.0f} min"


def make_hold(settings, client, trim: RunnerTrim | None = None) -> ModelHold:
    """The ModelHold for Red's own Ollama (`client` an OllamaClient), from RED_KEEP_LOADED."""
    choice = getattr(settings, "keep_loaded", "") or ""
    keep = keep_seconds(choice, gpu=_has_gpu(settings) if not choice else True)

    def own_pids() -> list[int]:
        return trim.runners() if trim is not None else []

    def front():
        from .windows import foreground_app
        return foreground_app()

    hold = ModelHold(keep, unload=client.unload, load=client.warm, foreground=front,
                     gpu_by_pid=dedicated_vram, own_pids=own_pids, exe_of=exe_name,
                     requests=lambda: getattr(client, "requests", None))
    log.info("The model stays loaded %s after the last words, and goes sooner for a game, a full-screen "
             "app or another program on the graphics card", "always" if keep is None else _minutes(keep))
    return hold


def _has_gpu(settings) -> bool:
    """Standard or Plus (the tier test's answer), else a graphics card of 3.5 GB or more."""
    try:
        from .bench import LITE, current_tier
        tier = current_tier(settings.home)
        if tier is not None:
            return tier != LITE
        from .hardware import gpu_gb
        return (gpu_gb() or 0) >= 3.5
    except Exception:  # noqa: BLE001 - unknown: the shorter default
        return False


class Watch:
    """Runs a RunnerTrim, and the unload rules once voice mode sets `hold`, on a daemon thread."""

    def __init__(self, trim: RunnerTrim, *, every: float = TICK_SECONDS, hold: ModelHold | None = None):
        self.runner_trim, self.every, self.hold = trim, every, hold
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="red-light", daemon=True)

    def start(self) -> "Watch":
        self._thread.start()
        return self

    def _run(self) -> None:
        while not self._stop.wait(self.every):
            self.tick()

    def tick(self) -> None:
        for part in (self.hold, self.runner_trim):
            if part is None:
                continue
            try:
                part.tick()
            except Exception:  # noqa: BLE001 - never worth stopping Red over
                log.exception("Light-on-the-PC check failed")

    def stop(self) -> None:
        self._stop.set()


def watch(keeper) -> Watch | None:
    """Start the watcher for Red's own Ollama (an OllamaKeeper); None off Windows."""
    if sys.platform != "win32":
        return None

    def ollama_pid() -> int | None:
        server = getattr(keeper, "server", None)
        return getattr(server, "pid", None)

    return Watch(RunnerTrim(ollama_pid)).start()


# ---- Windows ------------------------------------------------------------------------------------

class _PMC_EX2(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
                ("PrivateUsage", ctypes.c_size_t), ("PrivateWorkingSetSize", ctypes.c_size_t),
                ("SharedCommitUsage", ctypes.c_ulonglong)]


def _k32():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PMC_EX2), wintypes.DWORD]
    k.SetProcessWorkingSetSizeEx.argtypes = [wintypes.HANDLE, ctypes.c_size_t, ctypes.c_size_t, wintypes.DWORD]
    return k


def children_of(pid: int) -> list[tuple[int, str]]:
    from .footprint import snapshot
    return [(p.pid, p.exe) for p in snapshot() if p.ppid == pid and p.pid != pid]


def runner_memory(pid: int) -> RunnerMemory | None:
    k = _k32()
    h = k.OpenProcess(0x1000, False, pid)                  # QUERY_LIMITED_INFORMATION
    if not h:
        return None
    try:
        pmc = _PMC_EX2()
        pmc.cb = ctypes.sizeof(pmc)
        if not k.K32GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb):
            return None                                     # before Windows 10 1809: no private WS
        return RunnerMemory(int(pmc.WorkingSetSize), int(pmc.PrivateWorkingSetSize))
    finally:
        k.CloseHandle(h)


def exe_name(pid: int) -> str:
    from .footprint import snapshot
    return next((p.exe for p in snapshot() if p.pid == pid), "")


def dedicated_vram() -> dict[int, int]:
    from .footprint import gpu_memory_by_pid
    return {pid: d for pid, (d, _s) in gpu_memory_by_pid().items()}


def empty_working_set(pid: int) -> bool:
    k = _k32()
    h = k.OpenProcess(0x0100 | 0x1000, False, pid)         # SET_QUOTA | QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        return bool(k.SetProcessWorkingSetSizeEx(h, ctypes.c_size_t(-1), ctypes.c_size_t(-1), 0))
    finally:
        k.CloseHandle(h)
