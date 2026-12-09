"""Summoning and hiding, sliding in, handing over to another companion, following the app."""

import json
import os
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from red import avatar
from red.config import load_settings
from avatar_support import _sprite_rows, app, as_peek, make_sprites, window  # noqa: F401


# --- the summon / hide hotkey ------------------------------------------------------------------------

def test_summon_hides_it_and_then_brings_it_back_waving(window):
    w = window.window
    assert w.isVisible()
    w.summon()
    assert not w.isVisible()
    window.clock.t += 5
    w.look.state = "sleeping"
    w.summon()
    assert w.isVisible() and w.look.state == "idle"
    seen = set()
    for _ in range(12):
        window.clock.t += 0.1
        w.tick()
        seen.add(as_peek(w.frame_name))
    assert {"peek_wave_1", "peek_wave_2", "peek_wave_3"} <= seen          # it waves
    assert not w.grab().isNull()


def test_called_while_hidden_it_slides_out_from_its_edge_and_waves(window):
    """B4: "Hey Milo" with the companion hidden. The listening state comes; it's on screen at once
    and all the way out in SLIDE_IN_SECONDS (<= 1 s), waving."""
    from red.avatar import window as win
    w = window.window
    w.hide()
    window.clock.t += 5
    w._apply("listening", "Listening...")
    assert w.isVisible()
    h = w.pixmaps[w.frame_name].height() / w.pixmaps[w.frame_name].devicePixelRatio()
    assert w.slide_offset(window.clock.t, h) == pytest.approx(h)     # still behind the edge
    start = window.clock.t
    offsets, seen = [], set()
    while window.clock.t < start + 1.0:
        window.clock.t += 0.05
        w.tick()
        offsets.append(w.slide_offset(window.clock.t, h))
        seen.add(as_peek(w.frame_name))
    assert offsets == sorted(offsets, reverse=True)                  # only ever comes out
    assert w.slide_offset(start + win.SLIDE_IN_SECONDS, h) == pytest.approx(0.0, abs=1e-6)
    assert w.out_at() - start <= 1.0 and win.SLIDE_IN_SECONDS <= 0.5
    assert {"peek_wave_1", "peek_wave_2"} & seen                     # it waves
    assert window.played == []                                       # silently: the chime is enough


def test_the_slide_is_drawn_from_behind_the_edge(window):
    w = window.window
    w.hide()
    window.clock.t += 5
    w.come_out()
    window.clock.t += 0.05
    w.tick()
    early = _sprite_rows(w)
    window.clock.t += 1.0
    w.tick()
    assert 0 < early < _sprite_rows(w)                               # more of it shows as it comes out


def test_an_already_visible_companion_doesnt_slide_again(window):
    w = window.window
    window.clock.t += 5
    w._apply("listening", "Listening...")
    assert w.out_at() is None                                        # it was on screen: no slide


def test_naming_another_companion_hands_over_with_a_slide(window, tmp_path):
    """"Hey Remy" while Milo is on screen: Milo waves and slides off, then Remy slides in waving."""
    from red.avatar import window as win
    make_sprites(tmp_path / "models" / "companion" / "remy")
    make_sprites(tmp_path / "models" / "companion" / "asha")
    w = window.window
    start = window.clock.t
    w._on_companion("remy")
    assert w.companion == "red" and w.handover is not None           # red is on its way off
    window.clock.t += 0.1
    w._on_companion("asha")                                          # named again: the newest wins
    window.clock.t = start + win.SLIDE_OUT_SECONDS
    w.tick()
    assert w.companion == "asha" and w.handover is None
    h = w.pixmaps[w.frame_name].height() / w.pixmaps[w.frame_name].devicePixelRatio()
    assert w.slide_offset(window.clock.t, h) == pytest.approx(h)     # asha starts behind the edge
    assert w.out_at() - start <= 1.0                                 # and is all the way out within 1 s
    window.clock.t += 0.1
    w.tick()
    assert as_peek(w.frame_name).startswith("peek_wave")


def test_hidden_or_carried_the_look_just_changes(window, tmp_path):
    make_sprites(tmp_path / "models" / "companion" / "remy")
    w = window.window
    w.hide()
    w._on_companion("remy")
    assert w.companion == "remy" and w.handover is None
    w.show()
    w.look.dragging = True
    w._on_companion("red")
    assert w.companion == "red" and w.handover is None


def test_summon_does_nothing_over_a_full_screen_app(window):
    w = window.window
    w.hide()
    w.check_fullscreen = lambda: True
    w.summon()
    assert not w.isVisible()


