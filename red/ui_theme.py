"""One look for Perch's own screens (W5): the model picker, the reminder and to-do cards, the menu tiles.

Colours and one stylesheet, so the Settings pages, the wizard, the cards and the companion's menu look like
one app. The look is Perch's own: a white card with a soft border and a rounded corner, one accent colour
(the companion's, Perch's by default), and plain words. Light by default, since the Settings window follows
the system; the companion's own surfaces use `DARK`.
"""

from __future__ import annotations

ACCENT = "#e5484d"           # Perch's colour: the listening dot, the primary button, the chosen card
INK = "#1f2328"
MUTED = "#6b6b6b"
LINE = "#e3e3e8"
SOFT = "#f6f6f9"
CARD = "#ffffff"
GOOD = "#2e7d32"
WARN = "#b26a00"
BAD = "#b3261e"

DARK = {"bg": "#1b1c22", "card": "#25262e", "line": "#34353f", "ink": "#f1f1f4", "muted": "#a0a1ad"}


def accent_of(accent: str | None) -> str:
    """A companion's accent colour if it is a real "#rrggbb", else Perch's."""
    text = (accent or "").strip()
    if len(text) == 7 and text[0] == "#" and all(c in "0123456789abcdefABCDEF" for c in text[1:]):
        return text
    return ACCENT


def card_style(accent: str | None = None) -> str:
    """The stylesheet for a page of cards. `QFrame#card` is a card; its `state` property is "use" for the
    one chosen (accent border), "off" for one that can't work here (faded)."""
    a = accent_of(accent)
    return f"""
QFrame#card {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 12px; }}
QFrame#card[state="use"] {{ border: 2px solid {a}; }}
QFrame#card[state="off"] {{ background: {SOFT}; }}
QLabel#cardTitle {{ font-size: 15px; font-weight: 600; color: {INK}; }}
QLabel#cardChip {{ background: {SOFT}; color: {MUTED}; border-radius: 8px; padding: 1px 8px; font-size: 11px; }}
QLabel#cardChip[best="true"] {{ background: {a}; color: white; }}
QLabel#cardLine {{ color: {MUTED}; }}
QLabel#fitgood {{ color: {GOOD}; font-weight: 600; }}
QLabel#fitslow {{ color: {WARN}; font-weight: 600; }}
QLabel#fitno {{ color: {BAD}; font-weight: 600; }}
QLabel#pcLine {{ background: {SOFT}; border-radius: 10px; padding: 8px 12px; color: {INK}; font-weight: 600; }}
QLabel#groupTitle {{ font-size: 16px; font-weight: 600; color: {INK}; margin-top: 6px; }}
QPushButton#primary {{ background: {a}; color: white; border: none; border-radius: 8px; padding: 6px 14px;
                       font-weight: 600; }}
QPushButton#primary:disabled {{ background: {LINE}; color: {MUTED}; }}
QPushButton#quiet {{ background: transparent; color: {MUTED}; border: 1px solid {LINE}; border-radius: 8px;
                     padding: 6px 12px; }}
QPushButton#quiet:hover {{ color: {INK}; border-color: {MUTED}; }}
"""
