"""What Red uses of the PC (docs/archive/plan-v1.md 1g): RAM, committed memory, VRAM and CPU for every Red process.

    python -m red footprint            # a table: Red, the hotkey helper, Ollama, its model runner, SearXNG
    python -m red footprint --json     # the same as JSON (the score and the nightly run record it)
    python -m red footprint --sample 5 # CPU averaged over 5 s (default 2)

Red's processes are the hidden Red (RED_HOME\\logs\\red.pid), the hotkey helper (red-hotkey.pid)
and everything they started. Memory comes from GetProcessMemoryInfo (the working set is "RAM in
use", the private bytes are "committed"), VRAM from Windows' "GPU Process Memory" counters (they
work for every GPU maker; nvidia-smi shows N/A per process under WDDM), and whether the model is
loaded from Red's own Ollama (/api/ps). Nothing is started or changed.
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from ctypes import wintypes
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

GB = 1024 ** 3
MB = 1024 ** 2

# docs/archive/plan-v1.md 1g, the v1 targets (Standard tier, Red idle)
LOADED_RAM_GB = 2.0
LOADED_COMMIT_GB = 4.0
UNLOADED_RAM_GB = 0.6

CREATE_NO_WINDOW = 0x08000000


@dataclass
class Proc:
    pid: int
    ppid: int
    exe: str
    path: str = ""
    role: str = ""
    ram: int = 0              # working set, bytes
    commit: int = 0           # private bytes, bytes
    cpu: float = 0.0          # CPU seconds since it started
    cpu_percent: float | None = None   # of the whole PC, over the sample
    created: float = 0.0      # FILETIME seconds, for telling a reused parent id apart
    vram: int = 0             # dedicated GPU memory, bytes
    shared_gpu: int = 0       # GPU memory kept in system RAM, bytes


@dataclass
class Footprint:
    when: str
    procs: list[Proc] = field(default_factory=list)
    plugged_in: bool | None = None
    free_ram: int = 0
    total_ram: int = 0
    commit_used: int = 0
    commit_limit: int = 0
    gpu_used: int | None = None
    gpu_total: int | None = None
    model: str = ""            # the loaded model's name, "" when none is loaded
    model_vram: int = 0
    ollama_url: str = ""
    sample_seconds: float = 0.0
    notes: list[str] = field(default_factory=list)

    @property
    def ram(self) -> int:
        return sum(p.ram for p in self.procs)

    @property
    def commit(self) -> int:
        return sum(p.commit for p in self.procs)

    @property
    def vram(self) -> int:
        return sum(p.vram for p in self.procs)

    @property
    def cpu_percent(self) -> float | None:
        vals = [p.cpu_percent for p in self.procs if p.cpu_percent is not None]
        return round(sum(vals), 2) if vals else None

    @property
    def loaded(self) -> bool:
        return bool(self.model) or any(p.role == "model runner" for p in self.procs)

    def targets(self) -> list[tuple[str, str, bool]]:
        """(what, target, met) for the footprint rows of the Red Score that this state can show."""
        if not self.procs:
            return []
        if self.loaded:
            return [("RAM in use, model loaded", f"<= {LOADED_RAM_GB:g} GB", self.ram <= LOADED_RAM_GB * GB),
                    ("committed, model loaded", f"<= {LOADED_COMMIT_GB:g} GB", self.commit <= LOADED_COMMIT_GB * GB)]
        return [("RAM in use, model unloaded", f"<= {UNLOADED_RAM_GB:g} GB", self.ram <= UNLOADED_RAM_GB * GB),
                ("VRAM, model unloaded", "0", self.vram < 32 * MB)]

    def to_dict(self) -> dict:
        return {"when": self.when, "plugged_in": self.plugged_in, "loaded": self.loaded, "model": self.model,
                "ram_gb": round(self.ram / GB, 3), "commit_gb": round(self.commit / GB, 3),
                "vram_gb": round(self.vram / GB, 3), "cpu_percent": self.cpu_percent,
                "model_vram_gb": round(self.model_vram / GB, 3),
                "free_ram_gb": round(self.free_ram / GB, 2), "total_ram_gb": round(self.total_ram / GB, 2),
                "commit_used_gb": round(self.commit_used / GB, 2), "commit_limit_gb": round(self.commit_limit / GB, 2),
                "gpu_used_gb": None if self.gpu_used is None else round(self.gpu_used / GB, 2),
                "gpu_total_gb": None if self.gpu_total is None else round(self.gpu_total / GB, 2),
                "sample_seconds": self.sample_seconds, "ollama_url": self.ollama_url, "notes": self.notes,
                "targets": [{"what": w, "target": t, "met": m} for w, t, m in self.targets()],
                "procs": [asdict(p) for p in self.procs]}


# ---- the process tree ---------------------------------------------------------------------------

def tree(roots: dict[int, str], procs: list[Proc]) -> list[Proc]:
    """The root processes and everything under them, each with a role.

    `roots` maps a pid to its role ("Red", "hotkey helper"). A child counts only when it was
    created after its parent, so a parent id Windows has reused doesn't pull in a stranger.
    """
    by_pid = {p.pid: p for p in procs}
    kids: dict[int, list[Proc]] = {}
    for p in procs:
        kids.setdefault(p.ppid, []).append(p)
    out: list[Proc] = []

    seen: set[int] = set()

    def walk(p: Proc, role: str) -> None:
        p.role = role
        seen.add(p.pid)
        out.append(p)
        for k in sorted(kids.get(p.pid, []), key=lambda k: k.pid):
            if k.pid in seen or (p.created and k.created and k.created < p.created):
                continue
            walk(k, _role(k, role))

    for pid, role in roots.items():
        if pid in by_pid and pid not in seen:
            walk(by_pid[pid], role)
    for p in out:                   # a venv's python.exe is a launcher for the real one under it
        if p.exe.lower().startswith("python") and any(
                k.pid in seen and k.exe.lower().startswith("python") and k.role == p.role
                for k in kids.get(p.pid, [])):
            p.role += " (launcher)"
    return out


def _role(p: Proc, parent: str) -> str:
    """A child's role from its exe, path and its parent's role."""
    exe, path = p.exe.lower(), p.path.lower()
    if "searxng" in path or parent == "SearXNG":
        return "SearXNG"
    if exe == "conhost.exe" or (exe.startswith("python") and parent in {"Red", "hotkey helper"}):
        return parent             # a console host, or the real python under a venv launcher
    if parent in {"Ollama", "model runner"} or exe in {"llama-server.exe", "ollama_llama_server.exe"}:
        return "model runner"
    if exe == "ollama.exe":
        return "Ollama"
    return f"{p.exe} (from {parent})"


def roots_from(home: Path) -> dict[int, str]:
    """Red's own pid files: the hidden Red and the hotkey helper (red/background.py)."""
    from .background import hotkey_pid_file, pid_file
    out: dict[int, str] = {}
    for path, role in ((pid_file(home), "Red"), (hotkey_pid_file(home), "hotkey helper")):
        try:
            out[int(path.read_text(encoding="ascii").strip())] = role
        except (OSError, ValueError):
            pass
    return out


