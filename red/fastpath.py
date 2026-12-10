"""Instant common commands: "open YouTube", "volume up", "pause", "lock", "shut down".

In the 23:37 voice test the model took 1.3 s of the 2.65 s for "open YouTube".
Clear, common commands don't need it. `match()` turns a sentence into a tool
call only when the whole sentence is one of the forms below; anything else
(None) goes to the model as before. Router.route() checks the call with the
same schema as a model's call, and the Executor asks the same confirmations
(shutdown and restart stay destructive, so they are still confirmed aloud).

It's plain string matching, well under a millisecond, with or without a GPU.
The words are only looked up: an app, folder or site name has to be in a
fixed list (or the allowlist), and a web address has to look like one.
"""

from __future__ import annotations

import re
from typing import Callable

from . import known_folders as _known
from .browser import named_in

# Sites people open by name. Only these names (or something.tld) become URLs.
SITES = {
    "youtube": "https://www.youtube.com", "you tube": "https://www.youtube.com",
    "youtube music": "https://music.youtube.com",
    "github": "https://github.com", "gmail": "https://mail.google.com",
    "google": "https://www.google.com", "google maps": "https://www.google.com/maps",
    "google drive": "https://drive.google.com", "google docs": "https://docs.google.com",
    "netflix": "https://www.netflix.com", "wikipedia": "https://en.wikipedia.org",
    "facebook": "https://www.facebook.com", "instagram": "https://www.instagram.com",
    "twitter": "https://x.com", "reddit": "https://www.reddit.com",
    "amazon": "https://www.amazon.com", "linkedin": "https://www.linkedin.com",
    "whatsapp web": "https://web.whatsapp.com", "chatgpt": "https://chatgpt.com",
    "hotstar": "https://www.hotstar.com", "prime video": "https://www.primevideo.com",
}
_DOMAIN = re.compile(r"(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|org|net|io|dev|in|co|ai|app|edu|gov|tv|me)")

# Politeness and Perch's name, taken off both ends before matching.
_LEAD = re.compile(r"^(?:(?:hey|ok|okay|yo)[,\s]+)?(?:(?:perch|milo)\b[,\s]*)?(?:(?:can|could|would|will) you\s+|"
                   r"please\s+|just\s+|go ahead and\s+|i want you to\s+)*")
_TAIL = re.compile(r"(?:\s+(?:for me|please|now|right now|perch|milo|real quick|quickly))+$")

_BROWSER_SUFFIX = re.compile(r"\s+(?:in|from|on|using|with)\s+(?:the\s+)?(?:google\s+|microsoft\s+|mozilla\s+)?"
                             r"(chrome|edge|firefox)(?:\s+browser)?$")


def normalize(text: str) -> str:
    text = text.lower().replace("’", "'").strip()
    text = re.sub(r"[.!?,;:]+$", "", text).strip()
    text = re.sub(r"\s+", " ", text)
    text = _LEAD.sub("", text)
    text = re.sub(r"\s+for me\b", "", text)          # "open YouTube for me from Chrome"
    text = _TAIL.sub("", text)
    return text.strip(" ,")


def _call(tool: str, **args) -> dict:
    return {"tool": tool, "args": args}


# --- fixed sentences ---------------------------------------------------------------

