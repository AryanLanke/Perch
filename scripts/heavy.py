"""One heavy session at a time (docs/archive/plan-v1.md "How a session works").

When tracks A and B (or a session and the nightly run) work side by side, only one of them may run
something that takes a lot of RAM, VRAM or CPU: the real model, renders, training, downloads.

    python scripts\\heavy.py status
    python scripts\\heavy.py take A "sim run"        exit 0: yours; exit 1: someone else has it
    python scripts\\heavy.py release A
    python scripts\\heavy.py run A "sim run" -- python -m red.sim run --limit 10

The lock is a small JSON file. It counts as free when the process that took it is gone or it is
older than STALE_SECONDS, so a crashed session never blocks the other one for long.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

STALE_SECONDS = 2 * 3600


def lock_path() -> Path:
    home = Path(os.environ.get("RED_HOME") or r"D:\Perch")
    return home / "cache" / "tracks" / "heavy.lock"


def _alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return bool(ok) and code.value == 259                               # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def holder(path: Path | None = None, *, now: float | None = None, alive=_alive) -> dict | None:
    """Who has the lock now, or None when it's free (missing, unreadable, stale or its process gone)."""
    path = path or lock_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    now = time.time() if now is None else now
    if not isinstance(data, dict) or now - float(data.get("since", 0)) > STALE_SECONDS:
        return None
    pid = int(data.get("pid", 0))
    if pid and not alive(pid):          # pid 0: a bare `take` from a shell that has exited; age only
        return None
    return data


def take(track: str, what: str, *, pid: int = 0, path: Path | None = None,
         now: float | None = None, alive=_alive) -> tuple[bool, dict | None]:
    """Take the lock for `track` (held by process `pid`, or 0: until released or stale).
    Returns (True, None), or (False, the other holder)."""
    path = path or lock_path()
    other = holder(path, now=now, alive=alive)
    if other is not None and other.get("track") != track:
        return False, other
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"track": track, "what": what, "pid": pid, "since": time.time() if now is None else now}
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, path)
    return True, None


def release(track: str, *, path: Path | None = None) -> bool:
    """Give the lock back if `track` has it. True when it was released."""
    path = path or lock_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if data.get("track") != track:
        return False
    path.unlink(missing_ok=True)
    return True


def _describe(data: dict) -> str:
    age = (time.time() - float(data.get("since", 0))) / 60
    return f"track {data.get('track')} has it for {data.get('what')!r} ({age:.0f} min, process {data.get('pid')})"


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in {"status", "take", "release", "run"}:
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd == "status":
        data = holder()
        print("free" if data is None else _describe(data))
        return 0
    if len(argv) < 2:
        print("Say which track: A or B")
        return 2
    track = argv[1].upper()
    if cmd == "release":
        print("released" if release(track) else "it wasn't yours")
        return 0
    what = argv[2] if len(argv) > 2 and argv[2] != "--" else cmd
    if cmd == "take":
        ok, other = take(track, what)
        print("yours" if ok else f"busy: {_describe(other)}; do light work and try later")
        return 0 if ok else 1
    if "--" not in argv:
        print("run needs -- and the command")
        return 2
    command = argv[argv.index("--") + 1:]
    ok, other = take(track, what, pid=os.getpid())       # this process lives as long as the command
    if not ok:
        print(f"busy: {_describe(other)}; do light work and try later")
        return 1
    try:
        return subprocess.call(command)
    finally:
        release(track)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
