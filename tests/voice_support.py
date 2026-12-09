"""Shared by the voice-loop tests: the fake ears, mouth and listener, `world` and `make_app`."""

import contextlib
import json
import pytest
from datetime import datetime
from fakes import FakeAsk, FakeRunner, FakeStartfile

from red import __main__ as cli
from red.allowlist import Allowlist
from red.config import load_settings
from red.router import Router
from red.tools.base import Tool, ToolRegistry
from red.tools.system import CancelShutdown, OpenFolder, Shutdown


NOW = datetime(2026, 11, 8, 21, 40)


class Audio:
    def __init__(self, size):
        self.size = size


class FakeTranscriber:
    device, compute_type = "cpu", "int8"

    def __init__(self, *texts, error=None):
        self.texts, self.error, self.loaded = list(texts), error, False
        self.contexts: list = []          # what Milo had just said, per transcription (red/stt.py)

    def transcribe(self, audio, context=None):
        self.contexts.append(context)
        if self.error:
            raise self.error
        return self.texts.pop(0)

    def load(self):
        self.loaded = True


class FakeSpeaker:
    def __init__(self):
        self.said, self.stopped = [], False

    def say(self, text, block=True):
        self.said.append(text)

    def load(self):
        pass

    def stop(self):
        self.stopped = True


class FakeListener:
    instances = []

    def __init__(self, on_trigger, hotkey, wakeword=None, *, model_dir=None, threshold=0.5,
                 fail_wakeword=False, **kwargs):
        self.kwargs = kwargs
        if wakeword and fail_wakeword:
            raise ValueError(f"Unknown wake word {wakeword!r}")
        self.on_trigger, self.hotkey, self.wakeword = on_trigger, hotkey, wakeword
        self.model_dir, self.threshold = model_dir, threshold
        self.started = self.stopped = False
        FakeListener.instances.append(self)

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    @contextlib.contextmanager
    def paused_while(self):
        self.pauses = getattr(self, "pauses", 0) + 1
        yield

    def allow_interrupt(self, on):
        self.interrupt_calls = getattr(self, "interrupt_calls", []) + [on]


class FakeOverlay:
    def __init__(self):
        self.states = []

    def set_state(self, state, text=""):
        self.states.append((state, text))

    @property
    def names(self):
        return [s for s, _ in self.states]


class ScriptedLLM:
    def __init__(self, replies):
        self.replies = replies

    def complete_json(self, system, user, schema):
        reply = self.replies[user.rsplit("\nCommand: ", 1)[-1]]   # without the conversation
        if isinstance(reply, Exception):
            raise reply
        return json.dumps(reply)


class FakeRepos(Tool):
    name = "check_repos"
    description = "Check repos"
    args_schema = {"type": "object", "properties": {}, "additionalProperties": False}
    last_details = ""

    def run(self):
        self.last_details = "red: 2 unpushed commits\nnotes: clean"
        return "1 of 2 repos needs attention."


class FakeStopMusic(Tool):
    name = "stop_music"
    description = "Stop music"
    args_schema = {"type": "object", "properties": {}, "additionalProperties": False}

    def run(self):
        return "Stopped the music."


COMMANDS = {
    "Open my downloads.": {"tool": "open_folder", "args": {"folder": "Downloads"}},
    "Shut down in 2 hours.": {"tool": "shutdown", "args": {"minutes": 120}},
    "Check my repos.": {"tool": "check_repos", "args": {}},
    "Stop the music.": {"tool": "stop_music", "args": {}},
    "Banana.": {"tool": "none", "args": {"reply": "What should I do?"}},
}