_FIXED = [
    (r"(?:turn (?:the )?volume up|volume up|turn (?:it|the sound) up|louder|increase (?:the )?volume|"
     r"raise (?:the )?volume)", _call("volume", action="up")),
    (r"(?:turn (?:the )?volume down|volume down|turn (?:it|the sound) down|quieter|lower (?:the )?volume|"
     r"decrease (?:the )?volume|reduce (?:the )?volume)", _call("volume", action="down")),
    (r"(?:mute|mute (?:it|the (?:sound|volume|pc|computer|laptop))|be muted)", _call("volume", action="mute")),
    (r"(?:unmute|unmute (?:it|the (?:sound|volume|pc|computer|laptop)))", _call("volume", action="unmute")),
    (r"pause(?: (?:it|this|that|the (?:music|song|video|track|podcast)|music|youtube|playback))?",
     _call("pause_music")),
    (r"(?:(?:resume|unpause|continue playing|keep playing)(?: (?:it|the (?:music|song|video|podcast)|music|"
     r"playing|playback))?|play|play it|continue)", _call("resume_music")),
    (r"(?:next|skip|next (?:song|track|video|one)|skip (?:it|this|this (?:song|track|video|one))|"
     r"play the next (?:song|track|video|one))", _call("next_song")),
    (r"(?:previous|previous (?:song|track|video|one)|last (?:song|track)|go back a (?:song|track)|"
     r"play the previous (?:song|track|video|one))", _call("previous_track")),
    (r"stop (?:the )?(?:music|song|video|podcast|playing|playback)", _call("stop_music")),
    (r"lock(?: (?:my|the|this) (?:pc|computer|laptop|screen|windows|system))?|lock (?:it|the pc)",
     _call("lock_pc")),
    (r"(?:what time is it|what's the time|what is the time|tell me the time|time(?: now)?|"
     r"what time is it now)", _call("tell_status", what="time")),
    (r"(?:what's the date(?: today)?|what is the date(?: today)?|what's today's date|what is today's date|"
     r"what date is it(?: today)?)", _call("tell_status", what="date")),
    (r"(?:how much battery (?:do i have|is left|have i got)(?: left)?|battery(?: level)?|"
     r"what's (?:my|the) battery(?: level)?)", _call("tell_status", what="battery")),
    (r"(?:take a screenshot|take a screen ?shot|screenshot|capture (?:the|my) screen)", _call("take_screenshot")),
    # The user's own logged sentences (5 of 161 commands): the model's route was 1-2 s of the wait.
    (r"(?:what(?:'s| is) on my screen(?: (?:right )?now)?|what(?:'s| is) on the screen(?: (?:right )?now)?|"
     r"(?:do you |can you )?see (?:what(?:'s| is) on )?my screen|(?:look at|read|describe) (?:my|the) screen|"
     r"what(?:'s| is) on my screen right now)", _call("describe_screen", question="What's on my screen?")),
]
_FIXED_RE = [(re.compile(p), c) for p, c in _FIXED]

# "shut down", "shut down in 2 hours", "restart the pc": the delay is parsed
# here, so even offline these go straight to the tool (the Executor still
# confirms, since shutdown and restart are destructive).
# "in 2 hours", "after 45 minutes", and a correction after it ("after 45 minutes, not 3 hours", red.log
# 2026-11-20 10:32: it went to the model, which said "Got it!" and did nothing).
_DELAY_SUFFIX = r"(?:\s+(?:in|after)\s+(.+?))?(?:,?\s+not\s+(?:in\s+|after\s+)?[\w ]+)?"
_DEVICE = r"(?:the|my|this)\s+(?:pc|computer|laptop|system|machine)"
_POWER = re.compile(
    r"(?:(?:shut\s?down|shutdown|power\s+off|turn\s+off)(?:\s+" + _DEVICE + r")?"
    r"|shut\s+" + _DEVICE + r"\s+down"
    r"|turn\s+" + _DEVICE + r"\s+off)" + _DELAY_SUFFIX
    # "shut it down after 45 minutes": with a delay it's the PC (alone it may be a window: the model decides)
    + r"|shut\s+(?:it|this)\s+down\s+(?:in|after)\s+(.+?)(?:,?\s+not\s+(?:in\s+|after\s+)?[\w ]+)?")
_RESTART = re.compile(r"(?:restart|reboot)(?:\s+" + _DEVICE + r")?" + _DELAY_SUFFIX)
_CANCEL = re.compile(r"cancel(?:\s+the)?\s+(?:shutdown|shut\s?down|restart|reboot)")


