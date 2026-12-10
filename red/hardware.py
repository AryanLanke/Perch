"""What this PC can run: GPU memory and RAM, and the model that fits.

`python -m red setup` uses this to pick a starting model (docs/archive/plan-v1.md task 4):

| PC                            | Model                 | Whisper                          |
|-------------------------------|-----------------------|----------------------------------|
| No GPU                        | Qwen2.5 3B            | small.en on the CPU              |
| 4 GB GPU (RTX 3050)           | Qwen3.5 4B on the GPU | small.en on the CPU              |
| 6 to 8 GB GPU (RTX 4050/4060) | Qwen3.5 4B on the GPU | large-v3-turbo on the GPU (int8) |
| 8 GB+ GPU                     | Qwen3.5 9B            | large-v3-turbo on the GPU (int8) |

Whisper (A2e, measured on the user's own voice): base.en misheard most of the time, and the multilingual
small read its hotword list back instead of a 2-minute talk. small.en heard best on the CPU (0.31 GB of
RAM, about 0.5 s a sentence); large-v3-turbo heard best of all (1.15 GB of VRAM, 0.26 s), but next to
the 4B model's 2.9 GB it only fits from 6 GB up. On the GPU it is given back with the model's memory
(red/light.py), so an idle Perch still holds no VRAM.

No GPU means Qwen2.5 3B, not Qwen3.5: with Ollama 0.40.11, Qwen3.5 can't
reuse the cached router prompt, so on a CPU it re-reads about 3,500 tokens
for every command. Measured on a Ryzen 7 7735HS (2026-11-09, docs/archive/progress.md
5): Qwen2.5 3B routes in 1.4 s, Qwen3.5 2B in 3.3 s, Qwen3.5 4B in 8.3 s.
A GPU with less than 3.5 GB (most integrated graphics) counts as no GPU.

GPU memory comes from nvidia-smi when there's an NVIDIA card, otherwise from
the display driver's registry entry (HardwareInformation.qwMemorySize, which
every WDDM driver writes). RAM comes from GlobalMemoryStatusEx. Only reads;
nothing is installed or changed.
"""

from __future__ import annotations

import ctypes
import os
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass
from typing import Callable

GB = 1024 ** 3
MIN_GPU_GB = 3.5
BIG_GPU_GB = 7.5          # "8 GB" cards report a little under 8
TURBO_GPU_GB = 5.5        # room for large-v3-turbo (1.15 GB) next to the 4B model (2.9 GB); "6 GB" cards report 5.9-6.0
CPU_WHISPER = "small.en"
GPU_WHISPER = "large-v3-turbo"
CPU_MODEL = "qwen2.5-3b-instruct-q4_k_m"     # fastest on a CPU (see above)

_DISPLAY_CLASS = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"


@dataclass(frozen=True)
class Choice:
    model: str
    whisper_model: str
    whisper_device: str
    why: str


def recommend(gpu_gb: float | None, ram_gb: float | None) -> Choice:
    """The starting model for a PC with this much GPU memory and RAM."""
    gpu = gpu_gb or 0.0
    if gpu >= BIG_GPU_GB:
        return Choice("qwen3.5-9b", GPU_WHISPER, "cuda", f"a {gpu:.0f} GB GPU")
    if gpu >= TURBO_GPU_GB:
        return Choice("qwen3.5-4b", GPU_WHISPER, "cuda", f"a {gpu:.0f} GB GPU")
    if gpu >= MIN_GPU_GB:
        return Choice("qwen3.5-4b", CPU_WHISPER, "cpu", f"a {gpu:.0f} GB GPU")
    if gpu_gb is None and ram_gb is None:
        return Choice("qwen3.5-4b", CPU_WHISPER, "cpu", "hardware that couldn't be read")
    ram = f" and {ram_gb:.0f} GB of RAM" if ram_gb else ""
    return Choice(CPU_MODEL, CPU_WHISPER, "cpu", f"no GPU{ram}")


