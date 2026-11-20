"""Start Red when you sign in: two shortcuts in your Startup folder.

    python -m red startup on       create the shortcuts
    python -m red startup off      remove them
    python -m red startup          say whether they're on

"Red.lnk" runs pythonw.exe with "-m red --home <RED_HOME> background", so Red
starts hidden with no console window. "Red Hotkey.lnk" runs a tiny watcher
(red/background.py watch) that keeps Ctrl+Alt+R working even when Red isn't
running: the hotkey then starts Red. The .lnk files are written by a fixed
PowerShell script; the paths reach it only through environment variables, so
nothing is parsed as script.
"""

from __future__ import annotations

import base64
import os
import subprocess
import sys
from pathlib import Path
from typing import Callable

SHORTCUT_NAME = "Red.lnk"
HOTKEY_SHORTCUT_NAME = "Red Hotkey.lnk"
STARTUP_FOLDER_ID = "{B97D20BB-F46A-4C97-BA10-5E3608430854}"   # FOLDERID_Startup
WINDOW_MINIMIZED = 7

_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:RED_LNK_PATH)
$s.TargetPath = $env:RED_LNK_TARGET
$s.Arguments = $env:RED_LNK_ARGS
$s.WorkingDirectory = $env:RED_LNK_CWD
$s.WindowStyle = [int]$env:RED_LNK_STYLE
$s.Description = 'Red voice assistant'
$s.Save()
"""


class StartupError(RuntimeError):
    pass


# --- the sign-in task (A2h step 2: start first, not last) ------------------------------------------
# Windows runs the Startup folder last, after its own startup delay: on 2026-11-15 Red started 68 s after
# the desktop. A Task Scheduler task with a logon trigger and no delay starts with the first things.

TASK_NAME = "Red"


def _user() -> str:
    import getpass
    domain = os.environ.get("USERDOMAIN", "")
    name = os.environ.get("USERNAME") or getpass.getuser()
    return f"{domain}\\{name}" if domain else name


def sign_in_task_xml(python: str, workdir: Path, home: Path, user: str) -> str:
    """At sign-in, no delay: start the hidden Red, then the Ctrl+Alt+R watcher (it runs until sign-out).
    The signed-in user only, no admin rights, normal priority (Task Scheduler's default 7 is below
    normal), on battery too, and no time limit (the default 72 h would stop the watcher)."""
    from xml.sax.saxutils import escape

    def exec_(args: list[str]) -> str:
        return (f"    <Exec>\n      <Command>{escape(python)}</Command>\n"
                f"      <Arguments>{escape(subprocess.list2cmdline(args))}</Arguments>\n"
                f"      <WorkingDirectory>{escape(str(workdir))}</WorkingDirectory>\n    </Exec>\n")

    base = ["-m", "red", "--home", str(home)]
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>Starts Red when you sign in. Turn it off with: python -m red startup off</Description>
    <URI>\\{escape(TASK_NAME)}</URI>
  </RegistrationInfo>
  <Triggers>
    <LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>{escape(user)}</UserId>
    </LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{escape(user)}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>false</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>4</Priority>
  </Settings>
  <Actions Context="Author">
{exec_(base + ["background"])}{exec_(base + ["hotkey"])}  </Actions>
</Task>
"""


class SignInTask:
    """The task through `schtasks` and an XML file (as red/nightly.py does): no admin, no password."""

    def __init__(self, home: Path, runner=subprocess.run, python: Callable[[], str] | None = None,
                 workdir: Path | None = None, user: Callable[[], str] = _user):
        self.home = Path(home)
        self._run = runner
        self._python = python or _python
        self.workdir = workdir or Path(__file__).resolve().parent.parent
        self._user = user

    def _schtasks(self, *args: str) -> subprocess.CompletedProcess:
        try:
            return self._run(["schtasks.exe", *args], capture_output=True, text=True, timeout=30,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError) as e:
            raise StartupError(f"schtasks failed: {e}") from e

    def is_on(self) -> bool:
        return self._schtasks("/Query", "/TN", TASK_NAME).returncode == 0

    def on(self) -> None:
        folder = self.home / "cache" / "startup"
        folder.mkdir(parents=True, exist_ok=True)
        xml = folder / "task.xml"
        xml.write_text(sign_in_task_xml(self._python(), self.workdir, self.home, self._user()), encoding="utf-16")
        r = self._schtasks("/Create", "/TN", TASK_NAME, "/XML", str(xml), "/F")
        if r.returncode != 0:
            raise StartupError("Couldn't create the sign-in task: "
                               + " ".join((r.stderr or r.stdout or "").split())[:200])

    def off(self) -> bool:
        if not self.is_on():
            return False
        r = self._schtasks("/Delete", "/TN", TASK_NAME, "/F")
        if r.returncode != 0:
            raise StartupError("Couldn't remove the sign-in task: "
                               + " ".join((r.stderr or r.stdout or "").split())[:200])
        return True


