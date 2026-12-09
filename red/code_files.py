"""Code in a reply: finding the code blocks, naming a file, opening it in VS Code."""

from __future__ import annotations

import re
from pathlib import Path


# --- text -----------------------------------------------------------------------------

_FENCE = re.compile(r"```[ \t]*([\w+#.-]*)[ \t]*\n(.*?)(?:```|\Z)", re.S)


EXTENSIONS = {"python": "py", "py": "py", "powershell": "ps1", "ps1": "ps1", "javascript": "js",
              "js": "js", "typescript": "ts", "ts": "ts", "html": "html", "css": "css",
              "json": "json", "bash": "sh", "sh": "sh", "batch": "bat", "bat": "bat", "cmd": "cmd",
              "c": "c", "cpp": "cpp", "c++": "cpp", "csharp": "cs", "cs": "cs", "java": "java",
              "go": "go", "rust": "rs", "rs": "rs", "sql": "sql", "yaml": "yaml", "toml": "toml",
              "markdown": "md", "md": "md", "text": "txt", "": "txt"}


def split_code(text: str) -> list[tuple[str, str, str]]:
    """'Here: ```python\\nprint(1)\\n``` done' -> [("text", "Here:", ""), ("code", "print(1)", "python"), ...]."""
    parts: list[tuple[str, str, str]] = []
    pos = 0
    for m in _FENCE.finditer(text):
        before = text[pos:m.start()].strip()
        if before:
            parts.append(("text", before, ""))
        parts.append(("code", m.group(2).rstrip("\n"), m.group(1).lower()))
        pos = m.end()
    rest = text[pos:].strip()
    if rest:
        parts.append(("text", rest, ""))
    return parts


def code_filename(language: str, n: int = 1) -> str:
    ext = EXTENSIONS.get(language.lower(), language.lower() if language.isalnum() else "txt")
    return f"red-code-{n}.{ext}" if n > 1 else f"red-code.{ext}"


def vscode_exe() -> Path | None:
    """VS Code's Code.exe, found from code.cmd on PATH (the file VS Code's installer adds)."""
    import shutil
    cmd = shutil.which("code.cmd") or shutil.which("code")
    if not cmd:
        return None
    exe = Path(cmd).resolve().parent.parent / "Code.exe"
    return exe if exe.is_file() else None


def open_in_vscode(path: Path) -> bool:
    """Open a file the user saved in VS Code: Code.exe with the path as one argument, no shell."""
    import subprocess
    exe = vscode_exe()
    if exe is None or not Path(path).is_file():
        return False
    subprocess.Popen([str(exe), str(Path(path).resolve())], close_fds=True)
    return True


def red_code_folder() -> Path:
    """Documents\\Red Code (Documents wherever Windows keeps it)."""
    try:
        from .known_folders import known_folder
        documents = known_folder("documents")
    except Exception:  # noqa: BLE001
        documents = None
    return (documents or Path.home() / "Documents") / "Milo Code"
