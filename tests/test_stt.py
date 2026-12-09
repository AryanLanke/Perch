from pathlib import Path

import numpy as np
import pytest

import red.audio as audio
import red.stt as stt
from red.stt import (BASE_VOCABULARY, MAX_VOCABULARY_CHARS, WHISPER_MODELS, Transcriber,
                     command_vocabulary, fix_names, read_vocabulary)
from voice_fakes import FakeWhisper, fake_download, tone


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    calls = []
    monkeypatch.setattr(audio, "download", fake_download(calls))
    return calls


def make(tmp_path, device="cpu", cuda=False, fail_load_on=(), fail_transcribe_on=(), fail_after=0, model="small", **kw):
    created = []

    def factory(path, dev, compute):
        if dev in fail_load_on:
            raise RuntimeError(f"CUDA failed with error out of memory ({dev})")
        err = RuntimeError("Library cublas64_12.dll is not found") if dev in fail_transcribe_on else None
        m = FakeWhisper(path, dev, compute, fail_on_transcribe=err, fail_after=fail_after)
        created.append(m)
        return m

    t = Transcriber(tmp_path / "whisper", model, device, model_factory=factory,
                    cuda_check=lambda: cuda, **kw)
    return t, created


def test_loads_on_first_use_only(tmp_path, no_network):
    t, created = make(tmp_path)
    assert not t.loaded and created == [] and no_network == []
    assert t.transcribe(tone(1.0)) == "Open downloads."
    assert t.loaded and len(created) == 1
    t.transcribe(tone(1.0))
    assert len(created) == 1                      # loaded once


def test_downloads_pinned_files_into_models_whisper(tmp_path, no_network):
    t, created = make(tmp_path)
    t.load()
    folder = tmp_path / "whisper" / "small"
    assert created[0].path == str(folder)
    assert {d.name for _, d, _ in no_network} == {"config.json", "model.bin", "tokenizer.json",
                                                   "vocabulary.txt"}
    assert all(u.startswith("https://huggingface.co/Systran/faster-whisper-small/resolve/536b066")
               for u, _, _ in no_network)
    assert all(d.parent == folder for _, d, _ in no_network)


def test_cpu_uses_int8(tmp_path):
    t, created = make(tmp_path, device="cpu", cuda=True)
    t.load()
    assert (t.device, t.compute_type, created[0].compute_type) == ("cpu", "int8", "int8")


def test_auto_uses_gpu_float16_when_cuda_works(tmp_path):
    t, created = make(tmp_path, device="auto", cuda=True)
    t.load()
    assert (t.device, created[0].compute_type) == ("cuda", "float16")


@pytest.mark.parametrize("model", ["large-v3-turbo", "distil-large-v3"])
def test_the_accurate_models_run_as_int8_on_the_gpu_and_the_cpu(tmp_path, model):
    """A2e: about half the VRAM of float16 for the same words."""
    t, created = make(tmp_path, device="auto", cuda=True, model=model)
    t.load()
    assert (t.device, t.compute_type, created[0].compute_type) == ("cuda", "int8_float16", "int8_float16")
    t, created = make(tmp_path, device="cpu", model=model)
    t.load()
    assert created[0].compute_type == "int8"
    names = {a.filename for a in WHISPER_MODELS[model].files}
    assert {"model.bin", "preprocessor_config.json", "vocabulary.json"} <= names   # 128 mel bins


def test_the_large_v3_family_reads_the_full_window_and_hears_with_beam_5():
    from red.stt import default_beam
    assert not Transcriber(Path("w"), "large-v3-turbo", "cuda").fit_window       # it looped with the short one
    assert Transcriber(Path("w"), "small.en", "cpu").fit_window
    assert default_beam("large-v3-turbo") == 5 and default_beam("small.en") == 5
    assert default_beam("base.en") == 1 and default_beam("tiny.en") == 1


def test_without_the_gpu_turbo_hears_with_small_en_on_the_cpu(tmp_path):
    t, created = make(tmp_path, device="cuda", cuda=True, fail_load_on=("cuda",), model="large-v3-turbo")
    t.load()
    assert (t.model_name, t.device, t.fit_window) == ("small.en", "cpu", True)
    assert created[-1].path.endswith("small.en") and created[-1].compute_type == "int8"


def test_a_cuda_error_later_also_switches_turbo_to_small_en(tmp_path):
    t, created = make(tmp_path, device="cuda", cuda=True, fail_transcribe_on=("cuda",), model="large-v3-turbo")
    t.transcribe(tone(1.0))
    assert (t.model_name, t.device) == ("small.en", "cpu")


