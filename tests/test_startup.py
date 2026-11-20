"""The sign-in shortcut helper, with a fake Startup folder and a fake PowerShell. Never real."""

import base64
import subprocess
from pathlib import Path

import pytest

from red import __main__ as cli
from red import startup as st


class FakePowerShell:
    """Records the call and writes the .lnk the real script would write."""

    def __init__(self, code=0, write=True):
        self.code, self.write, self.calls = code, write, []

    def __call__(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        if self.write and self.code == 0:
            Path(kwargs["env"]["RED_LNK_PATH"]).write_bytes(b"lnk")
        return subprocess.CompletedProcess(argv, self.code, stdout="", stderr="boom" if self.code else "")


@pytest.fixture
def folder(tmp_path):
    return tmp_path / "Startup"


def make(folder, runner, home=Path("D:/RED")):
    return st.Startup(home, folder=lambda: folder, runner=runner,
                      python=lambda: "D:\\RED\\.venv\\Scripts\\pythonw.exe",
                      workdir=Path("D:/RED/red"))


def test_on_creates_shortcut_through_fixed_script(folder):
    ps = FakePowerShell()
    s = make(folder, ps)
    assert not s.is_on()
    reply = s.on()
    assert s.is_on() and "start when you sign in" in reply
    assert len(ps.calls) == 2                       # Red + the hotkey watcher
    argv, kwargs = ps.calls[0]
    assert argv[0].lower().endswith("powershell.exe") and "-EncodedCommand" in argv
    script = base64.b64decode(argv[-1]).decode("utf-16-le")
    assert "CreateShortcut($env:RED_LNK_PATH)" in script
    assert "D:\\RED" not in script                # paths only travel in environment variables
    env = kwargs["env"]
    assert env["RED_LNK_PATH"] == str(folder / "Red.lnk")
    assert env["RED_LNK_TARGET"].endswith("pythonw.exe")
    assert env["RED_LNK_ARGS"] == f"-m red --home {Path('D:/RED')} background"
    assert env["RED_LNK_CWD"] == str(Path("D:/RED/red"))
    assert env["RED_LNK_STYLE"] == "7"
    assert "shell" not in kwargs
    hotkey_env = ps.calls[1][1]["env"]
    assert hotkey_env["RED_LNK_PATH"] == str(folder / "Red Hotkey.lnk")
    assert hotkey_env["RED_LNK_ARGS"] == f"-m red --home {Path('D:/RED')} hotkey"


def test_home_with_spaces_is_quoted(folder):
    ps = FakePowerShell()
    make(folder, ps, home=Path("C:/Users/A B/Red")).on()
    assert ps.calls[0][1]["env"]["RED_LNK_ARGS"] == f'-m red --home "{Path("C:/Users/A B/Red")}" background'
    assert ps.calls[1][1]["env"]["RED_LNK_ARGS"] == f'-m red --home "{Path("C:/Users/A B/Red")}" hotkey'


def test_on_failure_is_reported(folder):
    with pytest.raises(st.StartupError, match="boom"):
        make(folder, FakePowerShell(code=1)).on()
    with pytest.raises(st.StartupError):
        make(folder, FakePowerShell(write=False)).on()     # said OK, but no file


def test_off_and_status(folder):
    s = make(folder, FakePowerShell())
    assert "doesn't start" in s.status()
    assert "wasn't set" in s.off()
    s.on()
    assert "starts when you sign in" in s.status()
    assert s.hotkey_shortcut.is_file()
    assert "won't start" in s.off()
    assert not s.is_on() and not s.hotkey_shortcut.is_file()


def test_main_reports_errors(folder, capsys):
    assert st.main("on", Path("x"), make(folder, FakePowerShell(code=1))) == 1
    assert "error:" in capsys.readouterr().err
    assert st.main(None, Path("x"), make(folder, FakePowerShell())) == 0


def test_cli_startup_and_home_flag(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(st, "main", lambda action, home: seen.append((action, home)) or 0)
    monkeypatch.setenv("RED_HOME", "placeholder")   # restored by monkeypatch afterwards
    monkeypatch.setattr(cli, "connect", lambda s: (_ for _ in ()).throw(AssertionError("no LLM")))
    assert cli.main(["--home", str(tmp_path), "startup", "off"]) == 0
    assert seen == [("off", tmp_path)]
    import os
    assert os.environ["RED_HOME"] == str(tmp_path)


def test_startup_folder_is_known(monkeypatch):
    monkeypatch.setattr("red.known_folders._shell_folder_path", lambda guid: None)
    monkeypatch.setenv("APPDATA", "C:\\Users\\me\\AppData\\Roaming")
    assert st.startup_folder() == Path(
        "C:/Users/me/AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Startup")


# --- the sign-in task (A2h step 2) --------------------------------------------------------------

class FakeSchtasks:
    """Stands in for schtasks.exe: remembers whether the task exists. Never the real one."""

    def __init__(self, create_code=0):
        self.create_code, self.exists, self.calls, self.xml = create_code, False, [], ""

    def __call__(self, argv, **kwargs):
        assert argv[0] == "schtasks.exe"
        self.calls.append(argv[1:])
        code = 0
        if argv[1] == "/Create":
            self.xml = Path(argv[argv.index("/XML") + 1]).read_text(encoding="utf-16")
            code = self.create_code
            self.exists = self.exists or code == 0
        elif argv[1] == "/Query":
            code = 0 if self.exists else 1
        elif argv[1] == "/Delete":
            self.exists = False
        return subprocess.CompletedProcess(argv, code, stdout="", stderr="Access is denied." if code else "")


def with_task(folder, tmp_path, schtasks, shortcuts=None):
    task = st.SignInTask(tmp_path, runner=schtasks, python=lambda: r"D:\RED\.venv\Scripts\pythonw.exe",
                         workdir=Path("D:/RED/red"), user=lambda: r"PC\me")
    return st.Startup(tmp_path, folder=lambda: folder, runner=shortcuts or FakePowerShell(),
                      python=lambda: r"D:\RED\.venv\Scripts\pythonw.exe", workdir=Path("D:/RED/red"),
                      task=task)


def test_on_makes_a_sign_in_task_with_no_delay_and_removes_the_old_shortcuts(folder, tmp_path):
    folder.mkdir()
    (folder / st.SHORTCUT_NAME).write_bytes(b"old")
    (folder / st.HOTKEY_SHORTCUT_NAME).write_bytes(b"old")
    schtasks = FakeSchtasks()
    startup = with_task(folder, tmp_path, schtasks)
    assert "as soon as you sign in" in startup.on()
    xml = schtasks.xml
    assert "<LogonTrigger>" in xml and "<Delay>" not in xml and r"<UserId>PC\me</UserId>" in xml
    assert "<Priority>4</Priority>" in xml and "<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>" in xml
    assert "<RunLevel>LeastPrivilege</RunLevel>" in xml
    assert xml.index("background") < xml.index("hotkey")         # Red first, then the watcher
    assert not (folder / st.SHORTCUT_NAME).exists() and not (folder / st.HOTKEY_SHORTCUT_NAME).exists()
    assert startup.is_on() and "Task Scheduler" in startup.status()


def test_a_refused_task_falls_back_to_the_startup_folder(folder, tmp_path):
    startup = with_task(folder, tmp_path, FakeSchtasks(create_code=1))
    said = startup.on()
    assert "Startup folder instead" in said and "Access is denied" in said
    assert (folder / st.SHORTCUT_NAME).exists()


def test_off_removes_the_task_and_the_shortcuts(folder, tmp_path):
    schtasks = FakeSchtasks()
    startup = with_task(folder, tmp_path, schtasks)
    startup.on()
    assert startup.off() == "Red won't start at sign-in any more."
    assert not schtasks.exists and not startup.is_on()
    assert startup.off() == "Red wasn't set to start at sign-in."
