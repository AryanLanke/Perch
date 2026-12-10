"""Perch's log files: a rotating handler for our own logs, and a best-effort move-aside for a log an
outside program writes (Ollama's), so they don't grow without bound on a laptop disk.
"""

from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

MAX_BYTES = 5 * 1024 * 1024        # one log file: 5 MB, then .1, .2, .3
BACKUPS = 3
FORMAT = "%(asctime)s %(name)s %(levelname)s %(message)s"


def rotating_handler(path: Path, *, max_bytes: int = MAX_BYTES, backups: int = BACKUPS) -> logging.Handler:
    """A file handler for `path` that rotates at `max_bytes` and keeps `backups` old files."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(path, maxBytes=max_bytes, backupCount=backups, encoding="utf-8")
    handler.setFormatter(logging.Formatter(FORMAT))
    return handler


def configure(path: Path, *, level: int = logging.INFO) -> logging.Handler:
    """Send the root logger to `path`, rotating it. Returns the handler (tests remove it)."""
    handler = rotating_handler(path)
    root = logging.getLogger()
    root.setLevel(level)
    root.addHandler(handler)
    return handler


def move_aside(path: Path, *, max_bytes: int = MAX_BYTES) -> bool:
    """An outside program's log that has grown past `max_bytes`: keep one `.old` copy and let the program
    start a new one. Best effort: False when there is nothing to do, or the file is held open by a
    running server (Windows refuses the rename)."""
    try:
        if path.stat().st_size <= max_bytes:
            return False
        os.replace(path, path.with_name(path.name + ".old"))
        return True
    except OSError:
        return False