def test_unload_gives_the_gpu_back_and_the_next_sentence_loads_it(tmp_path):
    t, created = make(tmp_path, device="cuda", cuda=True, model="large-v3-turbo")
    t.load()
    assert t.on_gpu and t.unload() is True and not t.loaded and not t.on_gpu
    t.transcribe(tone(1.0))
    assert t.on_gpu and len(created) == 2
    t, _ = make(tmp_path, device="cpu")
    t.load()
    assert t.unload() is False                                                 # on the CPU: nothing on the GPU


def test_auto_uses_cpu_without_cuda(tmp_path):
    t, _ = make(tmp_path, device="auto", cuda=False)
    t.load()
    assert t.device == "cpu"


def test_gpu_load_error_falls_back_to_cpu(tmp_path):
    t, created = make(tmp_path, device="auto", cuda=True, fail_load_on=("cuda",))
    assert t.transcribe(tone(1.0)) == "Open downloads."
    assert t.device == "cpu" and [m.device for m in created] == ["cpu"]


def test_explicit_cuda_still_falls_back(tmp_path):
    t, _ = make(tmp_path, device="cuda", fail_load_on=("cuda",))
    t.load()
    assert t.device == "cpu"


def test_gpu_is_warmed_up_at_load(tmp_path):
    t, created = make(tmp_path, device="auto", cuda=True)
    t.load()
    assert len(created[0].calls) == 1             # one warm-up run on the GPU
    _, kwargs = created[0].calls[0]
    assert kwargs["vad_filter"] is False          # so the model really runs


def test_missing_cuda_library_is_caught_at_load(tmp_path):
    t, created = make(tmp_path, device="auto", cuda=True, fail_transcribe_on=("cuda",))
    t.load()                                      # warm-up fails, so the CPU is used from the start
    assert t.device == "cpu"
    assert [m.device for m in created] == ["cuda", "cpu"]
    assert t.transcribe(tone(1.0)) == "Open downloads."
    assert len(created) == 2


def test_cuda_error_during_transcription_retries_on_cpu(tmp_path):
    t, created = make(tmp_path, device="auto", cuda=True, fail_transcribe_on=("cuda",), fail_after=1)
    t.load()
    assert t.device == "cuda"
    assert t.transcribe(tone(1.0)) == "Open downloads."
    assert [m.device for m in created] == ["cuda", "cpu"]
    assert t.device == "cpu"
    t.transcribe(tone(1.0))
    assert len(created) == 2                      # stays on the CPU


def test_cpu_errors_are_not_hidden(tmp_path):
    t, _ = make(tmp_path, device="cpu", fail_transcribe_on=("cpu",))
    with pytest.raises(RuntimeError):
        t.transcribe(tone(1.0))


def test_empty_audio_gives_empty_text_without_loading(tmp_path):
    t, created = make(tmp_path)
    assert t.transcribe(np.zeros(0, np.float32)) == ""
    assert created == []


def test_options_and_text_cleanup(tmp_path):
    def factory(path, dev, compute):
        return FakeWhisper(path, dev, compute, text="  Shut down |  in two   hours. ")

    t = Transcriber(tmp_path, device="cpu", model_factory=factory, cuda_check=lambda: False)
    assert t.transcribe((tone(1.0) * 32767).astype(np.int16)) == "Shut down in two hours."
    audio_in, kwargs = t._model.calls[0]
    assert audio_in.dtype == np.float32
    assert kwargs["language"] == "en" and kwargs["vad_filter"] is True


def test_rejects_unknown_model_and_device(tmp_path):
    with pytest.raises(ValueError):
        Transcriber(tmp_path, model="huge")
    with pytest.raises(ValueError):
        Transcriber(tmp_path, device="tpu")


def test_pins_are_complete():
    for spec in WHISPER_MODELS.values():
        assert "/resolve/" in spec.base_url and "/main/" not in spec.base_url
        assert all(len(a.sha256) == 64 for a in spec.files)


# --- the command vocabulary (docs/archive/plan-v1.md task 2b) -----------------------------------------

def test_hotwords_reach_whisper(tmp_path):
    def factory(path, dev, compute):
        return FakeWhisper(path, dev, compute, text=" Compare Heiko Pilot with Hey Siri. ")

    t = Transcriber(tmp_path, device="cpu", model_factory=factory, cuda_check=lambda: False,
                    hotwords=command_vocabulary())
    assert t.transcribe(tone(1.0)) == "Compare Hey Copilot with Hey Siri."
    assert t._model.calls[0][1]["hotwords"].startswith("Hey Copilot, Hey Siri")