def _delay_minutes(said: str) -> int | None:
    """'2 hours', 'half an hour', '1 hour and 30 minutes' -> minutes, or None."""
    said = " ".join(said.split())
    if re.fullmatch(r"half\s+an?\s+hour", said):
        return 30
    if re.fullmatch(r"an?\s+hour\s+and\s+a\s+half", said):
        return 90
    total, found = 0, False
    for part in re.split(r"\s*(?:and|,)\s*", said):
        if re.fullmatch(r"(?:an?|one)\s+hour", part):
            total, found = total + 60, True
            continue
        m = re.fullmatch(r"(\d+)\s*(?:hours?|hrs?|h)", part)
        if m:
            total, found = total + int(m.group(1)) * 60, True
            continue
        m = re.fullmatch(r"(\d+)\s*(?:minutes?|mins?|m)", part)
        if m:
            total, found = total + int(m.group(1)), True
            continue
        return None
    return total if found else None

_SET_VOLUME = re.compile(r"(?:set (?:the )?volume to|volume(?: to)?|turn (?:the )?volume to) (\d{1,3})(?: ?(?:percent|%))?")
_OPEN = re.compile(r"(?:open|launch|start|open up|bring up|go to) (?:the |my )?(.+?)(?: app| application| website| site| folder)?")
_PLAY = re.compile(r"(?:play|put on) (.+?)(?: on youtube)?")
# "Give me a song", "recommend a song", "a song for this mood": a complete request, played with
# Perch's own pick (A2f). Named forms ("a song by Queen") don't fullmatch and go to the model.
_VAGUE_PLAY = re.compile(
    r"(?:(?:give|recommend|suggest|pick|choose|play|put on|throw on) (?:me |us )?"
    r"(?:a |one |some )?(?:good |nice |cool )?(?:song|track|tune|music|songs|something|anything)"
    r"|(?:a|one|some) (?:song|track|tune|music) for (?:this|the|my|any) mood"
    r"|put (?:me |us )?(?:a |one |some )?(?:song|track|tune|music|songs|something|anything) on)"
    r"(?:[, ]+(?:that'?s? )?(?:good|nice|cool|ok|okay|please|now|right now|for (?:this|the|my) mood))*")
_SEARCH_YT = re.compile(r"(?:search (?:on )?youtube for|search youtube|youtube search(?: for)?|find on youtube) (.+)"
                        r"|(?:search(?: for)?|find|look for) (.+?) on youtube")
_SEARCH_WEB = re.compile(r"(?:search (?:the web|online|google|the internet) for|google|search for|search) (.+)")
# A search like these is something else: a file, or a spoken answer (look_up).
_NOT_A_WEB_SEARCH = re.compile(r"\b(?:my|file|files|folder|document|pdf|tell me|explain|and|what|who|how|why)\b")
_NOT_PLAYABLE = re.compile(r"^(?:it|this|that|the next.*|next.*|the previous.*|previous.*|again)$")

# A plain fact question about a named thing goes straight to look_up: the model
# took 1.0-1.2 s to route such questions (red.log, 2026-11-09). Anything personal,
# about Perch, about now (time, weather, news), on screen, a sum, or pointing back
# ("who made it") is left to the model, which knows the conversation and the tools.
_FACT = re.compile(r"(?:who (?:is|was|are|were|made|created|invented|founded|built|developed|designed|"
                   r"owns|wrote|directed|discovered|started)|what (?:is|are|was|were)|what's|"
                   r"tell me about|what do you know about) (.+)")
# More phrasings that skip the router too (docs/archive/plan-v1.md speed step 2): "when was X",
# "where is X", "how tall is X", "what does X mean".
_FACT_MORE = re.compile(
    r"(?:(?:when|where) (?:was|were|is|are)|"
    r"how (?:tall|big|large|far|deep|old|long|fast|high|hot|cold|heavy|wide) (?:is|are|was|were)) (.+)"
    r"|what does (.+?) (?:mean|stand for)")
