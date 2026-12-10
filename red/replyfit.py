"""Does a reply fit what was said? The checks behind docs/archive/plan-v1.md A2f (the user's flaws of 2026-11-15, 03:08-03:21).

That night Asha answered "I don't wanna tell you" with three sentences ending "I'm here when you're
ready", told the user "You don't need a song recommendation ... you need someone to hear the quiet
part" when they asked for a song, said her persona's example ("'Kun Faya Kun'. It feels like someone
opening a window.") word for word twice, and said "like that Ghibli soundtrack you mentioned" when
Ghibli was only in her own taste notes. Each of those is a check here, with no model:

- `STOCK`: assistant lines a friend never says ("I'm here to help", "I'm here when you're ready").
- `copied(reply, source)`: 6 or more words in a row taken from the prompt (examples are written to
  show the voice, never to be said).
- `invented_reference(reply, user_lines)`: "you mentioned X" / "the X you said" when X isn't in
  anything the user said.
- `lecture(reply)`: telling them what they "really need" instead of doing what they asked.
- `short_remark(said)`: 8 words or fewer and not a request for something long: a short reply fits.

`red/chat.py` drops a sentence that fails one of the first four before it is spoken (copied only
against the examples, so a true line about what Perch can do isn't lost); `red/sim/rules.py` and the
replay grade every reply with all of them.
"""

from __future__ import annotations

import re

STOCK = re.compile(
    r"\b(?:how can i (?:help|assist)|i'?m here to help|as an ai|language model|"
    r"is there anything else|let me know if|you'?re the boss|feel free to|"
    r"i'?m just an? (?:ai|program|assistant)|what can i do for you|"
    r"i'?m searching|searching (?:on )?the web|let me (?:search|look that up|look it up)|"
    # The comfort lines that end a reply without saying anything (A2f, 2026-11-15 03:08).
    r"i'?m (?:always |right |still )?here (?:when(?:ever)? you(?:'re| are)? ready|for you|if you (?:need|want|ever))|"
    r"(?:whenever|when) you'?re ready, i'?m|i'?m all ears|here to listen|your feelings are valid)\b", re.I)

COPY_WORDS = 6                 # this many words in a row from the prompt is a copy

_WORD = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")


def words(text: str) -> list[str]:
    """Lower-case words, apostrophes kept inside a word ("I'd" -> "i'd"), quotes and punctuation out."""
    return _WORD.findall(str(text or "").lower().replace("’", "'"))


def copied(reply: str, source: str, n: int = COPY_WORDS) -> str:
    """The first run of `n`+ words of `reply` that is also in `source`, as text ("" when there is none)."""
    said = words(reply)
    if len(said) < n:
        return ""
    have = words(source)
    grams = {tuple(have[i:i + n]) for i in range(len(have) - n + 1)}
    i = 0
    while i <= len(said) - n:
        if tuple(said[i:i + n]) in grams:
            j = i + n
            while j < len(said) and tuple(said[j - n + 1:j + 1]) in grams:
                j += 1
            return " ".join(said[i:j])
        i += 1
    return ""


# --- "you mentioned X" ------------------------------------------------------------------------------

_SAID_VERB = r"(?:mentioned|brought up|talked about|were talking about|said|told me about|told me|asked about)"
# "the Ghibli soundtrack you mentioned", "that song you brought up"
_BEFORE = re.compile(rf"\b(?:the|that|this|those|these|your)\s+((?:[\w'-]+\s+){{0,3}}?[\w'-]+)\s+you(?:'ve| have)?\s+"
                     rf"{_SAID_VERB}\b", re.I)
# "you mentioned Ghibli", "like you said about the exam", "you told me about your sister"
_AFTER = re.compile(rf"\byou(?:'ve| have)?\s+{_SAID_VERB}\s+(?:about\s+|that\s+|how\s+)?((?:[\w'-]+\s*){{1,4}})", re.I)
# "...you mentioned is perfect": a verb right after the phrase means the thing came before it.
_PREDICATE = re.compile(r"(?:is|was|are|were|sounds|seems|feels|has|had|would|will|could|might|can|does|did|"
                        r"really|still|earlier|before|yesterday|today)\b", re.I)