@pytest.mark.parametrize("heard, fixed", [
    ("Can you compare Heiko Pilot with Hey Siri", "Can you compare Hey Copilot with Hey Siri"),
    ("compare Heyco Pilot and Alexa", "compare Hey Copilot and Alexa"),
    ("I heard that heyco-pilot is for Windows", "I heard that Hey Copilot is for Windows"),
    ("the co-pilot landed the plane", "the co-pilot landed the plane"),     # not the assistant
    ("open the pilot episode", "open the pilot episode"),
])
def test_fix_names(heard, fixed):
    assert fix_names(heard) == fixed


def test_vocabulary_is_short_and_has_no_repeats():
    words = command_vocabulary("Spotify", "spotify", "YouTube", "  Task   Manager ", "", "x" * 41,
                               *[f"App {i}" for i in range(100)])
    names = words.split(", ")
    assert names[:len(BASE_VOCABULARY)] == list(BASE_VOCABULARY)
    assert names.count("Spotify") == 1 and "spotify" not in names and names.count("YouTube") == 1
    assert "Task Manager" in names and "x" * 41 not in names
    assert len(words) <= MAX_VOCABULARY_CHARS


# --- the user's vocabulary file (names Whisper mishears) ---------------------------

def test_read_vocabulary_skips_comments_and_blanks(tmp_path):
    path = tmp_path / "vocabulary.txt"
    path.write_text("# artist names\nLE SSERAFIM\n\n  Arijit Singh  \n# a comment\n"
                    "Crazy # trailing comment\n", encoding="utf-8")
    assert read_vocabulary(path) == ["LE SSERAFIM", "Arijit Singh", "Crazy"]


def test_a_missing_vocabulary_file_is_fine(tmp_path):
    assert read_vocabulary(tmp_path / "nope.txt") == []
    assert read_vocabulary(None) == []


def test_vocabulary_file_names_reach_whisper(tmp_path):
    path = tmp_path / "vocabulary.txt"
    path.write_text("LE SSERAFIM\nArijit Singh\n", encoding="utf-8")
    t, created = make(tmp_path, vocabulary_file=path)
    t.transcribe(tone(1.0))
    hotwords = created[0].calls[0][1]["hotwords"]
    assert hotwords.startswith("Hey Copilot, Hey Siri")        # the fixed names stay first
    assert "LE SSERAFIM" in hotwords and "Arijit Singh" in hotwords
    assert len(hotwords) <= MAX_VOCABULARY_CHARS + 40          # one comma-joined prompt, still short


def test_vocabulary_edits_apply_without_restarting(tmp_path):
    path = tmp_path / "vocabulary.txt"
    path.write_text("LE SSERAFIM\n", encoding="utf-8")
    t, created = make(tmp_path, vocabulary_file=path)
    t.transcribe(tone(1.0))
    path.write_text("NewJeans\n", encoding="utf-8")
    t.transcribe(tone(1.0))
    second = created[0].calls[1][1]["hotwords"]
    assert "NewJeans" in second and "LE SSERAFIM" not in second


def test_a_broken_vocabulary_file_does_not_stop_transcription(tmp_path):
    path = tmp_path / "vocabulary.txt"
    path.write_bytes(b"\xff\xfe\x00 broken")                    # not UTF-8 at all
    t, created = make(tmp_path, vocabulary_file=path)
    assert t.transcribe(tone(1.0)) == "Open downloads."


# --- the shorter encoder window (night 1) ----------------------------------------

def test_encoder_window_fits_the_clip_in_steps():
    from red.stt import FULL_WINDOW_FRAMES, encoder_frames
    assert encoder_frames(1.0) == 1400          # at least 14 s: shorter windows made Whisper loop
    assert encoder_frames(13.0) == 1400
    assert encoder_frames(13.5) == 1600         # clip + 0.6 s margin, up to the next 2 s step
    assert encoder_frames(15.5) == FULL_WINDOW_FRAMES
    assert encoder_frames(25.0) == FULL_WINDOW_FRAMES


def test_short_window_is_per_thread_and_restored():
    from red import stt
    with stt.short_window(2.0):
        assert stt._window.frames == 1400
        with stt.short_window(20.0):
            assert stt._window.frames is None   # long clips use the model's own 30 s
        assert stt._window.frames == 1400
    assert getattr(stt._window, "frames", None) is None


def test_looping_transcripts_are_spotted():
    from red.stt import looks_looped
    assert looks_looped("open open open open open open")
    assert looks_looped("What's the weather // // // // // //")
    assert not looks_looped("Hey Red red open YouTube")
    assert not looks_looped("")


# --- hearing in context (A2e2, docs/archive/plan-v1.md A2e step 6) -------------------------------------