_NOT_A_FACT = re.compile(
    r"\b(?:my|mine|me|i|i'm|im|you|your|yours|you're|it|its|it's|this|that|these|those|they|them|"
    r"their|he|him|his|she|her|we|us|our|here|there|red|up|time|date|day|today|tonight|tomorrow|"
    r"yesterday|now|weather|temperature|rain|news|headlines|screen|battery|volume|playing|song|music|"
    r"reminder|reminders|timer|alarm|email|emails|mail|inbox|calendar|meeting|meetings|event|events|"
    r"schedule|happening|going|wrong|plan|plans|plus|minus|times|divided|multiplied|squared)\b"
    # An opinion or a suggestion is not a fact: "what's a good name for a cat?" is the model's to answer (A2f
    # replay, 2026-11-15: it went to a web search)
    r"|\b(?:good|best|nice|better|favou?rite|ideas?|names?|suggest|recommend|should|pick)\b"
    r"|\d\s*[-+*/x×^%]\s*\d")


# --- everyday commands with no model call (A-1, A-2: 2026-11-20) --------------------

_NUMBER_WORDS = {"zero": 0, "one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "four": 4, "five": 5,
                 "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
                 "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "forty five": 45, "fifty": 50,
                 "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100,
                 "a hundred": 100, "one hundred": 100}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
         "ninety": 90}
_UNITS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}


def _number(said: str) -> int | None:
    """'60', 'sixty', 'sixty five', 'sixty-five' -> 60 / 65; anything else -> None."""
    said = said.strip().replace("-", " ")
    if said.isdigit():
        return int(said)
    if said in _NUMBER_WORDS:
        return _NUMBER_WORDS[said]
    parts = said.split()
    if len(parts) == 2 and parts[0] in _TENS and parts[1] in _UNITS:
        return _TENS[parts[0]] + _UNITS[parts[1]]
    return None


_NUM = r"(\d{1,3}|[a-z]+(?:[ -][a-z]+)?)"
_PCT = r"(?: ?(?:percent|per cent|%))?"
# "volume up to 60", "turn the volume down to 20", "set the volume at 60%", "make the volume sixty"
_VOLUME_TO = re.compile(
    r"(?:(?:set|put|make|change|turn|bring|get) (?:the |my )?(?:volume|sound)(?: (?:up|down))?"
    r"|(?:turn|bring) (?:up|down) (?:the |my )?(?:volume|sound)"
    r"|(?:increase|decrease|raise|lower|reduce) (?:the |my )?(?:volume|sound)"
    r"|(?:volume|sound)(?: (?:up|down))?)"
    r" (?:to|at|on)? ?" + _NUM + _PCT)
# "turn the volume up by 20", "volume down 20 percent"
_VOLUME_BY = re.compile(r"(?:turn (?:the |my )?(?:volume|sound) |(?:volume|sound) )(up|down) (?:by )?"
                        + _NUM + _PCT)
_VOLUME_MAX = re.compile(r"(?:(?:set |turn |put )?(?:the )?volume (?:to |at |on )?(?:max|maximum|full|the max)"
                         r"|max(?:imum)? volume|full volume|volume all the way up)")
_VOLUME_MORE = [
    (re.compile(r"(?:turn up (?:the |my )?(?:volume|sound)|turn it up(?: a (?:bit|little))?|"
                r"(?:a (?:bit|little) |much )?louder|make it louder|volume up a (?:bit|little))"), _call("volume", action="up")),
    (re.compile(r"(?:turn down (?:the |my )?(?:volume|sound)|turn it down(?: a (?:bit|little))?|"
                r"(?:a (?:bit|little) |much )?quieter|make it quieter|volume down a (?:bit|little))"), _call("volume", action="down")),
    (re.compile(r"(?:mute (?:the )?(?:audio|speakers?|music|video)|turn (?:the )?sound off|sound off)"),
     _call("volume", action="mute")),
    (re.compile(r"(?:turn (?:the )?sound (?:back )?on|sound on|unmute (?:the )?(?:audio|speakers?))"),
     _call("volume", action="unmute")),
]

