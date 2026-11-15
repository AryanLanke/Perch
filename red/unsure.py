"""Ask when unsure (plan.md 4b step 6, part A2e): never silently wrong.

Whisper gives each word a probability (`Transcriber.hear`). When a word that changes the meaning is
unsure, Red asks "Did you say 'date'?" instead of answering the wrong sentence. The answer settles it:
"yes" keeps the sentence, "no, tell" (or just "tell") puts the right word in, anything longer is
taken as the sentence said again, and a plain "no" asks for it once more. Each settled question is
a training label (heard, meant) for the ears (plan.md 4b), kept on this PC only.

Only words that matter are asked about: not "the", "a", "um", nor the wake words, which the wake
stage already checked. Negations ("don't", "not", "no") always matter: they flip the sentence.
"""

from __future__ import annotations

import difflib
import json
import math
import re
import time
from dataclasses import dataclass
from pathlib import Path

# Words whose loss or swap doesn't change what Red does. Negations are not here on purpose.
FUNCTION_WORDS = frozenset("""
a an the and or but so if then than that this these those to of in on at by for with from as into onto
about over up down out off is am are was were be been being it its it's i i'm i've i'll i'd me my mine
you you're your yours we our us he him his she her they them their there here what's that's
do does did has have had will would can could should shall may might must just also too very really
oh uh um uh-huh hmm mm ah er like well okay ok yeah hey hi please
""".split())
NEGATIONS = frozenset("no not don't doesn't didn't can't cannot won't wouldn't isn't aren't wasn't never nothing nobody".split())
# The wake stage already checked these; a wake word unsure is "Herod" again, not a question for the user.
WAKE_WORDS = frozenset("hey red remy asha raid rid read redd".split())

# Below this probability a word that matters is unsure (scripts/hearing_confidence.py; plan.md A2e).
UNSURE_BELOW = 0.4
# Only short sentences: in a long one, one unsure word rarely changes what Red does, and a question
# about word 23 is annoying. A short one ("I don't want to tell you") turns on every word.
MAX_WORDS = 12

_WORD = re.compile(r"[a-z0-9']+")


@dataclass(frozen=True)
class Word:
    """One word as Whisper heard it, with its probability (0-1: the mean of its tokens')."""
    text: str
    probability: float


@dataclass(frozen=True)
class Heard:
    """A transcript with Whisper's confidence (red.stt.Transcriber.hear): each word's probability, the
    lowest segment's avg_logprob, and the beam's other hypotheses (text, score), best first (score:
    log-probability per token, as CTranslate2 gives it; the heard one's is `score`)."""
    text: str
    words: tuple[Word, ...] = ()
    avg_logprob: float | None = None
    score: float | None = None
    others: tuple[tuple[str, float], ...] = ()


def norm(word: str) -> str:
    """'YouTube.' -> 'youtube'; "Don't," -> "don't"."""
    found = _WORD.findall(word.lower().replace("’", "'"))
    return "".join(found)


def matters(word: str) -> bool:
    w = norm(word)
    if not w:
        return False
    if w in NEGATIONS:
        return True
    return w not in FUNCTION_WORDS


@dataclass(frozen=True)
class Doubt:
    """The word Red isn't sure of, in the sentence as heard, and what else it may have been."""
    text: str           # the whole sentence Red would act on
    word: str           # the unsure word (or words) as heard ("date")
    probability: float
    alternative: str = ""   # the beam's other reading of it ("tell")

    def question(self) -> str:
        if self.alternative:
            return f"Did you say “{self.word}”, or “{self.alternative}”?"
        return f"Did you say “{self.word}”?"


# Spellings that say the same thing: a hypothesis that differs only in these is no competitor.
_SAME = {"wanna": "want to", "gonna": "going to", "gotta": "got to", "kinda": "kind of", "gimme": "give me",
         "lemme": "let me", "ok": "okay", "i'll": "i will", "you'll": "you will", "it's": "it is",
         "that's": "that is", "what's": "what is", "i'm": "i am", "you're": "you are", "don't": "do not",
         "can't": "cannot", "won't": "will not", "isn't": "is not", "doesn't": "does not", "didn't": "did not"}
_FILLERS = frozenset("um uh er erm hmm mm ah oh".split())
_NEGATION_CANON = frozenset("not no never nothing nobody cannot".split())
_NUMBERS = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
            "sixteen seventeen eighteen nineteen twenty").split()


def canon(text: str) -> list[tuple[str, str]]:
    """(canonical word, the word as normalised by norm()) for each word: case, punctuation, digits,
    contractions and fillers evened out, so "Open Chrome, No Wait" and "open chrome no wait." match."""
    out: list[tuple[str, str]] = []
    for raw in text.replace("-", " ").split():
        w = norm(raw)
        if not w or w in _FILLERS:
            continue
        if w.isdigit() and int(w) < len(_NUMBERS):
            out.append((_NUMBERS[int(w)], w))
            continue
        for part in _SAME.get(w, w).split():
            out.append((part, w))
    return out


# How far below the heard reading another hypothesis may score and still count, in log-probability of
# the whole sentence: 1.4 means the other reading is at least a quarter as likely (exp(-1.4) = 0.25).
# Set from scripts/hearing_confidence.py (A2e).
MARGIN = 1.4


def _spelling(a: str, b: str) -> bool:
    """"Arijit" and "Arajit": the same word written two ways, not two meanings."""
    return difflib.SequenceMatcher(a=a, b=b).ratio() >= 0.8