# ---- Windows ------------------------------------------------------------------------------------

class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                ("szExeFile", ctypes.c_wchar * 260)]


class _PMC_EX(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
                ("PrivateUsage", ctypes.c_size_t)]


class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


class _POWER(ctypes.Structure):
    _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                ("BatteryLifeTime", wintypes.DWORD), ("BatteryFullLifeTime", wintypes.DWORD)]


class _COUNTERVALUE(ctypes.Structure):
    _fields_ = [("CStatus", wintypes.DWORD), ("largeValue", ctypes.c_longlong)]


class _COUNTERITEM(ctypes.Structure):
    _fields_ = [("szName", ctypes.c_wchar_p), ("FmtValue", _COUNTERVALUE)]


def _k32():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    k.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PMC_EX), wintypes.DWORD]
    k.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                             ctypes.POINTER(wintypes.DWORD)]
    return k


def _ft(ft: wintypes.FILETIME) -> float:
    return ((ft.dwHighDateTime << 32) | ft.dwLowDateTime) / 1e7


def snapshot() -> list[Proc]:
    """Every process: pid, parent and exe name (Toolhelp)."""
    k = _k32()
    snap = k.CreateToolhelp32Snapshot(0x2, 0)          # TH32CS_SNAPPROCESS
    if not snap or snap == wintypes.HANDLE(-1).value:
        return []
    out: list[Proc] = []
    try:
        e = _PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(e)
        ok = k.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            out.append(Proc(int(e.th32ProcessID), int(e.th32ParentProcessID), e.szExeFile))
            ok = k.Process32NextW(snap, ctypes.byref(e))
    finally:
        k.CloseHandle(snap)
    return out