def nvidia_gpu_gb(run: Callable = subprocess.run, which: Callable = shutil.which) -> float | None:
    """The biggest NVIDIA GPU's memory in GB, from nvidia-smi, or None."""
    exe = which("nvidia-smi")
    if not exe:
        return None
    try:
        out = run([exe, "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                  capture_output=True, text=True, timeout=10,
                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    sizes = []
    for line in (out.stdout or "").splitlines():
        try:
            sizes.append(float(line.strip()) / 1024)      # MiB -> GiB
        except ValueError:
            continue
    return max(sizes) if sizes and out.returncode == 0 else None


def driver_gpu_gb() -> float | None:
    """The biggest display adapter's dedicated memory, from the driver's registry entry."""
    if sys.platform != "win32":
        return None
    import winreg
    best = 0
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _DISPLAY_CLASS) as cls:
            for i in range(64):
                try:
                    sub = winreg.EnumKey(cls, i)
                except OSError:
                    break
                try:
                    with winreg.OpenKey(cls, sub) as key:
                        value, _ = winreg.QueryValueEx(key, "HardwareInformation.qwMemorySize")
                except OSError:
                    continue
                if isinstance(value, int):
                    best = max(best, value)
                elif isinstance(value, bytes) and len(value) >= 8:
                    best = max(best, int.from_bytes(value[:8], "little"))
    except OSError:
        return None
    return best / GB if best else None


def gpu_gb() -> float | None:
    return nvidia_gpu_gb() or driver_gpu_gb()


def gpu_free_gb(run: Callable = subprocess.run, which: Callable = shutil.which) -> float | None:
    """Free memory on the biggest NVIDIA GPU right now, in GB (nvidia-smi), or None. For the tier
    benchmark (red/bench.py): a card that a game or Perch's own model is using has less room."""
    exe = which("nvidia-smi")
    if not exe:
        return None
    try:
        out = run([exe, "--query-gpu=memory.total,memory.free", "--format=csv,noheader,nounits"],
                  capture_output=True, text=True, timeout=10,
                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    best = None
    for line in (out.stdout or "").splitlines():
        try:
            total, free = (float(x) / 1024 for x in line.split(","))
        except ValueError:
            continue
        if best is None or total > best[0]:
            best = (total, free)
    return best[1] if best and out.returncode == 0 else None


def cpu_name(environ=os.environ) -> str:
    """The CPU's name, for the settings app. No device is opened."""
    text = environ.get("PROCESSOR_IDENTIFIER", "").strip()
    if text:
        return text
    return platform.processor().strip() or "Unknown CPU"


def driver_gpu_names() -> list[str]:
    """The display adapters' names from their driver registry entries (deduplicated)."""
    if sys.platform != "win32":
        return []
    import winreg
    names: list[str] = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _DISPLAY_CLASS) as cls:
            for i in range(64):
                try:
                    sub = winreg.EnumKey(cls, i)
                except OSError:
                    break
                try:
                    with winreg.OpenKey(cls, sub) as key:
                        value, _ = winreg.QueryValueEx(key, "DriverDesc")
                except OSError:
                    continue
                if isinstance(value, str) and value.strip():
                    names.append(value.strip())
    except OSError:
        return names
    return list(dict.fromkeys(names))


def gpu_name(run: Callable = subprocess.run, which: Callable = shutil.which,
             names: Callable[[], list[str]] = driver_gpu_names) -> str | None:
    """The GPU's name, from nvidia-smi or the display driver, for the settings app."""
    exe = which("nvidia-smi")
    if exe:
        try:
            out = run([exe, "--query-gpu=name", "--format=csv,noheader"],
                      capture_output=True, text=True, timeout=10,
                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError):
            out = None
        if out is not None and out.returncode == 0:
            found = [line.strip() for line in (out.stdout or "").splitlines() if line.strip()]
            if found:
                return ", ".join(dict.fromkeys(found))
    found = list(dict.fromkeys(names()))
    return ", ".join(found) if found else None


def ram_gb() -> float | None:
    """Total physical memory in GB (GlobalMemoryStatusEx)."""
    status = _memory_status()
    return status.ullTotalPhys / GB if status is not None else None


def ram_free_gb() -> float | None:
    """Physical memory free right now, in GB (GlobalMemoryStatusEx)."""
    status = _memory_status()
    return status.ullAvailPhys / GB if status is not None else None


def _memory_status():
    if sys.platform != "win32":
        return None

    class MemoryStatus(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

    status = MemoryStatus()
    status.dwLength = ctypes.sizeof(MemoryStatus)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    return status


def detect() -> Choice:
    return recommend(gpu_gb(), ram_gb())
