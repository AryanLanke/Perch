"""The one call's short tool lines (docs/archive/plan-v1.md A2c3 step 7: a shorter fixed prompt).

The router's lines (`Router.tool_lines`: each tool's whole `description` and every argument's own
description) were 15,200 of the one call's 24,500 characters on 2026-11-15, about 4,000 tokens. Every
one of them is read again, cold, each time the model is loaded: 2 s on the RTX 4050 after an unload,
and 72-80 s on Lite's CPU. Here each tool gets one short line: what it does, the words that tell it
apart from its neighbours, and its arguments by name. The JSON schema the model writes against
(`Router.tool_options`) still holds every bound, pattern and choice, and `Router.parse()` still checks
them, so a shorter line changes how the model picks, never what it is allowed to write.

The router keeps its long lines: it has no chat rules or examples of its own to lean on.

A tool that isn't listed here (a user's own plugin) gets the first sentence of its description.
"""

from __future__ import annotations

import re

BRIEF: dict[str, str] = {
    # apps, folders, the web
    "open_folder": "Open a folder in File Explorer (Downloads, Documents, Desktop... or a path).",
    "open_app": "Start an app (Notepad, Calculator, VS Code, Word, Chrome...). A website is open_url.",
    "open_url": "Open a website: url is a full https:// address (YouTube: https://www.youtube.com), never a search.",
    "web_search": "Open search results in the browser for them to read; site for YouTube, images, maps, news, Wikipedia.",
    "answer": "A long, detailed explanation they asked for, from your own knowledge.",
    "describe_screen": "Look at their screen: what's on it, what they're doing, read an error there.",
    "look_up": "Find something online and say it: news, recent or unknown things, a name you don't know. "
                "Compare X with Y: topic X, others [Y].",
    "weather": "Live weather or forecast; place only if they said a city.",
    "news": "The latest headlines, maybe about a topic.",
    "find_file": "Find a file or folder on this PC by name (find, locate, where is).",
    "open_found_file": "Open what find_file just found ('open it', 'the second one').",
    # the PC
    "shutdown": "Shut the PC down after minutes (hours x 60; 0 is now).",
    "restart": "Restart the PC after minutes (hours x 60; 0 is now).",
    "cancel_shutdown": "Cancel a planned shutdown or restart.",
    "sleep_pc": "Put the PC to sleep now.",
    "lock_pc": "Lock the PC.",
    "type_into": "Type their exact words into an open app (empty: the one in front), then maybe a key. Doing it now, not a reminder.",
    "press_keys": "Press a key or shortcut (Enter, Tab, Esc, arrows, F-keys, Ctrl+S...) in an open app.",
    "window": "Close, minimize, maximize, restore or snap a window, show the desktop, switch to an open app (empty: the one in front).",
    "volume": "Sound volume: up, down, mute, unmute, or set a percent (up and down: 10 unless said).",
    "open_settings": "Open a Windows Settings page.",
    "tell_status": "The time, the date or the battery, only when they ask for it.",
    "take_screenshot": "Save a screenshot of the screen in Pictures.",
    "empty_recycle_bin": "Empty the Recycle Bin for good.",
    # music
    "play_online": "Play anything on YouTube: a song, artist, genre, podcast, video, trailer, their liked songs. "
                   "query: what to search for.",
    "stop_music": "Stop the music or video.",
    "pause_music": "Pause what's playing.",
    "resume_music": "Resume what was paused.",
    "next_song": "Skip to the next song or video.",
    "previous_track": "Go back to the previous song.",
    # time
    "set_timer": "A countdown timer (hours x 60 as minutes); label: what it's for.",
    "set_reminder": "Remind them at a time (time 24-hour, 15:00 for 3 pm; day) or in_minutes. "
                    "text: what to remind, in a few words.",
    "list_reminders": "Say which timers and reminders are set.",
    "cancel_reminder": "Cancel a timer or reminder; which: words from it, 'timer' or 'all'.",
    "notify_when_done": "Tell them when an app's work finishes ('tell me when VS Code is done'); "
                        "target_text: words to wait for.",
    "cancel_watch": "Stop a notify_when_done watch (no app_name: all of them).",
    # memory
    "remember": "Remember a fact about them for good when they ask ('remember my sister is Priya'), "
                "in their words. Not a reminder.",
    "what_you_know": "Say what you remember about them: their name, their people, their life.",
    "forget": "Forget something you remembered: 'that', 'everything' or the thing.",
    "open_chat": "Open your chat window so they can type to you ('let's chat' is just talk).",
    "day_recap": "Recap what they did today.",
    "todo": "Their to-do list: add, list, done, clear. Not a reminder at a time.",
    # mail and calendar
    "compose_mail": "Write an email draft in their mail app for them to send; a short subject and body from their words.",
    "check_mail": "How many unread emails, and who they're from.",
    "read_mail": "Read their newest email, maybe from someone or about something.",
    "reply_mail": "Reply to the email you just read, from their words.",
    "send_mail": "Send an email from Gmail: a short subject and the message from their words. A draft is compose_mail.",
    "calendar_events": "What's on their calendar on a day (today, tomorrow, a weekday, YYYY-MM-DD).",
    "calendar_add": "Add a calendar event: title, day, time (24-hour HH:MM), minutes long.",
    "calendar_move": "Move a calendar event, found by day, time or title, to new_day and new_time (24-hour).",
    "calendar_cancel": "Delete a calendar event, found by day, time or title.",
    # code
    "explain_code": "Explain code: source 'clipboard' (this, what I copied) or the file they name.",
    "fix_code": "Fix code: source 'clipboard' (fix this, debug this, why doesn't this work) or the file they name.",
    "write_code": "Write new code they ask for (a script, a function, a page) from their words; "
                  "language if named. A poem or message isn't code.",
    "open_in_coding_tool": "Open a coding tool, maybe with a project, file and line ('open Perch in Qoder', "
                           "'docs/archive/plan-v1.md in VS Code at line 40'). Always this for Qoder, Freebuff and Antigravity.",
    "tell_coding_agent": "Give a coding agent a task in their words ('tell Qoder to fix the tests in Perch').",
    "what_did_it_change": "Say what changed in a project since a coding agent's task.",
    "check_repos": "Check their Git repos against GitHub: unpushed, behind, uncommitted.",
    # plugins
    "discord_voice": "Mute, unmute or deafen them in a Discord call.",
    "open_discord": "Open Discord, or a saved server or channel.",
    "spotify_search": "Search Spotify. Playing something is play_online.",
    "whats_playing": "Say which song is playing in Spotify.",
    "open_whatsapp": "Open WhatsApp.",
    "whatsapp_message": "Send a WhatsApp message.",
}

