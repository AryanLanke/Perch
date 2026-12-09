"""Ask when unsure (red/unsure.py, red/stt.py Transcriber.hear): never silently wrong (docs/archive/plan-v1.md 4b step 6)."""

import json
from types import SimpleNamespace

import numpy as np

from red import unsure
from red.unsure import Doubt, Heard, Word, canon, doubt, keep_label, replace_word, settle


def heard(text, probs, others=(), score=-0.2):
    """A Heard with one probability per word of `text` (a dict word -> p, others 0.95)."""
    words = tuple(Word(w, probs.get(w.strip(",.?!"), 0.95)) for w in text.split())
    return Heard(text, words, -0.3, score, tuple(others))


# --- when to ask ---------------------------------------------------------------------------------

def test_the_night_of_the_15th_asks_tell_or_date():
    h = heard("I don't wanna date you.", {"date": 0.31}, [("I don't wanna tell you.", -0.26)])
    d = doubt(h)                                            # the scores alone: tell is e^-0.06 as likely
    assert (d.text, d.word, d.alternative) == ("I don't wanna date you.", "date", "tell")
    assert round(d.probability, 2) == 0.51                  # the heard reading's share of the two
    assert doubt(h, below=0.4) == Doubt("I don't wanna date you.", "date", 0.31, "tell")
    assert d.question() == "Did you say “date”, or “tell”?"


def test_a_low_word_with_no_other_reading_is_not_asked_about():
    # "Can you set a timer": "set" was 0.14 only because Whisper weighed writing the "uh" first.
    assert doubt(heard("Can you set a timer for 5 minutes?", {"set": 0.14},
                       [("Can you set a timer for five minutes?", -0.25)])) is None
    assert doubt(heard("Can you set a timer for 5 minutes?", {"set": 0.14})) is None


def test_case_punctuation_digits_contractions_and_fillers_are_no_competitor():
    for best, other, low in [
        ("Hey Milo, Open YouTube", "Hey Milo, open YouTube.", {"Open": 0.36}),
        ("Open Chrome, No Wait, Open Edge", "Open Chrome, no wait, open Edge.", {"No": 0.19}),
        ("I just wanna know what time it is.", "I just want to know what time it is.", {"wanna": 0.14}),
        ("Set a timer for 5 minutes", "Set a timer for five minutes.", {"5": 0.3}),
        ("Open the Downloads folder.", "Uh, open the downloads folder.", {"Downloads": 0.3}),
    ]:
        assert doubt(heard(best, low, [(other, -0.21)])) is None, best


def test_with_word_probabilities_a_word_heard_sure_is_not_asked_about():
    h = heard("I don't wanna date you.", {"date": 0.9}, [("I don't wanna tell you.", -0.25)])
    assert doubt(h, below=0.4) is None and doubt(h) is not None


def test_one_name_spelled_two_ways_is_no_question_but_a_name_red_expects_is():
    h = Heard("What's the weather like in Puna today?", (), None, -2.0, (("What's the weather like in Pune today?", -2.1),))
    assert doubt(h) is None
    h = Heard("Open OpenChrome", (), None, -2.0, (("Open open chrome", -2.1),))
    assert doubt(h) is None
    h = Heard("Switch to Remind.", (), None, -2.0, (("Switch to Remy.", -2.3),))
    assert doubt(h, names={"Remy"}).alternative == "remy"


def test_another_reading_far_below_doesnt_count():
    h = heard("I don't wanna date you.", {"date": 0.31}, [("I don't wanna tell you.", -3.2)], score=-1.2)
    assert doubt(h) is None                                  # e^-2: an eighth as likely
    assert doubt(h, margin=2.5) is not None


def test_without_word_probabilities_the_scores_alone_decide():
    h = Heard("I don't wanna date you.", (), None, -1.2, (("I don't wanna tell you.", -1.5),))
    d = doubt(h, below=None)
    assert d is not None and (d.word, d.alternative) == ("date", "tell")
    assert round(d.probability, 2) == 0.57                 # the heard reading's share: 1 / (1 + e^-0.3)
    assert doubt(Heard("Open Chrome.", (), None, -1.0, (("Open chrome", -1.1),)), below=None) is None


