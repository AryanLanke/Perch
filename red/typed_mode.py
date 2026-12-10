"""The typed loop: read a line, route it, run it, print what happened."""

from __future__ import annotations

import logging
from typing import Callable
from . import companions
from .chat import Chat
from .executor import Executor
from .llm import LLMError
from .router import RouteError, Router
from .smalltalk import dismissal_reply, is_filler, quick_reply
from .voice_common import CONTEXT_LINES


# --------------------------------------------------------------------------
# Typed mode
# --------------------------------------------------------------------------

def _show(router: Router, command: str) -> None:
    try:
        route = router.route(command)
    except (RouteError, LLMError) as e:
        print(f"  error: {e}")
        return
    print(f"  {route.to_json()}")
    if route.destructive:
        print("  (destructive: will ask for confirmation)")
    logging.getLogger("red.commands").info("%r -> %s", command, route.to_json())


def _run(router: Router, executor: Executor, command: str, chat: Chat | None = None) -> None:
    if is_filler(command):
        print("  (nothing to do)")
        return
    named = chat.take_name(command) if chat is not None else None   # "call me Ari" (red/memory.py)
    if named is not None:
        print(f"  Perch: {named}")
        return
    switched = companions.handle_switch(command)           # "switch to Remy"
    if switched is not None:
        print(f"  {switched}")
        if chat is not None:
            chat.remember(command, switched)
        return
    quick = dismissal_reply(command) or quick_reply(command, name=chat.user_name() if chat else None)
    if quick is not None:
        logging.getLogger("red.commands").info("%r -> small talk", command)
        print(f"  Perch: {quick}")
        if chat is not None:
            chat.remember(command, quick)
        return
    try:
        steps = router.route_many(command, context=chat.history(CONTEXT_LINES) if chat else "")
    except (RouteError, LLMError) as e:
        print(f"  Sorry, I didn't get that. ({e})")
        return
    if len(steps) > 1:
        replies = []
        for part, step in steps:
            logging.getLogger("red.commands").info("%r -> %s", part, step.to_json())
            print(f"  -> {step.to_json()}")
            replies.append((part, executor.execute(part, step), executor.last_status))
            executor.finish()
            if replies[-1][2] in ("error", "cancelled"):
                break
        print(f"  Perch: {steps_reply(replies, len(steps))}")
        return
    route = steps[0][1]
    logging.getLogger("red.commands").info("%r -> %s", command, route.to_json())
    if not route.is_none:
        print(f"  -> {route.to_json()}")
    talk = (lambda said, fallback: chat.reply(said, fallback=fallback)) if chat else None
    reply = executor.execute(command, route, talk=talk)
    executor.finish()
    if chat is not None and not route.is_none:
        chat.remember(command, reply)
    print(f"  Perch: {reply}")
    if executor.last_details:
        for line in executor.last_details.splitlines():
            print(f"       {line}")


def steps_reply(done: list[tuple[str, str, str]], total: int) -> str:
    """One reply for several commands: each step's reply, or where it stopped and why.

    done is [(the words, the reply, the status)] for the steps that ran, in order.
    """
    said = [reply.strip() for _, reply, status in done if status not in ("error", "cancelled")]
    if done and done[-1][2] in ("error", "cancelled"):
        part, reply, status = done[-1]
        step = len(done)
        if status == "cancelled":
            said.append(f"I stopped at step {step}, {part}, so I didn't do the rest."
                        if step < total else f"I didn't do step {step}, {part}.")
        else:
            rest = " I stopped there." if step < total else ""
            said.append(f"Step {step}, {part}, didn't work: {reply.strip()}{rest}")
    return " ".join(s if s.endswith((".", "!", "?")) else s + "." for s in said)


def bind_conversation(registry, chat: Chat) -> None:
    """Give tools that answer questions the conversation, so "it" and "that" make sense."""
    for tool in registry:
        bind = getattr(tool, "bind_context", None)
        if callable(bind):
            bind(chat.history)
        bind = getattr(tool, "bind_memory", None)        # remember, what_you_know, forget
        if callable(bind) and getattr(chat, "memory", None) is not None:
            bind(chat.memory)


def _typed_loop(handle: Callable[[str], None], banner: str) -> None:
    print(banner)
    while True:
        try:
            command = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if command.lower() in {"quit", "exit"}:
            break
        if command:
            handle(command)