def fill(p: Proc, k=None) -> Proc:
    """Path, memory, CPU time and start time of one process (left at 0 if it can't be opened)."""
    k = k or _k32()
    h = k.OpenProcess(0x1000 | 0x0010, False, p.pid)   # QUERY_LIMITED_INFORMATION | VM_READ
    if not h:
        h = k.OpenProcess(0x1000, False, p.pid)
    if not h:
        return p
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = wintypes.DWORD(len(buf))
        if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
            p.path = buf.value
        pmc = _PMC_EX()
        pmc.cb = ctypes.sizeof(pmc)
        if k.K32GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb):
            p.ram, p.commit = int(pmc.WorkingSetSize), int(pmc.PrivateUsage)
        c, x, kt, ut = (wintypes.FILETIME() for _ in range(4))
        if k.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(x), ctypes.byref(kt), ctypes.byref(ut)):
            p.created, p.cpu = _ft(c), _ft(kt) + _ft(ut)
    finally:
        k.CloseHandle(h)
    return p


def gpu_memory_by_pid() -> dict[int, tuple[int, int]]:
    """{pid: (dedicated, shared)} GPU memory in bytes, from Windows' "GPU Process Memory" counters.

    Any GPU maker; {} when the counters aren't there (an old Windows, no GPU driver).
    """
    out: dict[int, tuple[int, int]] = {}
    try:
        pdh = ctypes.WinDLL("pdh")
    except OSError:
        return out
    q = wintypes.HANDLE()
    if pdh.PdhOpenQueryW(None, None, ctypes.byref(q)) != 0:
        return out
    try:
        counters = {}
        for kind in ("Dedicated", "Shared"):
            c = wintypes.HANDLE()
            if pdh.PdhAddEnglishCounterW(q, f"\\GPU Process Memory(*)\\{kind} Usage", None, ctypes.byref(c)) == 0:
                counters[kind] = c
        if not counters or pdh.PdhCollectQueryData(q) != 0:
            return out
        for kind, c in counters.items():
            size, count = wintypes.DWORD(0), wintypes.DWORD(0)
            pdh.PdhGetFormattedCounterArrayW(c, 0x400, ctypes.byref(size), ctypes.byref(count), None)
            if not size.value:
                continue
            buf = (ctypes.c_byte * size.value)()
            if pdh.PdhGetFormattedCounterArrayW(c, 0x400, ctypes.byref(size), ctypes.byref(count), buf) != 0:
                continue
            items = ctypes.cast(buf, ctypes.POINTER(_COUNTERITEM))
            for i in range(count.value):
                m = re.match(r"pid_(\d+)_", items[i].szName or "")
                if not m or items[i].FmtValue.CStatus not in (0, 1):
                    continue
                pid = int(m.group(1))
                d, s = out.get(pid, (0, 0))
                v = int(items[i].FmtValue.largeValue)
                out[pid] = (d + v, s) if kind == "Dedicated" else (d, s + v)
    finally:
        pdh.PdhCloseQuery(q)
    return out