def test_names_whisper_was_told_to_expect_and_wake_words_are_never_asked_about():
    h = heard("Hey Remy, what's up?", {"Remy,": 0.07}, [("Hey Ramai, what's up?", -0.28)])
    assert doubt(h, names={"Remy", "Asha"}) is None
    h = heard("Hey Milo, open YouTube", {"Milo,": 0.15}, [("Hey Rid, open YouTube", -0.21)])
    assert doubt(h) is None


def test_two_spellings_of_one_name_are_not_a_question():
    h = heard("Play something by Arijit Singh", {"Arijit": 0.2}, [("Play something by Arajit Singh", -0.25)])
    assert doubt(h) is None


def test_long_sentences_and_words_no_longer_in_the_sentence_are_not_asked_about():
    long = "So I was thinking that maybe later today we could go and find a date for the meeting"
    assert doubt(heard(long, {"date": 0.2}, [(long.replace("date", "time"), -0.21)])) is None
    h = heard("Hey Milo, date you", {"date": 0.2}, [("Hey Milo, tell you", -0.21)])
    assert doubt(h, text="open YouTube") is None
    assert doubt(h, text="date you").word == "date"


def test_without_hypotheses_or_words_there_is_no_question():
    assert doubt(Heard("I don't wanna date you.")) is None
    assert doubt(Heard("x", (Word("x", 0.1),), None, None, ())) is None


def test_negations_always_matter():
    assert unsure.matters("don't") and unsure.matters("not") and not unsure.matters("the")
    h = heard("I do want it.", {"do": 0.2}, [("I don't want it.", -0.22)])
    d = doubt(h)
    assert d is not None and d.alternative == "don't"


def test_canon_evens_out_spellings():
    assert [c for c, _ in canon("Um, I'll set 5, OK?")] == ["i", "will", "set", "five", "okay"]


# --- the answer ----------------------------------------------------------------------------------

D = Doubt("I don't wanna date you.", "date", 0.31, "tell")


def test_answers_settle_it():
    assert settle(D, "Tell.") == ("fixed", "I don't wanna tell you.")
    assert settle(D, "No, tell") == ("fixed", "I don't wanna tell you.")
    assert settle(D, "I said tell") == ("fixed", "I don't wanna tell you.")
    assert settle(D, "Yes.") == ("yes", "I don't wanna date you.")
    assert settle(D, "date") == ("yes", "I don't wanna date you.")
    assert settle(D, "No, sell.") == ("fixed", "I don't wanna sell you.")
    assert settle(D, "No.") == ("again", None)
    assert settle(D, "I don't want to tell you") == ("fixed", "I don't want to tell you")
    assert settle(D, "") == ("drop", None)


def test_replace_word_keeps_case_and_punctuation_around_it():
    assert replace_word("Open Chrome, then mail.", "chrome", "Edge") == "Open Edge, then mail."
    assert replace_word("Open the down loads folder", "down loads", "Downloads") == "Open the Downloads folder"


def test_a_settled_question_is_kept_as_a_label_text_only(tmp_path):
    path = tmp_path / "logs" / "heard-fixes.jsonl"
    keep_label(path, "I don't wanna date you.", "I don't wanna tell you.", "date", 0.3123)
    keep_label(path, "same", "same", "x", 0.1)                  # heard right: nothing to learn
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 1 and rows[0]["meant"] == "I don't wanna tell you." and rows[0]["p"] == 0.312


# --- Transcriber.hear: the words' probabilities and the beam's other hypotheses -------------------

class FakeTokenizer:
    def decode(self, ids, skip_special_tokens=True):
        return " " + " ".join(SENTENCES[i] for i in ids)


SENTENCES = {0: "I don't wanna date you.", 1: "I don't wanna tell you.", 2: "I do not wanna date you."}