def doubt(heard, text: str | None = None, *, names: frozenset[str] | set[str] = frozenset(),
          below: float | None = UNSURE_BELOW, margin: float = MARGIN, max_words: int = MAX_WORDS) -> Doubt | None:
    """Ask about a word only when both say so: Whisper gave it a low probability (`below`), and one of
    the beam's other hypotheses, scoring within `margin`, has a different word in its place. A low
    word alone is too often a capital letter, a "5" for "five" or the word after a dropped "uh".

    `heard` is a red.stt.Heard; `text` the sentence Red will act on (cleaned up, "Hey Red" taken off):
    an unsure word no longer in it isn't asked about. `names` (the companions', the user's vocabulary)
    are never asked about: Whisper was told to expect them, which lowers their probability."""
    text = heard.text if text is None else text
    words = [w for w in getattr(heard, "words", ()) or () if norm(w.text)]
    others = getattr(heard, "others", ()) or ()
    score = getattr(heard, "score", None)
    if not others or score is None or len(text.split()) > max_words:
        return None
    if below is not None and not words:
        return None
    skip = WAKE_WORDS | {norm(n) for n in names}
    in_text = {norm(t) for t in text.split()}
    # Unsure words: those that matter, and (for a "not" more or less) any word, since "I do want it"
    # and "I don't want it" differ in a word that alone doesn't matter. Without word probabilities
    # (below=None) every word may be, and the hypotheses' scores alone decide.
    if below is None:
        unsure_any = {w: 1.0 for w in in_text if w and w not in skip}
    else:
        unsure_any = {norm(w.text): w.probability for w in words
                      if w.probability < below and norm(w.text) not in skip and norm(w.text) in in_text}
    low = {w: p for w, p in unsure_any.items() if matters(w)}
    if not unsure_any:
        return None
    best = canon(heard.text)
    for other, other_score in others:
        if other_score < score - margin:
            continue
        share = 1.0 / (1.0 + math.exp(other_score - score))     # the heard reading's share of the two
        alt = canon(other)
        ops = difflib.SequenceMatcher(a=[c for c, _ in best], b=[c for c, _ in alt], autojunk=False).get_opcodes()
        for op, a0, a1, b0, b1 in ops:
            if op == "equal":
                continue
            flips = any(c in _NEGATION_CANON for c, _ in best[a0:a1] + alt[b0:b1])
            if op != "replace" and not flips:
                continue
            if op == "insert" or (op == "delete" and a0 > 0):
                # A "not" more or less: ask about the word it hangs on ("do" / "don't").
                a0, b0 = max(0, a0 - 1), max(0, b0 - 1)
                a1 = max(a1, a0 + 1)
            heard_part = [best[k][1] for k in range(a0, a1)]
            pool = unsure_any if flips else low
            doubtful = [w for w in heard_part if w in pool]
            if not doubtful:
                continue
            said = " ".join(dict.fromkeys(heard_part))
            instead = " ".join(dict.fromkeys(alt[k][1] for k in range(b0, b1)))
            if not instead or instead == said or (not flips and _spelling(said, instead)):
                continue
            return Doubt(text, said, min(min(pool[w] for w in doubtful), share), instead)
    return None


_YES = re.compile(r"^(yes|yeah|yep|yup|right|correct|exactly|that's right|that's it|i did|uh-huh|sure)\b")
_NO = re.compile(r"^(no|nope|nah|not quite|wrong)\b[\s,.!]*")
_I_SAID = re.compile(r"^(i said|i meant|i mean|it's|it was|i say)\b[\s,]*")


def replace_word(text: str, word: str, new: str) -> str:
    """The sentence with the first `word` (one word or several) swapped for `new`, punctuation kept."""
    parts = [re.escape(p) for p in word.strip(" ,.!?;:\"").split()]
    pattern = re.compile(r"(?<![\w'])" + r"[\s,]+".join(parts) + r"(?![\w'])", re.IGNORECASE)
    return pattern.sub(lambda _m: new, text, count=1)


def settle(d: Doubt, answer: str) -> tuple[str, str | None]:
    """What to do with the answer to "Did you say ...?":
    ("yes", sentence) keep it; ("fixed", sentence) the right word put in, or the sentence said again;
    ("again", None) a plain no: ask them to say it once more; ("drop", None) nothing usable."""
    a = " ".join((answer or "").strip().split())
    low = a.lower().replace("’", "'")
    if not low:
        return "drop", None
    if _YES.match(low):
        return "yes", d.text
    rest = low
    m = _NO.match(rest)
    said_no = bool(m)
    if m:
        rest = rest[m.end():]
    m = _I_SAID.match(rest)
    if m:
        rest = rest[m.end():]
    rest = rest.strip(" ,.!?")
    if not rest:
        return ("again", None) if said_no else ("drop", None)
    said = [norm(w) for w in rest.split()]
    if d.alternative and said == [norm(w) for w in d.alternative.split()]:
        return "fixed", replace_word(d.text, d.word, d.alternative)       # "tell", "no, tell"
    if not said_no and said == [norm(w) for w in d.word.split()]:
        return "yes", d.text                                              # "date"
    if len(said) == 1:
        return "fixed", replace_word(d.text, d.word, rest)                # "no, sell": another word
    # Longer: the whole sentence said again (the answer's own words, as heard).
    return "fixed", a[len(a) - len(rest):] if a.lower().endswith(rest) else rest


def keep_label(path: Path, heard: str, meant: str, word: str, probability: float) -> None:
    """One training label for the ears (plan.md 4b step 1): text only, never the audio. This PC only."""
    if heard == meant:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M:%S"), "heard": heard, "meant": meant,
                                "word": word, "p": round(probability, 3)}) + "\n")
    except OSError:
        pass