def test_summon_from_the_hotkey_thread_goes_through_the_queued_signal(app, window):
    import threading
    w = window.window
    t = threading.Thread(target=w.summon_signal.emit)
    t.start()
    t.join()
    assert w.isVisible()                                      # nothing ran on the other thread
    app.processEvents()
    assert not w.isVisible()


def test_the_summon_hotkey_setting(tmp_path, monkeypatch):
    for key in [k for k in os.environ if k.startswith("RED_")]:
        monkeypatch.delenv(key)
    assert load_settings(tmp_path).summon_hotkey == "<ctrl>+<alt>+h"
    monkeypatch.setenv("RED_SUMMON_HOTKEY", "<ctrl>+<alt>+j")
    assert load_settings(tmp_path).summon_hotkey == "<ctrl>+<alt>+j"
    monkeypatch.setenv("RED_SUMMON_HOTKEY", "off")
    assert load_settings(tmp_path).summon_hotkey is None


# --- following the Perch app's changes -----------------------------------------------------------------

def test_the_window_follows_size_place_and_companion_written_by_the_app(app, window, tmp_path):
    import os
    w = window.window
    make_sprites(tmp_path / "models" / "companion" / "remy")
    state = tmp_path / "spot.json"
    w._save()
    w._check_external()                                      # nothing new: nothing happens
    assert (w.size_name, w.side, w.companion) == ("medium", "right", "red")
    saved = json.loads(state.read_text())
    saved.update(size="large", side="top-left", companion="remy")
    state.write_text(json.dumps(saved))
    os.utime(state, ns=(w._state_seen + 5_000_000_000, w._state_seen + 5_000_000_000))   # a newer write
    w._check_external()
    assert (w.size_name, w.side, w.companion) == ("large", "top-left", "remy")
    assert json.loads(state.read_text())["companion"] == "remy"
    w._check_external()                                      # our own save is not news again
    assert w.side == "top-left"


def test_the_window_reloads_the_idle_switches_the_app_wrote(app, window, tmp_path):
    w = window.window
    spot = tmp_path / "cache"
    spot.mkdir()
    w.state_file = spot / "companion.json"                   # home = tmp_path
    w._pack_seen = w._pack_stamp()
    pack = tmp_path / "companions" / "red"
    pack.mkdir(parents=True)
    (pack / "companion.toml").write_text("[idle]\nsleep = false\n", encoding="utf-8")
    w._check_external()
    assert w.idle_switches["sleep"] is False and w.idle_switches["wander"] is True


def test_the_mic_button_starts_and_zips_and_shows_each_state(window):
    w = window.window
    clicks = []
    window.on_conversation = lambda: clicks.append(1) or True
    w.tick()
    w.grab()                                                       # paints the button, so it has a place
    assert not w.mic_rect.isEmpty()
    center = w.mic_rect.center()
    w.press(w.mapToGlobal(center.toPoint()).toPointF() if hasattr(w.mapToGlobal(center.toPoint()), "toPointF")
            else center)
    from PySide6.QtCore import QPointF
    g = QPointF(w.mapToGlobal(center.toPoint()))
    w.press(g)
    w.release(g)
    assert clicks == [1]
    for kind, on in (("conversation", True), ("zipped", True), ("paused", True), ("not_for_me", True)):
        w._on_conv(kind, on)
        assert not w.grab().isNull()
    assert w.convo is True and w.zipped is True and w.paused is True
    w._on_conv("conversation", False)
    assert w.convo is False


def test_not_for_me_sits_above_the_head_never_on_the_face(window):
    w = window.window
    for side in ("right", "top"):
        w.place(side)
        w.tick()
        w.heard_text, w.heard_until = "an older line", 1e12          # the tag wins over an older "you: ..."
        w._on_conv("not_for_me", True)
        w.not_for_me_at = None
        w.grab()
        rect, head = w.not_for_me_at
        assert not rect.isEmpty()
        gap = 0.2 * avatar.SIZES[w.size_name]                         # well clear of the head mark
        if w.hanging:
            assert rect.top() >= head.y() + gap
        else:
            assert rect.bottom() <= head.y() - gap
        w.not_for_me_until = 0.0


def test_render_mic_states_for_eyes(window, tmp_path):
    import os
    out = os.environ.get("RED_MIC_RENDER")
    if not out:
        return
    w = window.window
    for name, flags in (("idle", {}), ("listening", {"convo": True}), ("zipped", {"zipped": True}),
                        ("paused", {"paused": True}), ("muted", {"muted": True}),
                        ("notforme", {"not_for_me_until": 1e12})):
        w.convo = w.zipped = w.paused = w.muted = False
        w.not_for_me_until = 0.0
        for k, v in flags.items():
            setattr(w, k, v)
        w.tick()
        w.grab().save(os.path.join(out, f"mic-{name}.png"))