_THIS = r"(?:(?:this|the|that|my|current) (?:window|app|application|program|one)|this|that|it|the current one)"
# Not "shut it down": that may be the PC (the model decides; shutdown is confirmed aloud anyway).
_CLOSE_THIS = re.compile(r"(?:close|quit|exit) " + _THIS + r"|close(?: it)? out")
_CLOSE_APP = re.compile(r"(?:close|quit|exit) (?:the |my |out of )?(.+?)(?: app| application| window| program)?")
_MIN = r"(?:minimi[sz]e|minimi[sz]e down)"
_WINDOW_THIS = [
    (re.compile(_MIN + r"(?: " + _THIS + r")?"), "minimize"),
    (re.compile(r"(?:maximi[sz]e|make " + _THIS + r" (?:bigger|full size))(?: " + _THIS + r")?"), "maximize"),
    (re.compile(r"(?:restore|unmaximi[sz]e|un ?minimi[sz]e) " + _THIS), "restore"),
]
_WINDOW_APP = [
    (re.compile(_MIN + r" (?:the |my )?(.+?)(?: app| window)?"), "minimize"),
    (re.compile(r"maximi[sz]e (?:the |my )?(.+?)(?: app| window)?"), "maximize"),
    (re.compile(r"(?:restore|unminimi[sz]e) (?:the |my )?(.+?)(?: app| window)?"), "restore"),
    (re.compile(r"(?:switch|go back|change) to (?:the |my )?(.+?)(?: app| window)?"), "switch_to"),
]
_SNAP = re.compile(r"(?:snap|move|put|send|dock) (?:(" + _THIS + r")|(?:the |my )?(.+?)(?: app| window)?)"
                   r"(?: (?:to|on|over to|onto))? (?:the )?(left|right)(?: side| half| of the screen)?")
_SHOW_DESKTOP = re.compile(r"(?:show (?:me )?(?:the |my )?desktop|minimi[sz]e (?:everything|all(?: (?:the )?windows)?)|"
                           r"hide (?:all (?:the )?|every )?windows?|clear the screen)")

# Timers and reminders with a clear length or clock time. Anything vaguer goes to the model.
_TIMER = re.compile(r"(?:(?:set|start|put on|make|give me) (?:a |an |the )?)?(?:timer (?:for|of) (.+)"
                    r"|(.+?) timer)(?: (?:please|now))?")
_REMIND = re.compile(r"remind me (?:in (.+?) (?:to|that|about) (.+)|(?:to|that|about) (.+?) in (.+)"
                     r"|at (.+?) (?:to|that|about) (.+)|(?:to|that|about) (.+?) at (.+))")
_UNIT_SECONDS = {"second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600, "hr": 3600}


def _length_seconds(said: str) -> int | None:
    """'10 minutes', 'ten minute', '1 hour and 30 minutes', 'half an hour', '90 seconds' -> seconds."""
    said = " ".join(said.replace("-", " ").split())
    if re.fullmatch(r"(?:a )?half (?:an? )?hour", said):
        return 1800
    if re.fullmatch(r"an? hour and a half|one and a half hours?", said):
        return 5400
    total = 0
    for part in re.split(r"\s*(?:,|\band\b)\s*", said):
        m = re.fullmatch(r"(.+?) ?(second|sec|minute|min|hour|hr)s?", part)
        if not m:
            return None
        n = _number(m.group(1))
        if n is None:
            return None
        total += n * _UNIT_SECONDS[m.group(2)]
    return total or None


def _clock(said: str) -> str | None:
    """'3 pm', '3:30 pm', '12:20 am', '15:00' -> '15:00' (24 h); a bare '3' is too vague -> None."""
    said = said.replace(".", "").strip()
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))? ?(am|pm|a m|p m)", said)
    if m:
        hour, minute = int(m.group(1)), int(m.group(2) or 0)
        if not 1 <= hour <= 12 or minute > 59:
            return None
        hour = hour % 12 + (12 if m.group(3).replace(" ", "") == "pm" else 0)
        return f"{hour:02d}:{minute:02d}"
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", said)
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else None


