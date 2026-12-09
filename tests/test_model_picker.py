"""The model picker (W5 step 1): the cards' data, the page, the wizard's step. No GPU, no Ollama, no disk."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from red.app import model_cards as mc  # noqa: E402
from red.app.main_window import MainWindow  # noqa: E402
from red.app.model_picker import ModelPicker  # noqa: E402
from red.config import Settings  # noqa: E402

RTX_4050 = mc.PcFacts("NVIDIA GeForce RTX 4050 Laptop GPU", 6.0, 15.2)
NO_GPU = mc.PcFacts(None, None, 8.0)


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication(["test"])


@pytest.fixture
def settings(tmp_path, monkeypatch):
    for key in [k for k in os.environ if k.startswith("RED_")]:
        monkeypatch.delenv(key)
    return Settings(home=tmp_path / "home", llm_url=None, llm_model="qwen3.5-4b", llm_backend="auto",
                    llm_gpu="auto", llm_keep_alive="5m", github_token=None, whisper_model="small.en")


def cards_for(settings, pc=RTX_4050, brains=("qwen3.5-4b",), ears=("small.en",), first_word=None):
    return mc.catalog(settings, pc, brain_installed=lambda i: i in brains, ears_installed=lambda i: i in ears,
                      first_word=first_word)


def by_value(cards, kind, value):
    return next(c for c in cards if c.kind == kind and c.value == value)


# --- the data ----------------------------------------------------------------------------------

def test_this_pc_is_one_plain_line():
    assert RTX_4050.line() == "This PC: NVIDIA GeForce RTX 4050 Laptop GPU (6 GB), 15 GB of RAM"
    assert NO_GPU.line() == "This PC: no graphics card Perch can use, 8 GB of RAM"


def test_a_6gb_card_gets_the_4b_and_turbo_as_best(settings):
    cards = cards_for(settings)
    assert [(c.kind, c.value) for c in cards] == [
        ("brain", "qwen3.5-4b"), ("brain", "qwen3.5-9b"), ("brain", "qwen2.5-3b-instruct-q4_k_m"),
        ("ears", "small.en"), ("ears", "large-v3-turbo")]
    four = by_value(cards, "brain", "qwen3.5-4b")
    assert (four.fit, four.fit_text) == (mc.BEST, "Best for this PC")
    assert by_value(cards, "brain", "qwen3.5-9b").fit == mc.SLOW           # 14 GB of RAM, a 6 GB card
    assert by_value(cards, "brain", "qwen2.5-3b-instruct-q4_k_m").fit == mc.GOOD
    assert by_value(cards, "ears", "large-v3-turbo").fit == mc.BEST
    assert by_value(cards, "ears", "small.en").fit == mc.GOOD


def test_a_pc_with_no_graphics_card_gets_the_light_brain_and_small_ears(settings):
    cards = cards_for(settings, NO_GPU)
    assert by_value(cards, "brain", "qwen2.5-3b-instruct-q4_k_m").fit == mc.BEST
    assert by_value(cards, "brain", "qwen3.5-4b").fit == mc.SLOW           # runs, on the processor
    nine = by_value(cards, "brain", "qwen3.5-9b")
    assert nine.fit == mc.NO and "more memory" in nine.fit_text
    turbo = by_value(cards, "ears", "large-v3-turbo")
    assert turbo.fit == mc.NO and "graphics card" in turbo.fit_text
    assert by_value(cards, "ears", "small.en").fit == mc.BEST


def test_states_say_what_is_in_use_here_or_missing(settings):
    cards = cards_for(settings, brains=("qwen3.5-4b", "qwen3.5-9b"))
    assert by_value(cards, "brain", "qwen3.5-4b").state == mc.IN_USE
    assert by_value(cards, "brain", "qwen3.5-9b").state == mc.INSTALLED
    assert by_value(cards, "brain", "qwen2.5-3b-instruct-q4_k_m").state == mc.MISSING
    assert by_value(cards, "ears", "small.en").state == mc.IN_USE
    assert by_value(cards, "ears", "large-v3-turbo").state == mc.MISSING


def test_speed_is_measured_for_the_model_in_use_and_compared_for_the_rest(settings):
    cards = cards_for(settings, first_word=0.8)
    assert by_value(cards, "brain", "qwen3.5-4b").speed_text == "0.8 s to the first word on this PC (measured)"
    nine = by_value(cards, "brain", "qwen3.5-9b").speed_text
    assert "twice as slow" in nine and "measured" not in nine
    assert "Not measured on this PC yet" in cards_for(settings)[0].speed_text


def test_every_card_has_a_size_and_what_it_adds(settings):
    for card in cards_for(settings):
        assert card.size_text.startswith("about ") and len(card.adds) > 30


def test_choosing_writes_the_settings_that_make_it_the_one_in_use(settings):
    nine = by_value(cards_for(settings), "brain", "qwen3.5-9b")
    turbo = by_value(cards_for(settings), "ears", "large-v3-turbo")
    assert mc.setting_values(nine) == {"RED_LLM_MODEL": "qwen3.5-9b"}
    assert mc.setting_values(turbo) == {"RED_WHISPER_MODEL": "large-v3-turbo", "RED_WHISPER_DEVICE": "cuda"}
    assert mc.download_env(turbo) == mc.setting_values(turbo)


def test_remove_deletes_only_a_model_that_is_here_and_not_in_use(settings, tmp_path):
    cards = cards_for(settings, brains=("qwen3.5-4b", "qwen3.5-9b"), ears=("small.en", "large-v3-turbo"))
    deleted, removed = [], []
    nine = by_value(cards, "brain", "qwen3.5-9b")
    assert "Removed Qwen3.5 9B" in mc.remove_model(settings, nine, delete_tag=deleted.append)
    assert deleted == ["qwen3.5:9b-q4_K_M"]
    with pytest.raises(ValueError, match="in use"):
        mc.remove_model(settings, by_value(cards, "brain", "qwen3.5-4b"), delete_tag=deleted.append)
    folder = settings.models_dir / "whisper" / "large-v3-turbo"
    folder.mkdir(parents=True)
    mc.remove_model(settings, by_value(cards, "ears", "large-v3-turbo"), rmtree=removed.append)
    assert [p.name for p in removed] == ["large-v3-turbo"] and removed[0].parent == folder.parent
    evil = mc.Card("ears:../x", "ears", "../x", "x", "x", 1, "", mc.GOOD, "", "", mc.INSTALLED)
    with pytest.raises(ValueError, match="speech models"):
        mc.remove_model(settings, evil, rmtree=removed.append)                    # never outside its own folder


# --- the page ----------------------------------------------------------------------------------

class Backend:
    """A fake world: what is installed, what a download does, what a removal does."""

    def __init__(self, settings, pc=RTX_4050, brains=("qwen3.5-4b",), ears=("small.en",)):
        self.settings, self.pc = settings, pc
        self.brains, self.ears = set(brains), set(ears)
        self.downloads, self.removals, self.finish = [], [], []

    def catalog(self):
        return self.pc, mc.catalog(self.settings, self.pc, brain_installed=lambda i: i in self.brains,
                                   ears_installed=lambda i: i in self.ears, first_word=0.9)

    def download(self, card, done):
        self.downloads.append(card.key)
        self.finish.append(lambda ok=True: (self.brains if card.kind == "brain" else self.ears).add(card.value)
                           if ok else None)
        self.finish.append(done)

    def remove(self, card):
        self.removals.append(card.key)
        (self.brains if card.kind == "brain" else self.ears).discard(card.value)
        return f"Removed {card.name}."


def picker(app, settings, **kw):
    backend = Backend(settings, **kw)
    page = ModelPicker(settings, catalog=backend.catalog, download=backend.download, remove=backend.remove)
    return page, backend


def test_the_page_shows_this_pc_and_a_card_per_model_with_its_choices(app, settings):
    page, _ = picker(app, settings, brains=("qwen3.5-4b", "qwen3.5-9b"))
    assert page.pc_line.text() == "This PC: NVIDIA GeForce RTX 4050 Laptop GPU (6 GB), 15 GB of RAM"
    assert len(page.cards) == 5
    four, nine, light = (page.buttons[f"brain:{v}"] for v in ("qwen3.5-4b", "qwen3.5-9b",
                                                             "qwen2.5-3b-instruct-q4_k_m"))
    assert page.cards["brain:qwen3.5-4b"].state_label.text() == "In use"
    assert nine["use"].isVisibleTo(page) and nine["remove"].isVisibleTo(page) and not nine["download"].isVisibleTo(page)
    assert light["download"].isVisibleTo(page) and not light["use"].isVisibleTo(page)
    assert not four["use"].isVisibleTo(page) and not four["remove"].isVisibleTo(page)     # in use: neither
    assert light["download"].accessibleName() == "Download Qwen2.5 3B"
    assert page.cards["brain:qwen3.5-9b"].accessibleName() == "Qwen3.5 9B, Large"
    assert "May run slowly" in page.cards["brain:qwen3.5-9b"].accessibleDescription()      # fit, size, what it adds
    assert not page.grab().isNull()


def test_use_this_only_chooses_until_you_save(app, settings):
    page, backend = picker(app, settings, brains=("qwen3.5-4b", "qwen3.5-9b"))
    assert page.values() == {}                                   # nothing chosen yet: nothing to write
    page.buttons["brain:qwen3.5-9b"]["use"].click()
    assert page.values() == {"RED_LLM_MODEL": "qwen3.5-9b"}
    assert page.cards["brain:qwen3.5-9b"].state_label.text() == "Chosen: applies when you save"
    assert page.cards["brain:qwen3.5-4b"].state_label.text() == "Here, not in use"
    page.buttons["brain:qwen3.5-4b"]["use"].click()              # changed its mind: back to what is in use
    assert page.values() == {}
    assert backend.downloads == [] and backend.removals == []


def test_download_runs_only_when_pressed_then_the_card_says_it_is_here(app, settings):
    page, backend = picker(app, settings)
    assert backend.downloads == []
    page.buttons["brain:qwen3.5-9b"]["download"].click()
    assert backend.downloads == ["brain:qwen3.5-9b"]
    assert not page.bar.isHidden() and "Downloading Qwen3.5 9B (about 6.6 GB)" in page.status.text()
    assert not page.buttons["brain:qwen2.5-3b-instruct-q4_k_m"]["download"].isEnabled()     # one at a time
    backend.finish[0]()
    backend.finish[1](True)
    assert page.bar.isHidden() and "Qwen3.5 9B is here" in page.status.text()
    assert page.buttons["brain:qwen3.5-9b"]["use"].isVisibleTo(page)


def test_a_failed_download_says_so_and_can_be_tried_again(app, settings):
    page, backend = picker(app, settings)
    page.buttons["brain:qwen3.5-9b"]["download"].click()
    backend.finish[1](False)
    assert "didn't finish" in page.status.text() and page.buttons["brain:qwen3.5-9b"]["download"].isEnabled()


def test_remove_asks_twice(app, settings):
    page, backend = picker(app, settings, brains=("qwen3.5-4b", "qwen3.5-9b"))
    button = page.buttons["brain:qwen3.5-9b"]["remove"]
    button.click()
    assert backend.removals == [] and button.text() == "Click again to remove"
    assert "Press Remove again" in page.status.text()
    button.click()
    assert backend.removals == ["brain:qwen3.5-9b"]
    assert page.buttons["brain:qwen3.5-9b"]["download"].isVisibleTo(page)       # gone from this PC
    assert page.status.text() == "Removed Qwen3.5 9B."


def test_pressing_something_else_disarms_a_remove(app, settings):
    page, backend = picker(app, settings, brains=("qwen3.5-4b", "qwen3.5-9b"))
    page.buttons["brain:qwen3.5-9b"]["remove"].click()                         # armed
    assert page.armed == "brain:qwen3.5-9b"
    page.buttons["brain:qwen3.5-9b"]["use"].click()                            # something else: disarmed
    assert page.armed is None
    page.buttons["brain:qwen3.5-4b"]["use"].click()                            # and back
    remove = page.buttons["brain:qwen3.5-9b"]["remove"]
    assert remove.text() == "Remove"
    remove.click()                                                             # a first press again, not a second
    assert backend.removals == [] and page.armed == "brain:qwen3.5-9b"


def test_the_models_tab_reads_the_pc_once_when_built_and_again_on_check_again(app, settings, tmp_path):
    backend = Backend(settings)
    reads = []

    def counting():
        reads.append(1)
        return backend.catalog()
    window = MainWindow(settings, hardware=lambda: [], model_rows=lambda s: [], devices=lambda: [],
                        model_catalog=counting)
    assert len(reads) == 1
    window.models_page.refresh_button.click()
    assert len(reads) == 2


def test_a_failing_catalog_is_shown_not_raised(app, settings):
    def broken():
        raise RuntimeError("no GPU tools")
    page = ModelPicker(settings, catalog=broken)
    assert "Couldn't check this PC: no GPU tools" in page.pc_line.text() and page.cards == {}


def test_the_settings_window_has_the_picker_and_saves_the_choice(app, settings, tmp_path):
    backend = Backend(settings, brains=("qwen3.5-4b", "qwen3.5-9b"))
    saved = {}
    window = MainWindow(settings, save=lambda s, values: saved.update(values) or tmp_path / ".env",
                        hardware=lambda: [], model_rows=lambda s: [], devices=lambda: [],
                        model_catalog=backend.catalog, model_download=backend.download, model_remove=backend.remove)
    page = window.models_page
    assert page.picker is not None and window.tabs.tabText(2) == "Models"
    page.picker.buttons["brain:qwen3.5-9b"]["use"].click()
    assert window.values()["RED_LLM_MODEL"] == "qwen3.5-9b"
    assert window.save()
    assert saved["RED_LLM_MODEL"] == "qwen3.5-9b"
    quiet = MainWindow(settings, hardware=lambda: [], model_rows=lambda s: [], devices=lambda: [])
    assert quiet.models_page.picker is None                      # a test that fakes the rows never reads the PC


# --- the wizard's step -------------------------------------------------------------------------

def test_the_wizard_step_chooses_what_suits_the_pc_and_downloads_nothing(app, settings):
    from red.app.first_run import ModelsPage
    backend = Backend(settings, pc=NO_GPU, brains=(), ears=())
    page = ModelsPage(settings, backend.catalog)
    assert page.values() == {"RED_LLM_MODEL": "qwen2.5-3b-instruct-q4_k_m"}   # best for a PC with no card
    assert page.picker.cards["brain:qwen2.5-3b-instruct-q4_k_m"].state_label.text() == \
        "Chosen: downloads in the next step"
    buttons = page.picker.buttons["brain:qwen3.5-4b"]
    assert not buttons["download"].isVisibleTo(page) and buttons["use"].isVisibleTo(page)
    buttons["use"].click()                                      # the user's own pick wins over the suggestion
    assert page.values() == {}                                  # the 4B is what the settings already say
    assert backend.downloads == []
