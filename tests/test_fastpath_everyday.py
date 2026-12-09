"""A-1/A-2 (2026-11-20): everyday commands reach their tool with no model call, and in well under a
millisecond. Sentences a person might say as chat stay with the model."""

import time

import pytest

from red import fastpath

KNOWN = {"vs code", "chrome", "notepad", "spotify", "word", "edge", "calculator", "teams"}


def match(text):
    return fastpath.match(text, apps=lambda n: n.lower() in KNOWN, folders=lambda n: False)


def w(action, app=None):
    args = {"action": action}
    if app is not None:
        args["app"] = app
    return {"tool": "window", "args": args}


CASES = [
    # windows (A-2): closing asks nothing, it's the window's own close
    ("Close this window.", w("close")),
    ("close it", w("close")),
    ("Can you close the app?", w("close")),
    ("Close VS Code.", w("close", "VS Code")),
    ("quit Spotify", w("close", "Spotify")),
    ("Milo, close Chrome for me.", w("close", "Chrome")),
    ("Minimize.", w("minimize")),
    ("minimise this window", w("minimize")),
    ("Minimize Chrome.", w("minimize", "Chrome")),
    ("maximize this", w("maximize")),
    ("Maximize VS Code.", w("maximize", "VS Code")),
    ("restore the window", w("restore")),
    ("Snap this to the left.", w("snap_left")),
    ("move the window to the right side", w("snap_right")),
    ("snap Chrome to the right", w("snap_right", "Chrome")),
    ("Show me the desktop.", w("show_desktop")),
    ("minimize everything", w("show_desktop")),
    ("Switch to Spotify.", w("switch_to", "Spotify")),
    ("go back to VS Code", w("switch_to", "VS Code")),
    # volume (A-1)
    ("Volume up to 60.", {"tool": "volume", "args": {"action": "set", "percent": 60}}),
    ("turn the volume down to 20 percent", {"tool": "volume", "args": {"action": "set", "percent": 20}}),
    ("Set the volume at sixty five.", {"tool": "volume", "args": {"action": "set", "percent": 65}}),
    ("make the volume 40%", {"tool": "volume", "args": {"action": "set", "percent": 40}}),
    ("turn up the volume", {"tool": "volume", "args": {"action": "up"}}),
    ("a bit louder please", {"tool": "volume", "args": {"action": "up"}}),
    ("turn it down a little", {"tool": "volume", "args": {"action": "down"}}),
    ("turn the volume up by 20", {"tool": "volume", "args": {"action": "up", "percent": 20}}),
    ("max volume", {"tool": "volume", "args": {"action": "set", "percent": 100}}),
    ("Mute.", {"tool": "volume", "args": {"action": "mute"}}),
    ("mute the music", {"tool": "volume", "args": {"action": "mute"}}),
    # media, as before
    ("Pause the music.", {"tool": "pause_music", "args": {}}),
    ("skip this song", {"tool": "next_song", "args": {}}),
    # timers and reminders with a clear length or time
    ("Set a timer for 10 minutes.", {"tool": "set_timer", "args": {"minutes": 10}}),
    ("timer for ninety seconds", {"tool": "set_timer", "args": {"minutes": 1, "seconds": 30}}),
    ("start a 5 minute timer", {"tool": "set_timer", "args": {"minutes": 5}}),
    ("set a timer for an hour and a half", {"tool": "set_timer", "args": {"minutes": 90}}),
    ("Remind me in 20 minutes to check the oven.",
     {"tool": "set_reminder", "args": {"text": "check the oven", "in_minutes": 20}}),
    ("remind me to Call Mom at 3:30 pm",
     {"tool": "set_reminder", "args": {"text": "Call Mom", "time": "15:30"}}),
    ("Remind me at 12:20 am to stretch.", {"tool": "set_reminder", "args": {"text": "stretch", "time": "00:20"}}),
]


@pytest.mark.parametrize("text,call", CASES)
def test_everyday_commands_need_no_model(text, call):
    assert match(text) == call


STAY_WITH_THE_MODEL = [
    "close the door",                       # not an app Milo knows
    "shut it down",                         # maybe the PC: the model decides
    "shut this down",
    "I'm going to close my eyes",
    "switch to red",                        # a companion: A-4, not a window
    "it's too loud in here",
    "silence is golden",
    "set a timer",                          # no length: the model asks
    "remind me later to call mom",          # no clear time
    "remind me at 3 to call mom",           # 3 am or 3 pm? the model decides
    "the volume of a sphere",
    "show me something cool",
    "move to the left",
    "pasta timer",
]


@pytest.mark.parametrize("text", STAY_WITH_THE_MODEL)
def test_chat_and_vague_requests_stay_with_the_model(text):
    assert match(text) is None


def test_well_under_a_millisecond_each():
    texts = [t for t, _ in CASES] * 20
    start = time.perf_counter()
    for t in texts:
        match(t)
    per = (time.perf_counter() - start) / len(texts)
    assert per < 0.002                      # measured ~0.05 ms here; generous for slow CI


# red.log 2026-11-20 10:32: "Shut it down after 45 minutes, not 3 hours." went to the model, which said
# "Got it! Shutting down in 45 minutes." and did nothing. Shutdown is still read back before it runs.
@pytest.mark.parametrize("text, minutes", [
    ("Shut it down after 45 minutes, not 3 hours.", 45), ("OK, shut down my PC after 45 minutes.", 45),
    ("Turn off my PC after 3 hours", 180), ("shut down in 2 hours", 120), ("shut down", 0),
    ("shut this down in an hour", 60),
])
def test_a_shutdown_with_a_delay_needs_no_model(text, minutes):
    assert match(text) == {"tool": "shutdown", "args": {"minutes": minutes}}