def _volume(said: str) -> dict | None:
    if _VOLUME_MAX.fullmatch(said):
        return _call("volume", action="set", percent=100)
    m = _VOLUME_BY.fullmatch(said)
    if m:
        n = _number(m.group(2))
        if n is not None and 1 <= n <= 100:
            return _call("volume", action=m.group(1), percent=n)
    m = _VOLUME_TO.fullmatch(said)
    if m:
        n = _number(m.group(1))
        if n is not None and 0 <= n <= 100:
            return _call("volume", action="set", percent=n)
    for pattern, call in _VOLUME_MORE:
        if pattern.fullmatch(said):
            return {"tool": call["tool"], "args": dict(call["args"])}
    return None


def _named_app(name: str, apps: Callable[[str], bool]) -> str | None:
    """The app as said, if it's one Perch knows (the well-known list or the allowlist)."""
    name = name.strip()
    if not name or re.fullmatch(_THIS, name) or len(name) > 40:
        return None
    return name if apps(name) else None


def _window(said: str, apps: Callable[[str], bool]) -> dict | None:
    if _SHOW_DESKTOP.fullmatch(said):
        return _call("window", action="show_desktop")
    if _CLOSE_THIS.fullmatch(said):
        return _call("window", action="close")
    m = _CLOSE_APP.fullmatch(said)
    if m:
        app = _named_app(m.group(1), apps)
        return _call("window", action="close", app=app) if app else None
    for pattern, action in _WINDOW_THIS:
        if pattern.fullmatch(said):
            return _call("window", action=action)
    m = _SNAP.fullmatch(said)
    if m:
        side = "snap_" + m.group(3)
        if m.group(1):
            return _call("window", action=side)
        app = _named_app(m.group(2), apps)
        return _call("window", action=side, app=app) if app else None
    for pattern, action in _WINDOW_APP:
        m = pattern.fullmatch(said)
        if m:
            app = _named_app(m.group(1), apps)
            if app:
                return _call("window", action=action, app=app)
    return None


def _timer(said: str) -> dict | None:
    m = _TIMER.fullmatch(said)
    if not m:
        return None
    seconds = _length_seconds(m.group(1) or m.group(2))
    if seconds is None or seconds > 7 * 24 * 3600:
        return None
    minutes, rest = divmod(seconds, 60)
    if rest and minutes <= 60:                        # set_timer's seconds go up to an hour
        return _call("set_timer", minutes=minutes, seconds=rest) if minutes else _call("set_timer", seconds=rest)
    return _call("set_timer", minutes=round(seconds / 60))