class FakeCt2:
    def __init__(self):
        self.calls = []

    def generate(self, features, prompts, **kw):
        self.calls.append(kw)
        n = kw.get("num_hypotheses", 1)
        return [SimpleNamespace(sequences_ids=[[0], [1], [2]][:n], scores=[-0.2, -0.26, -0.4][:n])]


class BeamWhisper:
    """faster-whisper's WhisperModel with a CTranslate2 model inside: transcribe() calls generate()."""

    def __init__(self, *a):
        self.model = FakeCt2()
        self.hf_tokenizer = FakeTokenizer()
        self.kwargs = []

    def transcribe(self, audio, **kw):
        self.kwargs.append(kw)

        def segments():
            for window in range(3):                     # with word_timestamps it would go on decoding
                if audio.size > 1:
                    self.model.generate(None, [[1]], beam_size=kw.get("beam_size", 1))
                words = [SimpleNamespace(word=f" {w}", probability=0.31 if w == "date" else 0.95)
                         for w in ("I", "don't", "wanna", "date", "you.")]
                text = " I don't wanna date you." if window == 0 else " Thank you."
                yield SimpleNamespace(text=text, words=words if kw.get("word_timestamps") else None,
                                      avg_logprob=-0.3)

        return segments(), SimpleNamespace(language="en")


def make_transcriber(tmp_path, model_cls=BeamWhisper):
    from red.stt import Transcriber
    t = Transcriber(tmp_path, "small.en", "cpu", beam_size=5, fit_window=False, model_factory=model_cls)
    t.download = lambda **kw: tmp_path
    return t


def test_hear_gives_the_other_hypotheses_and_on_request_the_words_probabilities(tmp_path):
    t = make_transcriber(tmp_path)
    h = t.hear(np.zeros(16000, np.float32))                  # the default: hypotheses only (free)
    assert h.text == "I don't wanna date you." and h.words == ()
    assert "word_timestamps" not in t._model.kwargs[-1]
    assert t._model.model.calls[-1]["num_hypotheses"] == 5
    h = t.hear(np.zeros(16000, np.float32), words=True)
    assert h.text == "I don't wanna date you."               # the first window only: no "Thank you."
    assert [w.text for w in h.words] == ["I", "don't", "wanna", "date", "you."]
    assert h.score == -0.2 and h.others == (("I don't wanna tell you.", -0.26), ("I do not wanna date you.", -0.4))
    assert t._model.kwargs[-1]["word_timestamps"] is True
    assert t._model.model.calls[-1]["num_hypotheses"] == 5
    assert doubt(h).alternative == "tell"


def test_transcribe_is_unchanged_one_hypothesis_no_word_timestamps(tmp_path):
    t = make_transcriber(tmp_path)
    assert t.transcribe(np.zeros(16000, np.float32)) == "I don't wanna date you. Thank you. Thank you."
    assert "word_timestamps" not in t._model.kwargs[-1]
    assert "num_hypotheses" not in t._model.model.calls[-1]


def test_hear_on_a_long_clip_gives_no_word_probabilities(tmp_path):
    t = make_transcriber(tmp_path)
    h = t.hear(np.zeros(31 * 16000, np.float32))
    assert h.words == () and h.others == ()
    assert "word_timestamps" not in t._model.kwargs[-1]


def test_hear_on_a_model_without_a_beam_inside_still_works(tmp_path):
    from voice_fakes import FakeWhisper
    t = make_transcriber(tmp_path, model_cls=lambda *a: FakeWhisper(*a, text=" Open downloads. "))
    h = t.hear(np.zeros(16000, np.float32))
    assert h.text == "Open downloads." and h.others == () and doubt(h) is None


def test_a_not_more_or_less_is_asked_about_either_way():
    h = heard("I don't want it.", {"don't": 0.3}, [("I do want it.", -0.25)])
    d = doubt(h)
    assert d is not None and (d.word, d.alternative) == ("don't", "do")
    assert settle(d, "do") == ("fixed", "I do want it.")
