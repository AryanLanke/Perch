"""Entry point.

    python -m red                          voice: press Ctrl+Alt+R or say "Hey Perch", then speak
    python -m red --typed                  type commands instead of speaking
    python -m red --dry-run                type commands, only show the tool calls
    python -m red setup                    download the LLM backend, the model and the voice models
    python -m red doctor                   check that everything Perch needs is in place
    python -m red mcp                      an MCP server over stdio, for another app to use Perch's tools
    python -m red app                      open the setup and settings window
    python -m red voice-setup              say "Hey Perch" a few times so Perch learns your voice
    python -m red wake-test                see what the wake word hears from your microphone
    python -m red wake-test --record       record your own "Hey Perch" takes (about 5 minutes)
    python -m red wake-test --replay       score the wake word on those recordings, offline
    python -m red wake-test --learn        learn how Whisper hears your "Hey Perch" from them
    python -m red background               run Perch with no window (closing PowerShell won't stop it)
    python -m red hotkey                   watch Ctrl+Alt+R and start Perch when it isn't running
    python -m red stop                     stop the hidden Perch; status says whether it runs
    python -m red startup on|off           start Perch when you sign in, or stop doing that
    python -m red google-login             optional: let Perch use your Gmail, Calendar and Contacts
    python -m red google-logout            sign Perch out of Google again
    python -m red route "open Downloads"   show the tool call for one command (never runs it)
    python -m red run "open Downloads"     run one typed command

Destructive actions (shutdown, restart) always ask first: aloud in voice
mode, typed in typed mode.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import threading

from .confirm import typed_ask
from .config import Settings, load_settings
from .executor import Executor
from .llm import LLMError, connect, keep_ollama_alive
from .logs import configure as configure_logs
from .router import Router
from .chat import make_chat
from .tools import default_registry

from .typed_mode import (  # noqa: F401 - still read from here by the tests and other modules
    _run, _show, _typed_loop, bind_conversation, steps_reply
)
from .voice_common import (  # noqa: F401 - still read from here by the tests and other modules
    CONTEXT_LINES, STARTED, Timing, asks_back, since_start, talk_only
)
from .voice_load import (  # noqa: F401 - still read from here by the tests and other modules
    START_TIMEOUT_SECONDS, SpeechLoad, Voice, _conversation_sound, load_voice, make_speaker, pretty_hotkey,
    pretty_wakeword, vocabulary
)
from .model_keep import (  # noqa: F401 - still read from here by the tests and other modules
    KEEP_WARM_SECONDS, RESUME_CHECK_SECONDS, _keep_alive_is_zero, _model_hold, _print_reminder, attach_reminders,
    keep_model_warm
)
from .setup_cmds import (  # noqa: F401 - still read from here by the tests and other modules
    EXAMPLE_ALLOWLIST, EXAMPLE_CONTACTS, EXAMPLE_ENV, EXAMPLE_REPOS, REPO_ROOT, _check_allowlist, _google_command,
    _install_examples, _setup_model, _setup_web_search, with_settings
)
from .voice_app import (  # noqa: F401 - still read from here by the tests and other modules
    CACHE_CHECK_SECONDS, LATER_WAIT_SECONDS, MAX_FOLLOW_UPS, VoiceApp
)
from .voice_ears import (  # noqa: F401
    CONTEXT_SECONDS, DEBATE_FOLLOW_UP_SECONDS, SHORT_REPLY_SILENCE, UNSURE_ANSWER_SECONDS, _SWITCH_WORD
)
from .voice_exchange import FOLLOW_UP_QUESTIONS, INFO_TOOLS, PRIME_EVERY_SECONDS, _JUST_NO  # noqa: F401


log = logging.getLogger("red")
VOICE_HELP = ("Voice needs the voice packages. Install them with "
              "'pip install -r requirements.txt', or use 'python -m red --typed'.")


def _voice_mode(settings: Settings, router: Router, registry, light=None,
                speech: SpeechLoad | None = None) -> int:
    from .overlay import run_with_overlay

    print("Loading speech models...", file=sys.stderr)
    speech = speech or SpeechLoad(settings, load_voice).start()
    try:
        voice = speech.result()
        log.info("Startup: speech models loaded (Whisper %.1f s, voice %.1f s, side by side, with Ollama), "
                 "%.1f s after Perch started", speech.times.get("whisper", 0.0), speech.times.get("voice", 0.0),
                 since_start())
    except ImportError as e:
        print(f"error: {VOICE_HELP} ({e})", file=sys.stderr)
        return 2
    except Exception as e:  # noqa: BLE001 - missing files, broken download
        print(f"error: couldn't load the voice models: {e}. Run 'python -m red setup'.",
              file=sys.stderr)
        return 2
    print(f"Whisper is on {voice.transcriber.device} ({voice.transcriber.compute_type}).",
          file=sys.stderr)

    stop = threading.Event()
    apps: list[VoiceApp] = []
    one_call = getattr(settings, "one_call", False)
    if one_call:
        from .understand import reserve_context
        reserve_context(router.llm, router)       # before the model loads: a new size would load it again
    hold = _model_hold(settings, router.llm, light)     # the model leaves memory when it isn't needed
    if not _keep_alive_is_zero(settings.llm_keep_alive):
        # With the one call, VoiceApp primes its own prompt (_keep_cache); the router's would only replace it.
        keep_model_warm(router.llm, stop, prime=None if one_call else (lambda: router.route("hello")),
                        wanted=hold.wanted if hold is not None else None)

    def worker(overlay) -> None:
        app = VoiceApp(settings, router, registry, voice, overlay,
                       log_path=settings.command_log_path, attach=attach_reminders)
        if hold is not None:
            app.use_hold(hold)
        apps.append(app)
        attach = getattr(overlay, "attach_speaker", None)      # the companion's mouth follows the voice
        if attach is not None:
            try:
                attach(voice.speaker)
                overlay.on_click = lambda: app.chat_window.show() if getattr(app, "chat_window", None) else None
                from .avatar import mic_control
                overlay.on_mic = mic_control(lambda: app.listener)       # "Microphone off" in the menu
                from .avatar.wiring import wire_menu
                wire_menu(overlay, app)                                  # talk, reminders, tasks, music...
            except Exception:  # noqa: BLE001 - the companion is only a display
                log.exception("Couldn't connect the companion to the voice")
        from . import power

        def let_go() -> None:            # before Windows shuts down (red/power.py, A2h)
            app.let_go()
            stop.set()                   # the worker returns, the window closes, Perch quits on purpose
        power.let_go = let_go
        app.run(stop)

    from . import power
    try:
        code = run_with_overlay(worker, style=settings.overlay, settings=settings)
    except KeyboardInterrupt:
        code = 130
    finally:
        power.let_go = None
    if code in (0, 130):
        # "Quit Perch" or Ctrl+C: on purpose, so the watchdog must not take it for a crash.
        from .background import release_pid
        try:
            release_pid(settings.home)
        except OSError:
            log.exception("Couldn't remove red.pid")
    stop.set()
    for app in apps:
        app.shutdown()
    print("\nBye.")
    return 0 if code in (0, 130) else code


def _setup_voice(settings: Settings) -> int:
    """Download and verify the Whisper, Piper and wake word models."""
    try:
        from .listener import download_wakeword
        voice = load_voice(settings)
    except ImportError as e:
        print(f"Skipping the voice models: {VOICE_HELP} ({e})")
        return 1
    print(f"Voice models go in {settings.models_dir}")
    voice.transcriber.download(stand_in=True)      # turbo also gets small.en, for a GPU that can't run it
    voice.speaker.download()
    if settings.wakeword:
        try:
            download_wakeword(settings.models_dir / "wakeword", settings.wakeword)
        except Exception as e:  # noqa: BLE001 - e.g. a name this version doesn't know yet
            log.warning("Wake word %r unavailable: %s", settings.wakeword, e)
            print(f"The wake word \"{pretty_wakeword(settings.wakeword)}\" isn't available yet, "
                  "so Perch will use the hotkey. Details are in red.log.")
    print("Voice models are downloaded and verified.")
    return 0


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="red")
    parser.add_argument("--home", metavar="FOLDER",
                        help="use this RED_HOME for this run (the sign-in shortcut uses it)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--typed", action="store_true", help="type commands instead of speaking")
    mode.add_argument("--dry-run", action="store_true",
                      help="type commands and only show the tool call for each, never run it")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("setup", help="download the LLM backend, the model and the voice models")
    sub.add_parser("doctor", help="check that everything Perch needs is in place")
    sub.add_parser("mcp", help="an MCP server over stdio, for another app to use Perch's tools (JSON-RPC on stdin/stdout)")
    sub.add_parser("app", help="open the setup and settings window")
    p_wake = sub.add_parser("wake-test", help="see what the wake word hears from your microphone")
    wake_mode = p_wake.add_mutually_exclusive_group()
    wake_mode.add_argument("--record", action="store_true",
                           help="record your own \"Hey Perch\" takes and normal talk (about 5 minutes)")
    wake_mode.add_argument("--replay", action="store_true",
                           help="score the wake word on those recordings, offline")
    wake_mode.add_argument("--learn", action="store_true",
                           help="learn how Whisper hears your \"Hey Perch\" from those recordings")
    sub.add_parser("voice-setup", help="say \"Hey Perch\" a few times so Perch learns your voice")
    sub.add_parser("google-login", help="optional: let Perch use your Gmail, Calendar and Contacts")
    sub.add_parser("google-logout", help="sign Perch out of Google")
    for name, text in (("background", "run Perch with no window"),
                       ("hotkey", "watch for Ctrl+Alt+R and start Perch when it isn't running"),
                       ("stop", "stop the hidden Perch"), ("status", "is the hidden Perch running?")):
        sub.add_parser(name, help=text)
    p_plugins = sub.add_parser("plugins", help="list plugins, or turn one on or off")
    p_plugins.add_argument("action", nargs="*", metavar="list | on NAME | off NAME")
    p_startup = sub.add_parser("startup", help="start Perch when you sign in: on, off, or show")
    p_startup.add_argument("action", nargs="?", choices=("on", "off"))
    p_nightly = sub.add_parser("nightly", help="the nightly self-test: on, off, run, or show",
                               add_help=False)
    p_nightly.add_argument("rest", nargs=argparse.REMAINDER)
    p_route = sub.add_parser("route", help="show the tool call for one command")
    p_route.add_argument("text", nargs="+")
    p_run = sub.add_parser("run", help="run one typed command")
    p_run.add_argument("text", nargs="+")
    sub.add_parser("score", help="the Perch Score: replay the real sentences and measure (--offline, --big, --persona)")
    sub.add_parser("bench", help="how fast this PC is, and Perch's tier (--hide-gpu, --apply, --lite-run)")
    sub.add_parser("footprint", help="what Perch uses of the PC now: RAM, committed memory, VRAM, CPU (--json)")
    return parser


def _utility_command(args, settings) -> int | None:
    """The commands that need Perch's settings but not the language model (wake-test, voice-setup,
    background and friends, plugins, startup, nightly, Google sign-in). None: not one of them."""
    if args.cmd == "wake-test":
        configure_logs(settings.logs_dir / "red.log")
        from .wake_test import main as wake_test_main
        return wake_test_main(settings, "record" if args.record else "replay" if args.replay
                              else "learn" if args.learn else "live")
    if args.cmd == "voice-setup":
        configure_logs(settings.logs_dir / "red.log")
        from .voice_setup import main as voice_setup_main
        return voice_setup_main(settings)
    if args.cmd in ("background", "hotkey", "stop", "status"):
        if args.cmd == "hotkey":         # the watchdog's restarts go to red.log
            configure_logs(settings.logs_dir / "red.log")
        from .background import main as background_main
        return background_main(args.cmd, settings.home, hotkey=settings.hotkey)
    if args.cmd == "plugins":
        from .plugins import main as plugins_main
        return plugins_main(settings.home, args.action)
    if args.cmd == "startup":
        from .startup import main as startup_main
        return startup_main(args.action, settings.home)
    if args.cmd == "nightly":
        from .nightly import main as nightly_main
        return nightly_main(args.rest, settings.home)
    if args.cmd in ("google-login", "google-logout"):
        return _google_command(args.cmd, settings)
    return None


_VOICE_GUARD = None        # red/single.py: held while this is the voice Perch (Windows lets it go at exit)


def _claim_the_voice(settings) -> bool:
    """Become the one voice Perch, or say another one already is and stop (red/single.py). Two Perches
    both answer and cut across each other."""
    global _VOICE_GUARD
    from . import single
    guard = single.take()
    if guard is None:
        log.info("Perch is already running; this second start stops here.")
        print("Perch is already running. Say \"Hey Perch\" or press the hotkey to talk to it.", file=sys.stderr)
        from .background import release_pid
        release_pid(settings.home)            # red.pid naming this start must not make the watchdog retry
        return False
    _VOICE_GUARD = guard
    return True


def _run_with_model(args, settings) -> int:
    """Everything that talks to the language model: setup, route, run, dry-run, typed and the voice mode."""
    configure_logs(settings.logs_dir / "red.log")
    if args.cmd is None and not args.dry_run and not args.typed and not _claim_the_voice(settings):
        return 0
    if args.cmd == "setup":
        settings.ensure_dirs()
        settings = _setup_model(settings)
        _install_examples(settings)
    _check_allowlist(settings)

    speech = None
    if args.cmd is None and not args.dry_run and not args.typed:
        speech = SpeechLoad(settings, load_voice).start()      # the voice mode's ears and voice load while Ollama starts
    print("Starting the local model...", file=sys.stderr)
    try:
        llm, server = connect(settings)
    except LLMError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    server = keep_ollama_alive(settings, llm, server)   # a stuck Ollama of Perch's own starts again
    web = light_watch = None
    if args.cmd is None and not args.dry_run:
        # Light on the PC (red/light.py): the runner's copy of the model file goes back after a load.
        from .llm import OllamaKeeper
        if isinstance(server, OllamaKeeper):
            from .light import watch as light_on_the_pc
            light_watch = light_on_the_pc(server)
        # Voice, background and typed mode: Perch's own SearXNG, started in the
        # background so it never slows Perch's start (red/searxng.py).
        from .searxng import WebSearch
        web = WebSearch(settings)
        web.begin()
    try:
        if args.cmd == "setup":
            print(f"Ready: {type(llm).__name__} with model {settings.llm_model}")
            if server:
                server.stop()
                server = None
            code = _setup_voice(settings)
            _setup_web_search(settings)
            return code
        registry = default_registry()
        router = Router(registry, llm)
        if args.cmd == "route":
            _show(router, " ".join(args.text))
            return 0
        executor = Executor(registry, ask=typed_ask, log_path=settings.command_log_path)
        if args.cmd == "run":
            (_show if args.dry_run else lambda r, c: _run(r, executor, c))(router, " ".join(args.text))
            return 0
        if args.dry_run:
            _typed_loop(lambda c: _show(router, c), "Perch (dry run). Type a command, or 'quit'.")
            return 0
        if args.typed:
            reminders = attach_reminders(_print_reminder)
            chat = make_chat(router.llm, settings)
            bind_conversation(registry, chat)
            try:
                _typed_loop(lambda c: _run(router, executor, c, chat), "Perch. Type a command, or 'quit'.")
            finally:
                if reminders is not None and reminders.on_due is _print_reminder:
                    reminders.on_due = None
            return 0
        return _voice_mode(settings, router, registry, light=light_watch, speech=speech)
    finally:
        if light_watch is not None:
            light_watch.stop()
        if web is not None:
            web.stop()
        if server:
            server.stop()



def main(argv: list[str] | None = None) -> int:
    given = sys.argv[1:] if argv is None else list(argv)
    if given[:1] == ["score"]:                 # the Perch Score has options of its own (red/score.py)
        from .score import main as score_main
        return score_main(given[1:])
    if given[:1] == ["bench"]:                 # the tier benchmark has options of its own (red/bench.py)
        from .bench import main as bench_main
        return bench_main(given[1:])
    if given[:1] == ["footprint"]:             # what Perch uses of the PC (red/footprint.py)
        from .footprint import main as footprint_main
        return footprint_main(given[1:])
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.home:
        os.environ["RED_HOME"] = args.home   # this process only

    if args.cmd == "doctor":
        from .doctor import main as doctor_main
        return doctor_main()        # only looks: starts nothing, records nothing

    if args.cmd == "mcp":
        from .mcp_server import main as mcp_main
        return mcp_main()           # stdout is the protocol: no model, no voice, no Qt

    if args.cmd == "app":
        from . import app as app_mod
        return app_mod.main(load_settings())

    settings = load_settings()
    settings.ensure_dirs()
    code = _utility_command(args, settings)
    if code is not None:
        return code
    return _run_with_model(args, settings)

if __name__ == "__main__":
    raise SystemExit(main())