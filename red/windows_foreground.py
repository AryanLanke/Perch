"""What is in front: classifying the foreground window (game, call, editor, terminal, mail)."""

from __future__ import annotations

from dataclasses import dataclass
from .windows_targets import BROWSERS, Window


DESKTOP_CLASSES = frozenset({"Progman", "WorkerW"})        # the desktop's own windows


SHELL_CLASSES = DESKTOP_CLASSES | {"Shell_TrayWnd", "Shell_SecondaryTrayWnd"}


# --------------------------------------------------------------------------
# What's in front: foreground_app() (docs/archive/plan-v1.md B4)
# --------------------------------------------------------------------------
# Who uses it: the body hides for a game or full screen, the model is unloaded for a game (A2c),
# habits and proactive chat wait out calls and serious work (1a), hands treat a terminal as
# destructive (1f), dictation knows an editor. Only the window's program, title, class and frame
# are read, never its contents. Best effort: a kind that can't be told is "other".

EDITOR_EXES = frozenset({
    "code.exe", "code - insiders.exe", "cursor.exe", "windsurf.exe", "zed.exe", "devenv.exe",
    "pycharm64.exe", "idea64.exe", "webstorm64.exe", "clion64.exe", "rider64.exe", "goland64.exe",
    "phpstorm64.exe", "rustrover64.exe", "studio64.exe", "sublime_text.exe", "notepad++.exe",
    "notepad.exe", "winword.exe", "obsidian.exe", "notion.exe", "typora.exe", "gvim.exe",
    "emacs.exe", "runemacs.exe", "excel.exe", "powerpnt.exe", "onenote.exe", "wordpad.exe",
})


TERMINAL_EXES = frozenset({
    "windowsterminal.exe", "wt.exe", "powershell.exe", "pwsh.exe", "cmd.exe", "conhost.exe",
    "openconsole.exe", "mintty.exe", "alacritty.exe", "wezterm-gui.exe", "putty.exe",
})


CALL_EXES = frozenset({"zoom.exe", "ms-teams.exe", "teams.exe", "skype.exe", "webex.exe",
                       "ciscocollabhost.exe", "slack.exe", "discord.exe", "whatsapp.exe",
                       "telegram.exe", "signal.exe"})


MAIL_EXES = frozenset({"outlook.exe", "olk.exe", "thunderbird.exe", "hxoutlook.exe"})


# Full screen but not a game: a video, slides, a photo, the browser's F11.
NOT_GAMES = BROWSERS | EDITOR_EXES | TERMINAL_EXES | CALL_EXES | MAIL_EXES | frozenset({
    "vlc.exe", "mpc-hc64.exe", "mpc-be64.exe", "potplayermini64.exe", "wmplayer.exe", "video.ui.exe",
    "microsoft.media.player.exe", "photos.exe", "microsoft.photos.exe", "acrord32.exe", "acrobat.exe",
    "spotify.exe", "obs64.exe", "explorer.exe", "applicationframehost.exe", "mspaint.exe",
    "snippingtool.exe", "screenclippinghost.exe", "lockapp.exe",
})


# Where games live: a program under one of these folders is a game, full screen or not.
GAME_FOLDERS = ("\\steamapps\\common\\", "\\epic games\\", "\\xboxgames\\", "\\gog galaxy\\games\\",
                "\\riot games\\", "\\ea games\\", "\\ubisoft game launcher\\games\\", "\\battle.net\\",
                "\\minecraft", "\\roblox\\versions\\", "\\windowsapps\\microsoft.minecraft")


GAME_EXES = frozenset({"javaw.exe"})          # Minecraft Java runs as javaw (checked with the title)


# A call in any window, a browser tab too: Zoom's "Zoom Meeting", a Google Meet tab ("Meet - abc-defg").
CALL_TITLE = ("zoom meeting", "google meet", "meet - ", "meet – ", "whereby", "jitsi meet",
              "webex meeting")


