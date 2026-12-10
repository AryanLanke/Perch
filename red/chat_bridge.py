"""What the chat window shows and how a typed line becomes a turn."""

from __future__ import annotations

import logging
import re
import sys
from dataclasses import dataclass
from dataclasses import field


log = logging.getLogger(__name__)


@dataclass
class Line:
    """One thing to show: who said it, the text, and for a draft what Send runs."""
    who: str                              # "you", "red", "details"
    text: str
    action: tuple[str, dict] | None = None   # (tool, args) for a Send button
    action_label: str = "Send"
    extra: dict = field(default_factory=dict)


_YOU = re.compile(r"^You said: (.*)$", re.S)


_RED = re.compile(r"^(?:  )?Perch(?: \((?:reminder|hello)\))?(?: asks)?: (.*)$", re.S)


_DETAIL = re.compile(r"^ {5}(\S.*)$", re.S)


def parse_out(line: str) -> Line | None:
    """A line the voice loop prints, as something to show (None for status lines)."""
    for pattern, who in ((_YOU, "you"), (_RED, "red"), (_DETAIL, "details")):
        m = pattern.match(line)
        if m and m.group(1).strip():
            return Line(who, m.group(1).strip())
    return None


# --- typed turns ------------------------------------------------------------------------

def typed_turn(app, text: str) -> str:
    """Run one typed message like a spoken one (same router, tools, Chat), and return the reply.

    `app` is the running VoiceApp. The reply isn't spoken; confirmations still ask.
    """
    from .smalltalk import is_filler
    main = sys.modules[type(app).__module__]          # red.__main__ (or __main__ under -m)
    text = " ".join(text.split())
    if not text or is_filler(text):
        return ""
    wake = getattr(app, "wake_model", None)
    if callable(wake):
        wake()                          # the model loads now if it was given back (red/light.py)
    busy = isinstance(getattr(app, "_typed_turns", None), int)
    if busy:
        app._typed_turns += 1           # never unloaded while a message runs
    try:
        return _typed_turn(app, main, text)
    finally:
        if busy:
            app._typed_turns -= 1


def _typed_turn(app, main, text: str) -> str:
    from . import companions
    from .executor import run_later
    from .smalltalk import dismissal_reply, quick_reply
    chat, router, executor = app.chat, app.router, app.executor
    with app._turn:
        named = chat.take_name(text)
        if named is not None:
            return named
        switched = companions.handle_switch(text, getattr(getattr(app, "settings", None), "home", None))
        if switched is not None:                                # "switch to Remy"
            chat.remember(text, switched)
            return switched
        quick = dismissal_reply(text) or quick_reply(text, name=chat.user_name())
        if quick is not None:
            chat.remember(text, quick)
            return quick
        try:
            talk_only = getattr(main, "talk_only", None)
            if talk_only is not None and talk_only(text, None, getattr(app, "settings", None)):
                from .router import Router
                steps = [(text, Router.talk_route())]           # plain talk: straight to Chat
            else:
                steps = router.route_many(text, context=chat.history(getattr(main, "CONTEXT_LINES", 6)))
        except Exception as e:  # noqa: BLE001 - RouteError, LLMError
            log.warning("Couldn't route typed %r: %s", text, e)
            return "Sorry, I didn't get that. Could you put it another way?"
        if len(steps) > 1:
            done = []
            for part, route in steps:
                reply = executor.execute(part, route)
                run_later(executor.last_later)
                executor.last_later = None
                done.append((part, reply, executor.last_status))
                if executor.last_status in ("error", "cancelled"):
                    break
                chat.remember(part, reply)
            return main.steps_reply(done, len(steps))
        route = steps[0][1]
        logging.getLogger("red.commands").info("%r (typed) -> %s", text, route.to_json())
        reply = executor.execute(text, route, talk=lambda said, fallback: chat.reply(said, fallback=fallback))
        run_later(executor.last_later)
        executor.last_later = None
        if not route.is_none:
            chat.remember(text, reply)
        details = executor.last_details.strip()
        return f"{reply}\n{details}" if details else reply


def run_action(app, tool: str, args: dict, said: str) -> str:
    """A button in the window (a draft's Send): the tool runs through the Executor, so it asks first."""
    from .router import Route
    with app._turn:
        tool_obj = app.executor.registry.get(tool) if tool in app.executor.registry else None
        destructive = bool(getattr(tool_obj, "destructive", False))
        reply = app.executor.execute(said, Route(tool=tool, args=dict(args), destructive=destructive))
        app.chat.remember(said, reply)
        return reply