_STOP = frozenset("""
a an the that this those these your you my me i it its it's is are was were be been and or but so of to in on at for
with about like just really kind sort some any one thing things stuff something earlier before last time today
yesterday ago once again too also very much more how what when where why who which there here then them they he she
him her his we us our it'd i'd i'm you're don't didn't can't won't wanna gonna feel feeling felt want wanted
""".split())


def _content(phrase: str) -> list[str]:
    return [w for w in words(phrase) if w not in _STOP and len(w) >= 3]


def _known(word: str, heard: set[str]) -> bool:
    stem = word[:5]
    return any(h == word or (len(h) >= 4 and h[:5] == stem) for h in heard)


def invented_reference(reply: str, user_lines) -> str:
    """The thing a reply says the user mentioned when nothing they said holds it ("" when fine).

    Only a phrase with a content word counts ("like you said" alone can't be checked, so it passes)."""
    heard = {w for line in user_lines or () for w in words(line)}
    named: list[tuple[int, int]] = []           # "the X you mentioned": what follows is about X, not X
    for m in _BEFORE.finditer(reply or ""):
        named.append(m.span())
        thing = _content(m.group(1))
        if thing and not any(_known(w, heard) for w in thing):
            return " ".join(words(m.group(1)))
    for m in _AFTER.finditer(reply or ""):
        if any(a <= m.start() < b for a, b in named) or _PREDICATE.match(m.group(1)):
            continue
        thing = _content(m.group(1))
        if thing and not any(_known(w, heard) for w in thing):
            return " ".join(words(m.group(1)))
    return ""


# --- telling them what they need --------------------------------------------------------------------

_LECTURE = re.compile(
    r"\byou don'?t (?:really |actually )?need (?:a |an |the |another |more |any )?[\w' ]{1,40}?[,;.]?\s*"
    r"(?:you|what you) (?:really |actually |just )?need\b"
    r"|\bwhat you (?:really|actually|truly) need\b"
    r"|\byou need someone to\b"
    r"|\b(?:instead of|rather than) (?:a|another) (?:song|recommendation|playlist)\b", re.I)


def lecture(reply: str) -> str:
    """'You don't need a song recommendation ... you need someone to hear the quiet part' ("" when fine)."""
    m = _LECTURE.search(reply or "")
    return m.group(0) if m else ""


# --- how long a reply should be ---------------------------------------------------------------------

SHORT_REMARK = 8               # words: "I don't wanna tell you", "What's up?", "I'm feeling lonely right now"
SHORT_SENTENCES = 2            # the most a reply to one says
# Asking for something long, however short the sentence: "tell me a story", "explain recursion".
_WANTS_MORE = re.compile(r"\b(?:story|stories|poem|explain|describe|details?|detailed|tell me (?:about|more)|"
                         r"more about|steps|step by step|how (?:do|does|did|can|to|would)|why|list|summar\w+|"
                         r"compare|difference|advice|teach)\b", re.I)


def short_remark(said: str) -> bool:
    """A remark of SHORT_REMARK words or fewer that doesn't ask for something long."""
    n = len(words(said))
    return 0 < n <= SHORT_REMARK and not _WANTS_MORE.search(said or "")


_SENTENCE_END = re.compile(r"[.!?]+(?=\s|$)")


def sentence_count(text: str) -> int:
    """Sentences in a reply as spoken (a trailing piece without a full stop counts as one)."""
    text = " ".join(str(text or "").split())
    if not text:
        return 0
    parts = [p for p in _SENTENCE_END.split(text) if re.search(r"\w", p)]
    return max(1, len(parts))


__all__ = ["COPY_WORDS", "SHORT_REMARK", "SHORT_SENTENCES", "STOCK", "copied", "invented_reference", "lecture",
           "sentence_count", "short_remark", "words"]