@pytest.fixture
def world(tmp_path, monkeypatch):
    for name in ("RED_HOTKEY", "RED_WAKEWORD", "RED_WAKEWORD_THRESHOLD", "RED_WHISPER_DEVICE",
                 "RED_WHISPER_MODEL", "RED_PIPER_VOICE", "RED_MIC_DEVICE",
                 "RED_LLM_URL", "RED_LLM_BACKEND", "RED_LLM_GPU", "RED_LLM_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("RED_FOLLOW_UP_SECONDS", "0")   # one exchange per trigger, unless a test asks
    # These tests are about routing: every sentence goes to the router, as before red/gate.py.
    monkeypatch.setenv("RED_CHAT_FIRST", "off")
    FakeListener.instances = []
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    runner, start = FakeRunner(codes={"/a": 1116}), FakeStartfile()
    registry = ToolRegistry([
        OpenFolder(allowlist=Allowlist(), startfile=start, known=lambda: {"downloads": downloads}),
        Shutdown(runner=runner, now=lambda: NOW), CancelShutdown(runner=runner),
        FakeRepos(), FakeStopMusic()])
    return {"settings": load_settings(tmp_path), "registry": registry, "runner": runner,
            "start": start, "llm": ScriptedLLM(COMMANDS), "home": tmp_path}


def make_app(world, *texts, answers=("no",), audio_size=16000, ask_error=None, typed=None,
             transcriber=None, fail_wakeword=False, settings=None,
             attach=lambda on_due: None):
    speaker = FakeSpeaker()
    spoken = FakeAsk(*answers)
    asked = []

    def make_ask(spk, trn):
        assert spk is speaker
        def ask(q, t):
            asked.append(q)
            if ask_error:
                raise ask_error
            return spoken(q, t)
        return ask

    voice = cli.Voice(
        transcriber=transcriber or FakeTranscriber(*texts),
        speaker=speaker,
        record=lambda **kw: Audio(audio_size),
        chime=lambda: None,
        listener_factory=lambda *a, **k: FakeListener(*a, fail_wakeword=fail_wakeword, **k),
        make_ask=make_ask,
    )
    overlay = FakeOverlay()
    out = []
    app = cli.VoiceApp(settings or world["settings"], Router(world["registry"], world["llm"]),
                       world["registry"], voice, overlay, typed_fallback=typed or FakeAsk(),
                       log_path=world["home"] / "commands.jsonl",
                       out=out.append, attach=attach)
    return app, speaker, overlay, asked, out


def log_lines(world):
    path = world["home"] / "commands.jsonl"
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()]


class GpuEars(FakeTranscriber):
    """A Whisper on the GPU (large-v3-turbo): it can give its VRAM back."""

    def __init__(self, *texts):
        super().__init__(*texts)
        self.loaded, self.unloads, self.loads = True, 0, 0
        self.device = "cuda"

    @property
    def on_gpu(self):
        return self.loaded and self.device == "cuda"

    def unload(self):
        self.unloads += 1
        self.loaded = False
        return True

    def load(self):
        self.loads += 1
        self.loaded = True


class WakeListener(FakeListener):
    """A listener whose last "Hey Milo" came with words after it, in one breath."""

    def __init__(self, audio):
        super().__init__(None, None, "hey_red")
        self.wake_audio = audio
        self.wake_personal = frozenset()

    def take_wake_audio(self):
        audio, self.wake_audio = self.wake_audio, None
        return audio


# --- follow-up conversation ----------------------------------------------------

class SilentThenWords:
    """record(): speech for the first n calls, then silence (an empty array)."""

    def __init__(self, speech_calls):
        self.speech_calls = speech_calls
        self.calls = []

    def __call__(self, **kw):
        self.calls.append(kw)
        return Audio(16000 if len(self.calls) <= self.speech_calls else 0)

    @property
    def timeouts(self):
        """The calls without the per-turn pause machinery VoiceApp always passes (the check, the
        A2g unfinished wait and pause learning, the stats and stop event)."""
        return [{k: v for k, v in kw.items()
                 if k not in ("is_complete", "stats", "stop_event", "silence_seconds", "on_pause")}
                for kw in self.calls]


def follow_app(world, monkeypatch, *texts, speech_calls=None, **kw):
    monkeypatch.setenv("RED_FOLLOW_UP_SECONDS", "7")
    app, speaker, overlay, asked, out = make_app(world, *texts,
                                                 settings=load_settings(world["home"]), **kw)
    record = SilentThenWords(speech_calls if speech_calls is not None else len(texts))
    app.voice.record = record
    return app, speaker, overlay, record, out


class Broken(Tool):
    name = "open_app"
    description = "Open an app"
    args_schema = {"type": "object", "properties": {"app": {"type": "string"}}, "additionalProperties": False}

    def run(self, app):
        from red.tools.base import ToolError
        raise ToolError(f"I couldn't find an app called {app}.")


class Launcher(Tool):
    """Starts something at once and leaves the slow part (bringing it to the front) for later."""
    name = "open_app"
    description = "Open an app"
    args_schema = {"type": "object", "properties": {"app": {"type": "string"}}, "additionalProperties": False}

    def __init__(self, events):
        self.events = events

    def run(self, app):
        self.events.append("launched")
        self.finish_later(lambda: self.events.append("brought to the front"))
        return f"Opening {app}."


# --- the quick end of speech ------------------------------------------------------

