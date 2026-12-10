"""Run Perch with no window, so closing PowerShell doesn't stop it.

    python -m red background     start Perch hidden, then give you the prompt back
    python -m red stop           stop the hidden Perch (and turn the microphone off)
    python -m red status         say whether a hidden Perch is running

The hidden Perch is the same program with no console. It keeps its process
number in RED_HOME\\logs\\red.pid, and writes to the usual logs. Spoken
confirmations work as usual; typed ones can't, because there is no console.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable

from . import single

log = logging.getLogger(__name__)

PID_NAME = "red.pid"
HOTKEY_PID_NAME = "red-hotkey.pid"
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_NO_WINDOW = 0x08000000


class BackgroundError(RuntimeError):
    pass


def pid_file(home: Path) -> Path:
    return home / "logs" / PID_NAME


def hotkey_pid_file(home: Path) -> Path:
    return home / "logs" / HOTKEY_PID_NAME


def read_pid(home: Path) -> int | None:
    try:
        return int(pid_file(home).read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return None


def _read(path: Path) -> int | None:
    try:
        return int(path.read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return None


def is_running(pid: int, runner: Callable = subprocess.run) -> bool:
    """Whether a python process with this id exists (asked through tasklist)."""
    # CREATE_NO_WINDOW: the hidden watcher has no console, so without it Windows opens one for
    # tasklist, and the watchdog's check every 30 s flashed a PowerShell-like window.
    out = runner(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                 capture_output=True, text=True, timeout=20, creationflags=CREATE_NO_WINDOW)
    return f'"{pid}"' in out.stdout and "python" in out.stdout.lower()


def _pythonw() -> str:
    exe = Path(sys.executable)
    candidate = exe.with_name("pythonw.exe")
    return str(candidate if candidate.is_file() else exe)


def start(home: Path, *, popen: Callable = subprocess.Popen,
          runner: Callable = subprocess.run, python: str | None = None) -> int:
    """Start a hidden Perch. Returns its process id."""
    existing = read_pid(home)
    if existing is not None and is_running(existing, runner):
        raise BackgroundError(f"Perch is already running in the background (process {existing}). "
                              "Use 'python -m red stop' first to restart it.")
    pid_file(home).parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, RED_HOME=str(home))
    proc = popen([python or _pythonw(), "-m", "red", "--home", str(home)],
                 env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                 stderr=subprocess.DEVNULL,
                 creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW)
    pid_file(home).write_text(str(proc.pid), encoding="ascii")
    return proc.pid


def stop(home: Path, *, runner: Callable = subprocess.run) -> bool:
    """Stop the hidden Perch and everything it started. Returns False if none was running."""
    pid = read_pid(home)
    try:
        if pid is None or not is_running(pid, runner):
            return False
        runner(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=30,
               creationflags=CREATE_NO_WINDOW)
        return True
    finally:
        pid_file(home).unlink(missing_ok=True)


def release_pid(home: Path, *, pid: int | None = None, parent: int | None = None) -> bool:
    """A deliberate quit ("Quit Perch", Ctrl+C): delete red.pid so the watchdog doesn't start Perch again.

    Only when the file names this process, or its parent: the venv's pythonw.exe is a launcher that
    starts the real interpreter as a child, so red.pid usually holds the launcher's number. A crash
    never gets here and leaves the file, which is how the watchdog tells the two apart. True when
    the file was deleted.
    """
    pid = os.getpid() if pid is None else pid
    parent = os.getppid() if parent is None else parent
    held = read_pid(home)
    if held is None or held not in (pid, parent):
        return False                  # another Perch's file, or none: not ours to delete
    pid_file(home).unlink(missing_ok=True)
    log.info("Quit on purpose: removed %s, so Perch stays stopped.", PID_NAME)
    return True


def _start_if_needed(home: Path, *, runner: Callable = subprocess.run,
                     popen: Callable = subprocess.Popen, python: str | None = None) -> bool:
    """Start a hidden Perch if none is running. True when one was started."""
    pid = read_pid(home)
    if pid is not None and is_running(pid, runner):
        return False
    if single.running():
        return False              # a Perch started another way (by hand, from the app) is already on
    try:
        start(home, popen=popen, runner=runner, python=python)
    except BackgroundError:
        return False              # another press (or the sign-in shortcut) started it first
    return True


WATCHDOG_SECONDS = 30.0
MAX_RESTARTS_PER_HOUR = 3


class Watchdog:
    """Starts Perch again after a crash (docs/archive/plan-v1.md task 2.4).

    A crash leaves red.pid behind with no process; `python -m red stop` deletes the file, so a
    Perch you stopped on purpose stays stopped. At most MAX_RESTARTS_PER_HOUR, so a Perch that
    crashes at start doesn't loop forever.
    """

    def __init__(self, home: Path, *, runner: Callable = subprocess.run,
                 popen: Callable = subprocess.Popen, python: str | None = None):
        self.home, self.runner, self.popen, self.python = home, runner, popen, python
        self.restarts: list[float] = []
        self.gave_up = False

    def check(self, now: float) -> bool:
        """Restart a crashed Perch. True when it was started again."""
        pid = read_pid(self.home)
        if pid is None or is_running(pid, self.runner):
            return False
        if single.running():          # that one stopped, but another Perch is on: nothing to restart
            pid_file(self.home).unlink(missing_ok=True)
            return False
        self.restarts = [t for t in self.restarts if now - t < 3600]
        if len(self.restarts) >= MAX_RESTARTS_PER_HOUR:
            if not self.gave_up:
                self.gave_up = True
                log.error("Perch stopped %d times in the last hour; not starting it again. See red.log, "
                          "then press the hotkey or run 'python -m red background'.", len(self.restarts))
            return False
        log.warning("Perch stopped unexpectedly (process %s); starting it again.", pid)
        pid_file(self.home).unlink(missing_ok=True)
        try:
            start(self.home, popen=self.popen, runner=self.runner, python=self.python)
        except BackgroundError:
            return False
        self.restarts.append(now)
        self.gave_up = False
        return True


def watch(home: Path, *, hotkey: str, runner: Callable = subprocess.run,
          popen: Callable = subprocess.Popen) -> None:
    """Register the hotkey and start Perch whenever it isn't running. Runs until killed.

    Perch's own listener handles the hotkey while Perch is running, so this only
    acts when Perch is down (the pid file says so). Every WATCHDOG_SECONDS it also
    starts a crashed Perch again (`Watchdog`). A second watcher is refused.
    """
    from .hotkeys import normalize_hotkey   # not .listener: that loads numpy and audio
    try:
        key = normalize_hotkey(hotkey)
    except ValueError as e:
        log.warning("Hotkey watcher won't start: %s", e)
        return
    own = hotkey_pid_file(home)
    existing = _read(own)
    if existing is not None and is_running(existing, runner):
        log.info("A hotkey watcher is already running (process %s).", existing)
        return
    own.parent.mkdir(parents=True, exist_ok=True)
    own.write_text(str(os.getpid()), encoding="ascii")
    try:
        from pynput import keyboard
        hotkeys = keyboard.GlobalHotKeys({key: lambda: _start_if_needed(home, runner=runner,
                                                                        popen=popen)})
        hotkeys.start()
        watchdog = Watchdog(home, runner=runner, popen=popen)
        try:
            while hotkeys.is_alive():
                hotkeys.join(WATCHDOG_SECONDS)
                if hotkeys.is_alive():
                    try:
                        watchdog.check(time.monotonic())
                    except Exception:  # noqa: BLE001 - the hotkey must keep working
                        log.exception("Watchdog check failed")
        finally:
            hotkeys.stop()
    finally:
        own.unlink(missing_ok=True)


def main(action: str, home: Path, hotkey: str | None = None) -> int:
    if action == "background":
        try:
            pid = start(home)
        except BackgroundError as e:
            print(e)
            return 1
        print(f"Perch is running in the background (process {pid}). It takes about 10 seconds to "
              "load; then say \"Hey Perch\" or press Ctrl+Alt+R.\nStop it with: python -m red stop")
        return 0
    if action == "stop":
        if stop(home):
            print("Perch stopped. The microphone is off. (The Ctrl+Alt+R watcher stays on, "
                  "so the hotkey can start Perch again.)")
        else:
            print("No hidden Perch is running.")
        return 0
    if action == "hotkey":
        if hotkey is None:
            print("Perch's hotkey is turned off (RED_HOTKEY), so there's nothing to watch.")
            return 1
        watch(home, hotkey=hotkey)
        return 0
    pid = read_pid(home)
    running = pid is not None and is_running(pid)
    print(f"Perch is running in the background (process {pid})." if running
          else "No hidden Perch is running.")
    return 0