def _reminder(said: str) -> dict | None:
    m = _REMIND.fullmatch(said)
    if not m:
        return None
    if m.group(1) or m.group(4):
        length, text = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
        seconds = _length_seconds(length)
        if seconds is None or seconds < 60 or seconds % 60:
            return None
        return _call("set_reminder", text=text.strip(), in_minutes=seconds // 60)
    clock, text = (m.group(5), m.group(6)) if m.group(5) else (m.group(8), m.group(7))
    time = _clock(clock)
    return _call("set_reminder", text=text.strip(), time=time) if time and text.strip() else None


def _browser(text: str) -> tuple[str, str | None]:
    """'youtube in edge' -> ('youtube', 'edge')."""
    m = _BROWSER_SUFFIX.search(text)
    if not m:
        return text, None
    return text[:m.start()].strip(), m.group(1)


def _open(target: str, apps: Callable[[str], bool], folders: Callable[[str], bool]) -> dict | None:
    target, browser = _browser(target)
    site = SITES.get(target)
    if site is None and _DOMAIN.fullmatch(target):
        site = "https://" + target
    if browser:
        # "open YouTube in Edge": only websites open in a browser.
        return _call("open_url", url=site, browser=browser) if site else None
    if apps(target):
        return _call("open_app", app=target)
    if folders(target):
        known = _known.canonical(target)            # "documents" -> "Documents", like the model says it
        return _call("open_folder", folder=known.capitalize() if known else target)
    if site:
        return _call("open_url", url=site)
    return None


def _known_app(name: str) -> bool:
    from .allowlist import load_allowlist
    from .tools.apps import AppPaths
    try:
        if load_allowlist().app(name) is not None:
            return True
    except Exception:  # noqa: BLE001 - a broken allowlist: let the model and the tool say so
        return False
    return AppPaths().known(name) is not None


def _known_folder(name: str) -> bool:
    if _known.canonical(name) is not None:
        return True
    from .allowlist import load_allowlist
    try:
        return load_allowlist().folder(name) is not None
    except Exception:  # noqa: BLE001
        return False


def _with_case(call: dict | None, command: str) -> dict | None:
    """Names as the user wrote them ("Edge", "Believer"): matching was done in lower case."""
    if call is None:
        return None
    for key in ("app", "folder", "query", "topic", "text"):
        value = call["args"].get(key)
        if isinstance(value, str):
            i = command.lower().replace("’", "'").find(value)
            if i >= 0:
                call["args"][key] = command[i:i + len(value)]
    return call


def match(command: str, *, apps: Callable[[str], bool] = _known_app,
          folders: Callable[[str], bool] = _known_folder) -> dict | None:
    """A tool call for a clear, common command, or None to ask the model."""
    return _with_case(_match(normalize(command), apps, folders), " ".join(command.split()))


def _match(said: str, apps: Callable[[str], bool], folders: Callable[[str], bool]) -> dict | None:
    if not said or len(said) > 80:
        return None
    for pattern, call in _FIXED_RE:
        if pattern.fullmatch(said):
            return {"tool": call["tool"], "args": dict(call["args"])}
    m = _POWER.fullmatch(said)
    if m:
        delay = m.group(1) or m.group(2)
        minutes = _delay_minutes(delay) if delay else 0
        if minutes is not None:
            return _call("shutdown", minutes=minutes)
    m = _RESTART.fullmatch(said)
    if m:
        minutes = _delay_minutes(m.group(1)) if m.group(1) else 0
        if minutes is not None:
            return _call("restart", minutes=minutes)
    m = _CANCEL.fullmatch(said)
    if m:
        return _call("cancel_shutdown")
    m = _SET_VOLUME.fullmatch(said)
    if m and int(m.group(1)) <= 100:
        return _call("volume", action="set", percent=int(m.group(1)))
    for everyday in (_volume(said), _window(said, apps), _timer(said), _reminder(said)):
        if everyday is not None:
            return everyday
    m = _OPEN.fullmatch(said)
    if m:
        return _open(m.group(1).strip(), apps, folders)
    m = _SEARCH_YT.fullmatch(said)
    if m:
        query, browser = _browser((m.group(1) or m.group(2)).strip())
        args = {"query": query, "site": "youtube"}
        return _call("web_search", **args, **({"browser": browser} if browser else {})) if query else None
    m = _SEARCH_WEB.fullmatch(said)
    if m:
        query, browser = _browser(m.group(1).strip())
        if (not query or _NOT_A_WEB_SEARCH.search(query) or named_in(query)
                or re.search(r"\bspotify\b", query, re.I)):     # the spotify plugin's search
            return None
        return _call("web_search", query=query, **({"browser": browser} if browser else {}))
    m = _VAGUE_PLAY.fullmatch(said)
    if m:
        return _call("play_online", query=said)
    m = _PLAY.fullmatch(said)
    if m:
        query = m.group(1).strip()
        if _NOT_PLAYABLE.fullmatch(query) or _BROWSER_SUFFIX.search(query):
            return None
        return _call("play_online", query=query)
    m = _FACT.fullmatch(said)
    if m and not _NOT_A_FACT.search(m.group(1)):          # the subject, not "tell me about"
        topic = re.sub(r"^(?:a|an|the)\s+", "", m.group(1).strip())
        topic = re.sub(r"\s+(?:about|all about)$", "", topic)       # "what's Punisher about"
        if len(topic) >= 2:
            return _call("look_up", topic=topic)
    m = _FACT_MORE.fullmatch(said)
    if m:
        subject = m.group(1) or m.group(2)
        if subject and not _NOT_A_FACT.search(subject):
            topic = re.sub(r"^(?:a|an|the)\s+", "", subject.strip())
            if len(topic) >= 2:
                return _call("look_up", topic=topic)
    return None