class CountingTranscriber(FakeTranscriber):
    def __init__(self, *texts):
        super().__init__(*texts)
        self.calls = 0

    def transcribe(self, audio, context=None):
        self.calls += 1
        return super().transcribe(audio, context)


# --- after an answer, ask if they want more (docs/archive/plan-v1.md task 2a) -------------------------

class FakeAnswer(Tool):
    """Stands in for answer: says a fact (or a question back, or fails)."""
    name = "answer"
    description = "Answer a question"
    args_schema = {"type": "object", "properties": {"question": {"type": "string"}},
                   "additionalProperties": False}

    def __init__(self, reply="Mount Everest is 8,849 metres tall."):
        self.reply = reply

    def run(self, question):
        if self.reply is None:
            from red.tools.base import ToolError
            raise ToolError("I couldn't find that.")
        return self.reply


def answer_world(world, reply="Mount Everest is 8,849 metres tall."):
    world["registry"].add(FakeAnswer(reply))
    for said in ("How tall is Everest?", "And K2?", "What about Kangchenjunga?"):
        world["llm"].replies[said] = {"tool": "answer", "args": {"question": said}}


# --- speak while the model writes; "Hey Milo" cuts in (docs/archive/plan-v1.md task 6) -----------------

class StreamingLLM:
    """Writes {"answer": "..."} a few characters at a time, and can wait for Milo to speak."""

    def __init__(self, answer, wait_for=None, events=None):
        self.raw = json.dumps({"answer": answer})
        self.wait_for, self.events = wait_for, events if events is not None else []
        self.waited_ok = None

    def complete_json(self, system, user, schema, **kw):
        return self.raw

    def stream_json(self, system, user, schema, **kw):
        for i in range(0, len(self.raw), 5):
            piece = self.raw[i:i + 5]
            self.events.append(f"wrote {piece}")
            if self.wait_for is not None and "Second" in self.raw[:i + 5] and self.waited_ok is None:
                # Don't write the rest until the first sentence has been said.
                self.waited_ok = self.wait_for.wait(3)
            yield piece


class EventSpeaker(FakeSpeaker):
    def __init__(self, events, on_say=None):
        super().__init__()
        self.events, self.on_say = events, on_say

    def say(self, text, block=True):
        self.events.append(f"said {text}")
        super().say(text, block)
        if self.on_say:
            self.on_say(text)


def streaming_app(world, monkeypatch, llm, *texts, on_say=None):
    from red.tools.assistant import Answer
    world["registry"].add(Answer(llm))
    world["llm"].replies["Tell me about Everest."] = {"tool": "answer",
                                                       "args": {"question": "Tell me about Everest."}}
    app, speaker, overlay, record, out = follow_app(world, monkeypatch, "Tell me about Everest.", *texts)
    events = llm.events
    app.voice.speaker = EventSpeaker(events, on_say)
    return app, app.voice.speaker, overlay, record


ANSWER = "First sentence here. Second sentence here. Third one."


# --- answer at once: plain talk skips the router (red/gate.py) ---------------------------

class TalkLLM:
    """Routes like ScriptedLLM, and answers chat; records which prompt each call used."""

    def __init__(self):
        self.calls = []

    def complete_json(self, system, user, schema, **kw):
        kind = "route" if system.startswith("You are the intent router") else "chat"
        if kw.get("max_tokens") == 1:
            kind = "prime"                                # read ahead when Milo wakes
        self.calls.append(kind)
        if kind == "route":
            return json.dumps(COMMANDS.get(user.rsplit("\nCommand: ", 1)[-1],
                                           {"tool": "none", "args": {"reply": "Hm?"}}))
        return json.dumps({"reply": "Rude. What did I do?"})


# --- ask when unsure (red/unsure.py, docs/archive/plan-v1.md 4b step 6) ------------------------------------------

class HearingTranscriber(FakeTranscriber):
    """A transcriber with hear(): each text may be a red.unsure.Heard with word probabilities."""

    def hear(self, audio, context=None):
        from red.unsure import Heard
        self.contexts.append(context)
        item = self.texts.pop(0)
        return item if isinstance(item, Heard) else Heard(item)

    def transcribe(self, audio, context=None):
        return self.hear(audio, context).text

    def hotwords_text(self):
        return "Aryan, Milo, Remy, Asha"


def misheard_uploads():
    from red.unsure import Heard, Word
    words = tuple(Word(w, 0.2 if w == "uploads." else 0.95) for w in ("Open", "my", "uploads."))
    return Heard("Open my uploads.", words, -0.4, -0.3, (("Open my downloads.", -0.35),))