FALLBACK_CHARS = 160
_SENTENCE = re.compile(r"(?<=[.!?])\s")


def brief(tool) -> str:
    """The tool's short line text: its BRIEF, or the first sentence of its description."""
    if tool.name in BRIEF:
        return BRIEF[tool.name]
    first = _SENTENCE.split(" ".join(str(tool.description).split()), maxsplit=1)[0]
    return first[:FALLBACK_CHARS]


LONG_ENUM = 12          # more choices than this are shown in part (the model writes against the schema)
LONG_ENUM_SHOWN = 5


def _kind(prop: dict) -> str:
    """Only what the model can't tell from the name: the choices, a number's range, a list."""
    if "enum" in prop:
        choices = [str(v) for v in prop["enum"]]
        if len(choices) > LONG_ENUM:              # the hands' 34 keys: the schema still holds every one
            return "|".join(choices[:LONG_ENUM_SHOWN]) + f"|... ({len(choices)} in all)"
        return "|".join(choices)
    kind = prop.get("type")
    if kind == "integer":
        low, high = prop.get("minimum"), prop.get("maximum")
        if low is not None and high is not None:
            return f"{low}-{high}"
        return "number"
    if kind == "array":
        return "list"
    if kind == "boolean":
        return "true|false"
    return ""


def short_args(schema: dict) -> str:
    """'url*, browser (chrome|edge|firefox)': names, `*` when required, and choices or ranges."""
    props = schema.get("properties", {})
    if not props:
        return "none"
    required = set(schema.get("required", ()))
    parts = []
    for name, prop in props.items():
        kind = _kind(prop)
        parts.append(f"{name}{'*' if name in required else ''}{f' ({kind})' if kind else ''}")
    return ", ".join(parts)


def lines(registry) -> str:
    """One short line per tool, in the registry's order."""
    return "\n".join(f"- {t.name}: {brief(t)} args: {short_args(t.args_schema)}" for t in registry)
