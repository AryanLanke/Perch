"""The A2f checks: stock lines, copied prompt words, invented references, lectures, short remarks."""

from red import replyfit as fit
from red.sim import rules
from red.sim.harness import Turn

ASHA_EXAMPLE = 'B: Hmm, "Kun Faya Kun". It feels like someone opening a window. What\'s a song that sounds like home to you?'


def test_the_nights_comfort_line_is_stock():
    assert fit.STOCK.search("But if you ever wanted to, I'm here when you're ready.")
    assert fit.STOCK.search("I'm here for you.")
    assert fit.STOCK.search("I'm all ears.")
    assert not fit.STOCK.search("I'm here. What's up?")
    assert not fit.STOCK.search("Ready when you are, it's a big exam.")


def test_six_words_in_a_row_from_the_prompt_is_a_copy():
    reply = "I'd put on 'Kun Faya Kun'. It feels like someone opening a window. What kind of mood?"
    assert fit.copied(reply, ASHA_EXAMPLE) == "kun faya kun it feels like someone opening a window"
    assert fit.copied("It feels like a window to me.", ASHA_EXAMPLE) == ""      # 4 words: not a copy
    assert fit.copied("", ASHA_EXAMPLE) == ""


def test_copies_ignore_case_quotes_and_punctuation():
    assert fit.copied("KUN, faya — kun! It feels like", ASHA_EXAMPLE) == "kun faya kun it feels like"


def test_a_thing_they_never_said_is_an_invented_reference():
    said = ["What Whisper model are you using?"]
    reply = "But the vibe is definitely quiet and thoughtful, like that Ghibli soundtrack you mentioned."
    assert fit.invented_reference(reply, said) == "ghibli soundtrack"
    assert fit.invented_reference("You mentioned Ghibli earlier, so here's one.", said) == "ghibli earlier"


def test_a_thing_they_did_say_is_fine():
    said = ["I love the Ghibli soundtracks", "what should I listen to?"]
    assert fit.invented_reference("Like that Ghibli soundtrack you mentioned.", said) == ""
    assert fit.invented_reference("Like you said, it's late.", said) == ""          # nothing to check
    assert fit.invented_reference("You told me about soundtracks.", said) == ""     # same stem


def test_telling_them_what_they_really_need_is_a_lecture():
    reply = ("You don't need a song recommendation or a list of things to do today; you need someone "
             "to hear the quiet part.")
    assert fit.lecture(reply)
    assert fit.lecture("What you really need is sleep.")
    assert not fit.lecture("You need a break? Fair.")


def test_short_remarks():
    assert fit.short_remark("I don't wanna tell you")
    assert fit.short_remark("What's up?")
    assert fit.short_remark("I'm feeling lonely right now")
    assert not fit.short_remark("Tell me a story")                    # asks for something long
    assert not fit.short_remark("Explain recursion")
    assert not fit.short_remark("I had such a long day at work and my boss yelled at me")
    assert not fit.short_remark("")


def test_sentence_count():
    assert fit.sentence_count("That's okay. Some things are heavy. I'm here when you're ready.") == 3
    assert fit.sentence_count("Fair") == 1
    assert fit.sentence_count("") == 0
    assert fit.sentence_count("Wait, really? I'm so happy for you!") == 2


def test_the_grader_reports_each_one():
    turn = Turn(meant="x", heard="x", companion="asha",
                reply="Like that Ghibli soundtrack you mentioned. It feels like someone opening a window.")
    codes = {f.code for f in rules.grade(turn, {"chat": True}, prompt=ASHA_EXAMPLE,
                                         history=[("you", "What Whisper model are you using?")])}
    assert {"parroted", "invented_reference"} <= codes          # main's names for the copy and the invented one
    turn.reply = "That's fine. Some things are heavy. I'm here when you're ready."
    codes = [f.code for f in rules.grade(turn, {"chat": True, "short": True})]
    assert "stock" in codes and "too_long_for_remark" in codes     # main's name for a long reply to a short remark


class _Stream:
    def __init__(self, text):
        self.text = text

    def stream_json(self, system, user, schema, **kw):
        import json
        raw = json.dumps({"reply": self.text})
        for i in range(0, len(raw), 7):
            yield raw[i:i + 7]


class _Rec:
    cancelled = False

    def __init__(self):
        self.spoken = []

    def say(self, text):
        self.spoken.append(text)


def _spoken(reply: str, said: str) -> list[str]:
    from red import speech
    from red.chat import Chat
    chat = Chat(_Stream(reply), chattiness=lambda: "chatty")
    rec = _Rec()
    with speech.speaking_to(rec):
        chat.reply(said)
    return rec.spoken


def test_red_never_says_the_lines_that_dont_fit():
    assert _spoken("That's fine. I'm here when you're ready.", "I don't wanna tell you") == ["That's fine."]
    assert _spoken("Never. Like that Ghibli soundtrack you mentioned.", "What model are you using?") == ["Never."]
    assert _spoken("That hurts. You don't need a song, you need a hug.", "I'm lonely") == ["That hurts."]


def test_a_reference_to_what_they_did_say_is_kept():
    said = "I keep thinking about that Ghibli soundtrack"
    assert _spoken("The Ghibli soundtrack you mentioned is perfect for that.", said) == [
        "The Ghibli soundtrack you mentioned is perfect for that."]


def test_without_a_prompt_or_lines_the_new_checks_stay_quiet():
    turn = Turn(meant="x", heard="x", companion="red", reply="Like that Ghibli soundtrack you mentioned.")
    assert not {f.code for f in rules.grade(turn, {"chat": True})} & {"copied_prompt", "invented_reference"}