class ContextWhisper(FakeWhisper):
    """Hears `with_prompt` when given an initial_prompt and `without` when not."""

    def __init__(self, path, device, compute_type, with_prompt, without):
        super().__init__(path, device, compute_type)
        self.with_prompt, self.without = with_prompt, without

    def transcribe(self, audio, **kwargs):
        self.text = self.with_prompt if kwargs.get("initial_prompt") else self.without
        return super().transcribe(audio, **kwargs)


def context_transcriber(tmp_path, with_prompt, without):
    t = Transcriber(tmp_path, device="cpu", cuda_check=lambda: False, hotwords="Red, Remy",
                    model_factory=lambda p, d, c: ContextWhisper(p, d, c, with_prompt, without))
    return t


def test_reds_last_line_goes_to_whisper_after_the_hotwords(tmp_path):
    t = context_transcriber(tmp_path, "I don't want to tell you.", "I don't wanna date you.")
    assert t.transcribe(tone(1.0)) == "I don't wanna date you."
    assert "initial_prompt" not in t._model.calls[0][1]
    assert t.hear(tone(1.0), context="Fair enough. What's going on in your mind?").text == "I don't want to tell you."
    kwargs = t._model.calls[1][1]
    assert kwargs["initial_prompt"] == "Fair enough. What's going on in your mind?"
    assert kwargs["hotwords"] == "Red, Remy" and len(t._model.calls) == 2   # one decode


def test_only_the_end_of_a_long_line_is_the_prompt():
    line = " ".join(f"w{i}" for i in range(100))
    prompt = stt.context_prompt(line + "\n  Which one?")
    assert prompt.endswith("w99 Which one?") and len(prompt.split()) == stt.CONTEXT_WORDS
    assert stt.context_prompt("") is None and stt.context_prompt(None) is None and stt.context_prompt("  ") is None


def test_a_read_back_prompt_is_heard_again_without_it(tmp_path):
    t = context_transcriber(tmp_path, "a sad song or a happy one", "Pune.")
    assert t.hear(tone(1.0), context="Do you want a sad song or a happy one?").text == "Pune."
    assert [("initial_prompt" in kw) for _, kw in t._model.calls] == [True, False]


def test_an_answer_that_repeats_reds_words_is_kept(tmp_path):
    # Heard without the prompt it still says Red's words: the user picked from them.
    t = context_transcriber(tmp_path, "In an hour.", "in an hour")
    assert t.hear(tone(1.0), context="Should I shut down now, or in an hour?").text == "In an hour."
    assert len(t._model.calls) == 2


@pytest.mark.parametrize("text, prompt, back", [
    ("Keep it on the branch.", "Want me to push it to main, or keep it on the branch?", True),
    ("a happy one", "Do you want a sad song or a happy one?", True),
    ("Tell.", "Did you say date, or tell?", False),             # one word: an answer
    ("The lo-fi one", "Want the lo-fi playlist or the rain sounds?", False),
    ("I don't want to tell you.", "What's going on in your mind?", False),
    ("Open Chrome.", None, False),
    ("", "anything at all", False),
])
def test_reads_back(text, prompt, back):
    assert stt.reads_back(text, prompt) is back


def _installed(model_dir, model):
    """Make a model's files exist (no download): hear_first_model only looks for them."""
    for asset in WHISPER_MODELS[model].files:
        (model_dir / model / asset.filename).parent.mkdir(parents=True, exist_ok=True)
        (model_dir / model / asset.filename).write_bytes(b"x")


def test_hear_at_once_uses_the_small_stand_in_only_when_its_files_are_here(tmp_path):
    from red.stt import hear_first_model
    model_dir = tmp_path / "whisper"
    assert hear_first_model("large-v3-turbo", model_dir) is None        # not installed: load the model itself
    _installed(model_dir, "small.en")
    assert hear_first_model("large-v3-turbo", model_dir) == "small.en"  # the stand-in hears first
    assert hear_first_model("small.en", model_dir) is None              # no stand-in for a small model


def test_upgrade_swaps_in_the_bigger_model_for_the_next_sentence(tmp_path, no_network):
    t, created = make(tmp_path, model="small.en", device="cpu")
    assert t.transcribe(tone(1.0)) == "Open downloads."                # the stand-in hears
    assert t.upgrade_to("small.en") is False                           # nothing to do for the same model
    assert t.upgrade_to("large-v3-turbo") is True
    assert t.model_name == "large-v3-turbo" and t.loaded
    assert t.beam_size == 5 and t.fit_window is False                  # the big model's settings
    assert created[-1].path.endswith("large-v3-turbo")                 # loaded on its own, then swapped in
    t.transcribe(tone(1.0))
    assert created[-1].calls                                           # the next sentence goes to the big one
