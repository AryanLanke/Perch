"""A2h step 2: Whisper and the voice load side by side, while Ollama starts. Fakes only."""

import threading
import time

import pytest

from red.__main__ import SpeechLoad


class Part:
    def __init__(self, seconds=0.2, error=None, gate=None):
        self.seconds, self.error, self.gate, self.loaded = seconds, error, gate, False

    def load(self):
        if self.gate is not None:
            self.gate.wait(2.0)
        time.sleep(self.seconds)
        if self.error:
            raise self.error
        self.loaded = True


class FakeVoice:
    def __init__(self, transcriber, speaker):
        self.transcriber, self.speaker = transcriber, speaker


def test_whisper_and_the_voice_load_at_the_same_time():
    voice = FakeVoice(Part(0.3), Part(0.3))
    start = time.perf_counter()
    load = SpeechLoad(None, load=lambda s: voice).start()
    assert load.result() is voice
    took = time.perf_counter() - start
    assert took < 0.5                                # side by side: ~0.3 s, not 0.6 s
    assert voice.transcriber.loaded and voice.speaker.loaded
    assert set(load.times) == {"whisper", "voice"}


def test_it_runs_while_the_caller_does_something_else():
    gate = threading.Event()
    voice = FakeVoice(Part(0.0, gate=gate), Part(0.0))
    load = SpeechLoad(None, load=lambda s: voice).start()
    assert load.voice is None                        # still waiting: the caller (connect()) runs meanwhile
    gate.set()
    assert load.result() is voice


def test_a_missing_package_is_raised_to_the_caller():
    def missing(settings):
        raise ImportError("No module named 'faster_whisper'")
    with pytest.raises(ImportError):
        SpeechLoad(None, load=missing).start().result()


def test_a_broken_model_is_raised_after_both_tried():
    voice = FakeVoice(Part(0.0, error=OSError("model.bin missing")), Part(0.1))
    load = SpeechLoad(None, load=lambda s: voice).start()
    with pytest.raises(OSError, match="model.bin"):
        load.result()
    assert voice.speaker.loaded                      # the other part still finished
