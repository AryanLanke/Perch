"""`python -m red setup` and its sub-commands: examples, the model, the web search, Google, the allowlist."""

from __future__ import annotations

import logging
import shutil
import sys
from pathlib import Path
from typing import Callable
from .allowlist import AllowlistError, load_allowlist
from .config import Settings, load_settings


log = logging.getLogger("red")


REPO_ROOT = Path(__file__).resolve().parent.parent


EXAMPLE_ALLOWLIST = REPO_ROOT / "allowlist.example.toml"


EXAMPLE_REPOS = REPO_ROOT / "repos.example.toml"


EXAMPLE_CONTACTS = REPO_ROOT / "contacts.example.toml"


EXAMPLE_ENV = REPO_ROOT / ".env.example"


# --------------------------------------------------------------------------
# Setup
# --------------------------------------------------------------------------

def _install_examples(settings: Settings) -> None:
    for example, target in ((EXAMPLE_ALLOWLIST, settings.allowlist_path),
                            (EXAMPLE_REPOS, settings.repos_path),
                            (EXAMPLE_CONTACTS, settings.contacts_path)):
        if not target.exists() and example.is_file():
            shutil.copyfile(example, target)
            print(f"Created {target}; edit it to add your own entries.")
    try:
        from .plugins import install_examples
        print(f"Example plugins are in {install_examples(settings.home)}.")
    except OSError as e:
        print(f"Couldn't copy the example plugins: {e}")


def with_settings(text: str, values: dict[str, str]) -> str:
    """.env text with each `KEY=` line set to values[KEY] (other lines untouched)."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        key = line.split("=", 1)[0].strip()
        if "=" in line and not line.lstrip().startswith("#") and key in values:
            lines[i] = f"{key}={values[key]}"
    return "\n".join(lines) + "\n"


def _setup_model(settings: Settings, detect: Callable | None = None) -> Settings:
    """Pick a starting model for this PC's GPU and RAM (red.hardware).

    A new RED_HOME\\config\\.env gets it written in. An existing .env is
    never changed: Perch only says what it would pick.
    """
    from .hardware import detect as detect_hardware
    from .llm import MODELS

    choice = (detect or detect_hardware)()
    best = MODELS[choice.model].best_for if choice.model in MODELS else ""
    print(f"This PC has {choice.why}. Best fit: {choice.model} ({best}), "
          f"Whisper {choice.whisper_model} on the {choice.whisper_device.upper()}.")
    env = settings.config_dir / ".env"
    if env.exists() or not EXAMPLE_ENV.is_file():
        if settings.llm_model != choice.model:
            print(f"Your settings use {settings.llm_model}. To switch, set "
                  f"RED_LLM_MODEL={choice.model} in {env}.")
        return settings
    values = {"RED_LLM_MODEL": choice.model, "RED_WHISPER_MODEL": choice.whisper_model,
              "RED_WHISPER_DEVICE": choice.whisper_device}
    env.write_text(with_settings(EXAMPLE_ENV.read_text(encoding="utf-8"), values), encoding="utf-8")
    print(f"Created {env} with these. Change them there any time.")
    return load_settings(settings.home)


def _setup_web_search(settings: Settings) -> None:
    """Install Perch's own SearXNG, so look_up can check web pages. Optional: a
    failure is reported and Perch works without it (Wikipedia only)."""
    if not settings.web_search:
        print("Web search is off (RED_WEB_SEARCH=off), so SearXNG isn't installed.")
        return
    from subprocess import CalledProcessError

    from .downloads import DownloadError
    from .searxng import SearxngError, install
    try:
        install(settings)
    except (DownloadError, SearxngError, CalledProcessError, OSError) as e:
        log.warning("SearXNG install failed: %s", e)
        print(f"Web search couldn't be installed ({e}). Perch works without it, answering from "
              "Wikipedia. Run python -m red setup again to retry.")


def _google_command(cmd: str, settings: Settings) -> int:
    from .google_auth import GoogleError, login, logout
    restart = "Restart Perch to use it: python -m red stop, then python -m red background."
    try:
        if cmd == "google-login":
            path = login(settings.home)
            print(f"Signed in. The token is in {path} (only on this PC). {restart}")
        elif logout(settings.home):
            print(f"Signed out of Google, and the token is deleted. {restart}")
        else:
            print("Perch wasn't signed in to Google.")
    except GoogleError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


def _check_allowlist(settings: Settings) -> None:
    try:
        load_allowlist(settings.allowlist_path)
    except AllowlistError as e:
        print(f"warning: {e}", file=sys.stderr)