# A call app's window during a call: Teams' "Meeting with ..." / "Call with ...", a Slack huddle.
CALL_APP_TITLES = ("meeting", "call", "huddle", "voice connected", "screen share")


# A mail being written: Outlook's "Untitled - Message (HTML)" (a mail opened in its own window looks
# the same), Thunderbird's "Write: ...". Gmail's compose box inside the page doesn't change the tab's
# title, so only its pop-out ("Compose Mail") and Outlook on the web's "New message" are seen.
MAIL_COMPOSE_TITLE = ("- message (html)", "- message (plain text)", "- message (rich text)",
                      "untitled - message", "write: ")


BROWSER_COMPOSE_TITLE = ("compose mail", "new message")


BROWSER_MAIL = ("gmail", "outlook", "proton mail", "yahoo mail")


@dataclass(frozen=True)
class ForegroundApp:
    """The window in front, sorted into what Perch needs to know."""

    kind: str                # call, mail_compose, game, editor, terminal, full_screen, browser, desktop,
                             # other, or none (nothing, or Perch's own window)
    exe: str = ""            # lower case, e.g. "code.exe"
    title: str = ""
    full_screen: bool = False   # it covers its whole monitor (any kind can be, an editor's F11 too)
    window: Window | None = None

    @property
    def busy(self) -> bool:
        """Not a moment for habits, proactive chat or sounds: a call, a game, or anything full screen."""
        return self.kind in ("call", "game", "full_screen") or self.full_screen


KINDS = ("call", "mail_compose", "game", "editor", "terminal", "full_screen", "browser", "desktop",
         "other", "none")


def covers_monitor(rect: tuple[int, int, int, int] | None,
                   monitor: tuple[int, int, int, int] | None) -> bool:
    if not rect or not monitor:
        return False
    return rect[0] <= monitor[0] and rect[1] <= monitor[1] and rect[2] >= monitor[2] and rect[3] >= monitor[3]


def classify(w: Window | None, *, covers: bool = False, path: str = "",
             mic_busy: bool = False) -> ForegroundApp:
    """Sort the front window: the first that fits of call, mail_compose, game, editor, terminal,
    full_screen, browser, desktop, other. `covers`: the window covers its whole monitor; `path` is the
    program's full path (finds games by their folder); `mic_busy`: another app has the microphone (a
    call app in front is then in a call)."""
    if w is None:
        return ForegroundApp("none")
    exe, title, path = w.exe.lower(), w.title.lower(), (path or "").lower()
    # A maximised browser or editor under a taskbar that hides itself covers the monitor too: that's
    # not full screen. F11, a video and a game are never maximised windows (or are unknown programs).
    full = covers and w.cls not in SHELL_CLASSES and not (w.maximised and exe in NOT_GAMES)

    def made(kind: str) -> ForegroundApp:
        return ForegroundApp(kind, exe, w.title, full, w)

    if w.cls in SHELL_CLASSES:
        return made("desktop")
    browser = exe in BROWSERS
    if (browser or exe in CALL_EXES) and any(t in title for t in CALL_TITLE):
        return made("call")
    if exe in CALL_EXES and (mic_busy or any(t in title for t in CALL_APP_TITLES)):
        return made("call")
    if exe in MAIL_EXES and any(t in title for t in MAIL_COMPOSE_TITLE):
        return made("mail_compose")
    if browser and any(m in title for m in BROWSER_MAIL) and any(t in title for t in BROWSER_COMPOSE_TITLE):
        return made("mail_compose")
    if any(f in path for f in GAME_FOLDERS) or (exe in GAME_EXES and "minecraft" in title):
        return made("game")
    if full and exe and exe not in NOT_GAMES:
        return made("game")
    if exe in EDITOR_EXES:
        return made("editor")
    if exe in TERMINAL_EXES:
        return made("terminal")
    if full:
        return made("full_screen")
    if browser:
        return made("browser")
    return made("other")
