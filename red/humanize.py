"""Cleaning a reply so it sounds like a person: no invented life, no written laughter."""

from __future__ import annotations

import logging
import re
from . import emotion as _emotion


log = logging.getLogger(__name__)


# Lines a person on the other end of a chat would never say, because they describe a life
# Perch doesn't have ("Just waiting by my terminal...", "watching the clock tick down to
# lunch", "no music playing"): the user's complaint of 2026-11-13. Chat drops a sentence
# like this before it is spoken; scripts/chat_eval.py counts them.
_INVENTED_LIFE = re.compile(
    r"\b(?:(?:just |been |i'?m |i was |sitting (?:here )?)?waiting (?:here |around )?(?:for you|by|at|on|in|here|around)"
    r"|my (?:terminal|desk|chair|room|coffee|tea|lunch|dinner|breakfast|morning|afternoon|evening|day|weekend|"
    r"body|hands|eyes|bed|house|home|friends?|family)\b"
    r"|(?:the|a) clock|tick(?:ing)? (?:down|away)"
    # Food is fine as an opinion ("biryani for dinner, obviously"); having it is a life.
    r"|\bi(?:'m| am| was|'ve| have)? (?:just )?(?:having|eating|grabbing|making|drinking|had|got)\b[\w' ]{0,20}?"
    r"\b(?:lunch|dinner|breakfast|coffee|tea|chai|snacks?)\b|\b(?:lunch|coffee|tea) break\b"
    r"|(?:no |any )?(?:music|movies?|songs?) (?:is |are )?(?:playing|looping|on)\b"
    r"|staring at (?:the|my|this) (?:screen|wall|ceiling|code)|sitting here|hanging out here|chilling here"
    r"|(?:code|bytes|pixels|circuits) and curiosity|humming along|processing (?:stuff|things)"
    r"|i'?ll (?:just )?(?:sit|wait|be (?:here|sitting|waiting))|guarding|stuck here"
    r"|(?:just )?finished (?:reviewing|reading|watching|looking at|going through)"
    r"|i (?:went|ate|slept|walked|drank|cooked|watched|listened|played|binged|rewatched|replayed|tasted)\b"
    # Taste is opinions, not a history: "I've been playing Hades", "I've watched it twice".
    r"|i'?ve (?:been )?(?:listening|playing|watching|reading|binging|bingeing|replaying|rewatching)\b"
    r"|i'?ve (?:listened|played|watched|binged|rewatched|replayed|eaten|tasted)\b"
    # A music lover's version of the same thing: a playlist running, a song in their head.
    r"|\bvibin(?:g|')?(?!\w)|\bon repeat\b|stuck on a loop|(?:in|inside) my (?:head|ears|speakers)"
    r"|just (?:waiting (?:for|here)|existing|thinking about (?:what|how|that|your|the|you)\b)|your last (?:text|message)|my circuits|running (?:a bit |a little )?hot|open tabs"
    r"|my (?:speakers|headphones|playlists?|ears|head)\b"
    r"|(?:i'?m|i am|just|been) (?:listening|jamming|grooving|humming|spinning) to\b"
    r"|(?:listening|jamming|grooving) to (?:a|an|some|the|this|that|my) (?:playlist|song|track|album|music|beat|tune|mix)"
    r")", re.IGNORECASE)


_LAUGHTER = re.compile(r"\b(?:ha(?:ha)+|he(?:he)+|lol|lmao|rofl)\b|\*[^*]{1,30}\*|\((?:laughs|chuckles|grins)\)",
                       re.IGNORECASE)


# Words that make the time of day matter to the reply ("I already woke up", "it's late").
_TIME_TALK = re.compile(r"\b(?:time|today|tonight|tomorrow|yesterday|morning|afternoon|evening|night|late|"
                        r"early|day|week|weekend|monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
                        r"sleep|sleepy|asleep|woke|wake|awake|tired|bed|lunch|dinner|breakfast|hour|hours|"
                        r"o'?clock|am|pm)\b", re.IGNORECASE)


def invented_life(text: str) -> bool:
    """True when `text` narrates a life Perch doesn't have (a desk, lunch, waiting by a terminal)."""
    return bool(_INVENTED_LIFE.search(text))


def written_laughter(text: str) -> bool:
    """"haha", "lol", "*laughs*": fine in a text, odd when a voice reads it out."""
    return bool(_LAUGHTER.search(text))


def human(sentence: str) -> str:
    """One sentence as a person would say it: "" when it narrates an invented life,
    written laughter taken out ("Haha, fair." -> "Fair.")."""
    sentence, _ = _emotion.split_tag(sentence or "")          # a tag is never read aloud
    if not sentence or invented_life(sentence):
        if sentence:
            log.info("Dropped an invented-life line: %r", sentence[:120])
        return ""
    if written_laughter(sentence):
        sentence = _LAUGHTER.sub("", sentence)
        sentence = re.sub(r"^[\s,.!?;:-]+", "", " ".join(sentence.split()))
        sentence = sentence[:1].upper() + sentence[1:]
    return sentence if re.search(r"\w", sentence) else ""