def system_memory() -> tuple[int, int, int, int]:
    """(free RAM, total RAM, commit in use, commit limit), bytes."""
    m = _MEMORYSTATUSEX()
    m.dwLength = ctypes.sizeof(m)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return (int(m.ullAvailPhys), int(m.ullTotalPhys),
            int(m.ullTotalPageFile - m.ullAvailPageFile), int(m.ullTotalPageFile))


def plugged_in() -> bool | None:
    s = _POWER()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s)):
        return None
    return {0: False, 1: True}.get(s.ACLineStatus)


def nvidia_total(runner=subprocess.run) -> tuple[int, int] | None:
    """(used, total) bytes of the NVIDIA GPU, or None without nvidia-smi."""
    try:
        out = runner(["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
                     capture_output=True, text=True, timeout=10, creationflags=CREATE_NO_WINDOW).stdout
        used, total = (int(x) * MB for x in out.strip().splitlines()[0].split(","))
        return used, total
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def listening_port(pids: set[int], runner=subprocess.run) -> int | None:
    """The loopback port one of these processes listens on (netstat)."""
    if not pids:
        return None
    try:
        net = runner(["netstat", "-ano", "-p", "tcp"], capture_output=True, text=True, timeout=15,
                     creationflags=CREATE_NO_WINDOW).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for line in net.splitlines():
        m = re.search(r"127\.0\.0\.1:(\d+)\s+0\.0\.0\.0:0\s+LISTENING\s+(\d+)\s*$", line.strip())
        if m and int(m.group(2)) in pids:
            return int(m.group(1))
    return None


def loaded_models(url: str, opener=urllib.request.urlopen) -> list[dict]:
    try:
        with opener(f"{url}/api/ps", timeout=5) as r:
            return list(json.load(r).get("models") or [])
    except Exception:  # noqa: BLE001 - no answer: nothing known to be loaded
        return []


# ---- measuring ----------------------------------------------------------------------------------

def measure(home: Path, *, sample: float = 2.0, roots: dict[int, str] | None = None) -> Footprint:
    """Red's footprint now. CPU is averaged over `sample` seconds (0: not measured)."""
    fp = Footprint(when=datetime.now().strftime("%Y-%m-%d %H:%M:%S"), sample_seconds=sample)
    roots = roots if roots is not None else roots_from(home)
    if not roots:
        fp.notes.append("no hidden Red is running (no red.pid); start it with python -m red background")
    fp.free_ram, fp.total_ram, fp.commit_used, fp.commit_limit = system_memory()
    fp.plugged_in = plugged_in()
    if not roots:
        return fp
    k = _k32()
    procs = [fill(p, k) for p in snapshot()]
    fp.procs = tree(roots, procs)
    if not fp.procs:
        fp.notes.append("Red's pid files name no running process; start it with python -m red background")
        return fp
    if sample > 0:
        t0, before = time.perf_counter(), {p.pid: p.cpu for p in fp.procs}
        time.sleep(sample)
        dt, n = time.perf_counter() - t0, os.cpu_count() or 1
        for p in fp.procs:
            after = fill(Proc(p.pid, p.ppid, p.exe), k)
            if after.created == p.created:
                p.cpu_percent = round(100.0 * max(0.0, after.cpu - before[p.pid]) / dt / n, 2)
                p.ram, p.commit = after.ram, after.commit
    gpu = gpu_memory_by_pid()
    for p in fp.procs:
        p.vram, p.shared_gpu = gpu.get(p.pid, (0, 0))
    nv = nvidia_total()
    if nv:
        fp.gpu_used, fp.gpu_total = nv
    ollama = {p.pid for p in fp.procs if p.role == "Ollama"}
    port = listening_port(ollama)
    if port:
        fp.ollama_url = f"http://127.0.0.1:{port}"
        models = loaded_models(fp.ollama_url)
        if models:
            fp.model = models[0].get("name") or models[0].get("model") or "?"
            fp.model_vram = int(models[0].get("size_vram") or 0)
    return fp


def by_part(procs: list[Proc]) -> dict[str, list[Proc]]:
    """Processes grouped by the part of Red they belong to (a launcher goes with what it runs)."""
    out: dict[str, list[Proc]] = {}
    for p in procs:
        out.setdefault(p.role.replace(" (launcher)", ""), []).append(p)
    return out


def _gb(n: int) -> str:
    return f"{n / GB:.2f} GB" if n >= 0.1 * GB else f"{n / MB:.0f} MB"


def render(fp: Footprint) -> str:
    power = {True: "plugged in", False: "ON BATTERY (speed numbers say nothing)", None: "power unknown"}
    lines = [f"Red's footprint, {fp.when} ({power[fp.plugged_in]})", ""]
    if not fp.procs:
        return "\n".join(lines + fp.notes) + "\n"
    rows = [("part", "processes", "RAM in use", "committed", "VRAM", "CPU")]
    for role, group in by_part(fp.procs).items():
        cpus = [p.cpu_percent for p in group if p.cpu_percent is not None]
        cpu = f"{sum(cpus):.1f}%" if cpus else ""
        dedicated, shared = sum(p.vram for p in group), sum(p.shared_gpu for p in group)
        vram = _gb(dedicated) if dedicated else ""
        if shared >= 16 * MB:
            vram += f" (+{_gb(shared)} in RAM)"
        main = max(group, key=lambda p: p.commit)
        pids = str(main.pid) + (f" +{len(group) - 1}" if len(group) > 1 else "")
        rows.append((role, pids, _gb(sum(p.ram for p in group)), _gb(sum(p.commit for p in group)), vram, cpu))
    cpu = "" if fp.cpu_percent is None else f"{fp.cpu_percent:.1f}%"
    rows.append(("All of Red", "", _gb(fp.ram), _gb(fp.commit), _gb(fp.vram) if fp.vram else "0", cpu))
    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    for i, r in enumerate(rows):
        if i == len(rows) - 1:
            lines.append("  " + "  ".join("-" * w for w in widths))
        lines.append("  " + "  ".join(c.ljust(w) if j == 0 else c.rjust(w) for j, (c, w) in enumerate(zip(r, widths))))
    lines.append("")
    lines.append(f"Model: {fp.model} loaded ({_gb(fp.model_vram)} on the GPU)" if fp.model
                 else ("Model: loaded" if fp.loaded else "Model: not loaded"))
    lines.append(f"This PC: {_gb(fp.free_ram)} of {_gb(fp.total_ram)} RAM free, "
                 f"{_gb(fp.commit_used)} of {_gb(fp.commit_limit)} committed"
                 + (f", GPU {_gb(fp.gpu_used)} of {_gb(fp.gpu_total)} in use" if fp.gpu_total else ""))
    lines.append("")
    for what, target, met in fp.targets():
        lines.append(f"  {'met ' if met else 'OVER'}  {what}: target {target}")
    return "\n".join(lines + fp.notes) + "\n"


def main(argv: list[str] | None = None) -> int:
    import argparse
    p = argparse.ArgumentParser(prog="python -m red footprint", description="what Red uses of the PC now")
    p.add_argument("--json", action="store_true", help="print JSON")
    p.add_argument("--sample", type=float, default=2.0, help="seconds to average the CPU over (0: skip)")
    args = p.parse_args(argv)
    home = Path(os.environ.get("RED_HOME") or Path(os.environ.get("LOCALAPPDATA", "")) / "Red")
    fp = measure(home, sample=args.sample)
    print(json.dumps(fp.to_dict(), indent=1) if args.json else render(fp), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
