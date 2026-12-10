"""The companion's persona and the user's own personality text, added to the chat prompt."""

from __future__ import annotations

from pathlib import Path
from . import emotion as _emotion
from .chat_prompts import LEVELS


MAX_PERSONALITY = 800           # characters of the user's own personality text


def personality_path(home: Path) -> Path:
    """The user's own words on how Perch should be (the Perch app, General page)."""
    return Path(home) / "config" / "personality.txt"


def read_personality(home: Path) -> str:
    """The custom personality text, or "" when there's none."""
    try:
        text = personality_path(home).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""
    return " ".join(text.split())[:MAX_PERSONALITY]


def write_personality(home: Path, text: str) -> Path:
    """Save it (an empty text removes the file). Returns the path."""
    path = personality_path(home)
    text = text.strip()[:MAX_PERSONALITY]
    if not text:
        path.unlink(missing_ok=True)
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n", encoding="utf-8")
    return path


def persona_prompt(companion) -> str:
    """persona.md as prompt text: the headings out, the rest as written."""
    lines = [line for line in companion.persona.splitlines() if not line.lstrip().startswith("#")]
    return "\n".join(lines).strip()


def with_persona(system: str, companion, level: str | None = None) -> str:
    """The fixed rules first (so Ollama reuses its cache), then who the active companion is, then how
    much they say at this chattiness `level` (the pack's own when None). All of it changes only when
    the companion or the level does, so the whole system prompt stays cached between turns."""
    if companion is None:
        return system
    text = persona_prompt(companion)
    level = level or getattr(companion, "chattiness", "friendly")
    feeling = (f"\nStart every reply with how you feel, in brackets: {_emotion.PROMPT_LIST}. "
               "It is never spoken, so don't mention it.")
    length = f"\n{LEVELS.get(level, LEVELS['friendly'])}"
    if not text:
        return f"{system}\nYour name is {companion.name}.{length}{feeling}"
    return (f"{system}\nWho you are. The rules above about what you never make up still apply.\n"
            f"{text}{length}{feeling}")


def with_personality(system: str, personality: str) -> str:
    """The fixed prompt first (so Ollama reuses its cache), then the user's tuning."""
    if not personality.strip():
        return system
    return (f"{system}\nThe user tuned your personality like this. Follow it, within the rules "
            f"above:\n{personality.strip()}")
