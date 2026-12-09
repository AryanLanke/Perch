"""Import every module under red/ (no window, no microphone: the Qt ones run offscreen) and say which fail.

    $env:QT_QPA_PLATFORM = "offscreen"; python scripts\\import_all.py

Plugin folders (red/plugins/<name>/) are loaded from files, not imported, so they are skipped. Exit 1 on any failure.
"""

from __future__ import annotations

import importlib
import os
import pkgutil
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import red  # noqa: E402


def main() -> int:
    failed, count = [], 0
    for info in pkgutil.walk_packages(red.__path__, "red."):
        if info.name.startswith("red.plugins.") or info.name.endswith(".__main__"):
            continue
        count += 1
        try:
            importlib.import_module(info.name)
        except BaseException as e:  # noqa: BLE001 - report everything, including SystemExit
            failed.append((info.name, f"{type(e).__name__}: {e}"))
    for name, why in failed:
        print(f"FAIL {name}: {why}")
    print(f"{count} modules, {len(failed)} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
