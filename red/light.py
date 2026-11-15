"""Light on the PC (plan.md 1g, A2c): what Red does while it runs so the PC stays fast.

Today: the model runner's copy of the model file goes back to Windows after a load.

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


class Watch:
    """Runs a RunnerTrim (and, later, the unload rules) on a daemon thread."""

    def __init__(self, trim: RunnerTrim, *, every: float = TICK_SECONDS):
        self.runner_trim, self.every = trim, every
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="red-light", daemon=True)

    def start(self) -> "Watch":
        self._thread.start()
        return self

    def _run(self) -> None:
        while not self._stop.wait(self.every):
            try:
                self.runner_trim.tick()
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
