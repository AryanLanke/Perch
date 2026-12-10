"""One voice Perch at a time.

Two Perches on one PC both hear the microphone and both answer, so their voices cut across each other (a
reply seems to break off and start again) and two copies of Whisper fill the graphics card. That happened
on 2026-12-11: a Perch started by hand was running, and Ctrl+Alt+R's launcher (red/background.py), which
only looked at red.pid, started a second one.

So the voice mode takes a Windows named mutex for this user session and keeps it until it quits; Windows
lets it go by itself if Perch crashes. A second voice Perch finds it taken and stops before loading
anything, and the launcher and the watchdog look at it before starting one. Elsewhere than Windows there is
no mutex and every start is allowed.
"""

from __future__ import annotations

import logging
import sys

log = logging.getLogger(__name__)

MUTEX_NAME = "Local\\Perch-voice"      # Local\: per signed-in user session
ERROR_ALREADY_EXISTS = 183
SYNCHRONIZE = 0x00100000


def _kernel32():
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    k.CreateMutexW.restype = wintypes.HANDLE
    k.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    k.OpenMutexW.restype = wintypes.HANDLE
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.CloseHandle.restype = wintypes.BOOL
    return k


class Guard:
    """The mutex while this Perch holds it. `release()` lets it go (also done by Windows at exit)."""

    def __init__(self, handle=None, kernel32=None):
        self.handle, self.kernel32 = handle, kernel32

    def release(self) -> None:
        if self.handle:
            try:
                self.kernel32.CloseHandle(self.handle)
            except Exception:  # noqa: BLE001 - quitting anyway
                pass
            self.handle = None


def take(name: str = MUTEX_NAME, *, kernel32=None, last_error=None) -> Guard | None:
    """This Perch's claim to be the voice Perch: a Guard, or None when another Perch already holds it."""
    if kernel32 is None:
        if sys.platform != "win32":
            return Guard()
        kernel32 = _kernel32()
    if last_error is None:
        import ctypes
        last_error = ctypes.get_last_error
    handle = kernel32.CreateMutexW(None, False, name)
    if not handle:
        log.warning("Couldn't make the one-Perch mutex (error %s); starting anyway", last_error())
        return Guard()
    if last_error() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        return None
    return Guard(handle, kernel32)


def running(name: str = MUTEX_NAME, *, kernel32=None) -> bool:
    """True when a voice Perch is running in this user session (it holds the mutex)."""
    if kernel32 is None:
        if sys.platform != "win32":
            return False
        kernel32 = _kernel32()
    handle = kernel32.OpenMutexW(SYNCHRONIZE, False, name)
    if not handle:
        return False
    kernel32.CloseHandle(handle)
    return True