def startup_folder() -> Path:
    """The user's Startup folder (shell:startup)."""
    from .known_folders import _shell_folder_path
    path = _shell_folder_path(STARTUP_FOLDER_ID)
    if path is not None:
        return path
    appdata = os.environ.get("APPDATA", "").strip()
    if not appdata:
        raise StartupError("Can't find your Startup folder")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def _python() -> str:
    # pythonw.exe has no console window, so Red starts hidden at sign-in.
    exe = Path(sys.executable)
    if exe.name.lower() != "pythonw.exe":
        candidate = exe.with_name("pythonw.exe")
        if candidate.is_file():
            exe = candidate
    return str(exe)


def _powershell() -> str:
    root = os.environ.get("SystemRoot")
    if root:
        ps = Path(root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        if ps.is_file():
            return str(ps)
    return "powershell.exe"


class Startup:
    def __init__(self, home: Path, folder: Callable[[], Path] = startup_folder,
                 runner=subprocess.run, python: Callable[[], str] = _python,
                 workdir: Path | None = None, task: SignInTask | None = None):
        self.home = Path(home)
        self.task = task          # the sign-in task (A2h); None: the Startup-folder shortcuts only
        self._folder = folder
        self._runner = runner
        self._python = python
        self.workdir = workdir or Path(__file__).resolve().parent.parent

    @property
    def shortcut(self) -> Path:
        return self._folder() / SHORTCUT_NAME

    @property
    def hotkey_shortcut(self) -> Path:
        return self._folder() / HOTKEY_SHORTCUT_NAME

    def is_on(self) -> bool:
        return self.shortcut.is_file() or (self.task is not None and self.task.is_on())

    def on(self) -> str:
        fallback = ""
        if self.task is not None:
            try:
                self.task.on()
            except StartupError as e:
                fallback = f" (The sign-in task didn't work: {e}. Using the Startup folder instead.)"
            else:
                self._remove_shortcuts()            # one way to start, or it would start twice
                return ("Red will start as soon as you sign in (Task Scheduler task \"Red\", no delay), "
                        "and Ctrl+Alt+R will start it if it isn't running.")
        return self._shortcuts_on() + fallback

    def _shortcuts_on(self) -> str:
        path = self.shortcut
        path.parent.mkdir(parents=True, exist_ok=True)
        self._write_shortcut(path, ["-m", "red", "--home", str(self.home), "background"])
        self._write_shortcut(self.hotkey_shortcut,
                             ["-m", "red", "--home", str(self.home), "hotkey"])
        return (f"Red will start when you sign in ({path}), and Ctrl+Alt+R will start it "
                f"if it isn't running ({self.hotkey_shortcut}).")

    def _write_shortcut(self, path: Path, args: list[str]) -> None:
        env = dict(os.environ,
                   RED_LNK_PATH=str(path),
                   RED_LNK_TARGET=self._python(),
                   RED_LNK_ARGS=subprocess.list2cmdline(args),
                   RED_LNK_CWD=str(self.workdir),
                   RED_LNK_STYLE=str(WINDOW_MINIMIZED))
        encoded = base64.b64encode(_SCRIPT.encode("utf-16-le")).decode("ascii")
        try:
            result = self._runner(
                [_powershell(), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                 "-EncodedCommand", encoded],
                env=env, capture_output=True, text=True, timeout=30,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError) as e:
            raise StartupError(f"Couldn't create the shortcut: {e}") from e
        if result.returncode != 0 or not path.is_file():
            detail = " ".join(f"{result.stdout or ''} {result.stderr or ''}".split())[:200]
            raise StartupError(f"Couldn't create the shortcut {path}: {detail or result.returncode}")

    def _remove_shortcuts(self) -> list[str]:
        removed = []
        for path in (self.shortcut, self.hotkey_shortcut):
            if path.is_file():
                try:
                    path.unlink()
                    removed.append(path.name)
                except OSError as e:
                    raise StartupError(f"Couldn't remove {path}: {e}") from e
        return removed

    def off(self) -> str:
        removed = self._remove_shortcuts()
        if self.task is not None and self.task.off():
            removed.append(TASK_NAME)
        if not removed:
            return "Red wasn't set to start at sign-in."
        return "Red won't start at sign-in any more."

    def status(self) -> str:
        if self.task is not None and self.task.is_on():
            return ("Red starts as soon as you sign in (Task Scheduler task \"Red\"), and Ctrl+Alt+R starts "
                    "it if it isn't running.")
        if self.shortcut.is_file():
            return (f"Red starts when you sign in ({self.shortcut}), and Ctrl+Alt+R starts it "
                    f"if it isn't running ({self.hotkey_shortcut}).")
        return "Red doesn't start at sign-in. Turn it on with: python -m red startup on"


def main(action: str | None, home: Path, startup: Startup | None = None) -> int:
    startup = startup or Startup(home, task=SignInTask(home))
    try:
        if action == "on":
            print(startup.on())
        elif action == "off":
            print(startup.off())
        else:
            print(startup.status())
    except StartupError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0
