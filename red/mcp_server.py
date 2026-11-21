"""A Model Context Protocol server over stdio: `python -m red mcp` (plan.md W8 step 1).

Another app (an MCP client such as Claude Desktop) starts Red as a child
process and speaks JSON-RPC 2.0 with it: one JSON message per line on stdin,
one reply per line on stdout. Nothing else may be written to stdout, so all
logging goes to RED_HOME\\logs\\mcp.log.

It exposes only the tools in ALLOWED, and only ones that aren't destructive:
timers and reminders, the to-do list, memory, and the time (below). Anything
that opens apps, types, presses keys, sends mail or shuts the PC down is never
here, and neither is `forget`.

No model, no Ollama, no microphone and no Qt start with it. The file stores
are the ones a running Red uses (data\\reminders.json, memory\\todo.json), so a
reminder set here is a reminder Red speaks.
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import Any, TextIO

import jsonschema

from . import __version__
from .tools import default_registry
from .tools.base import Tool, ToolError

log = logging.getLogger(__name__)

DEFAULT_PROTOCOL = "2025-06-18"

# The only tools another app may call. Everything else in Red's registry is left out on purpose:
# opening apps, typing, pressing keys, mail, the window and shutdown tools.
ALLOWED = (
    "set_timer",
    "set_reminder",
    "list_reminders",
    "cancel_reminder",
    "todo",
    "remember",
    "what_you_know",
    "tell_status",
)

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
BAD_PARAMS = -32602
INTERNAL_ERROR = -32603


class Server:
    """The protocol, over any two text streams (tests use io.StringIO)."""

    def __init__(self, registry=None, home: Path | None = None, memory=None):
        if registry is None:
            registry = default_registry(home=home)
        if memory is None and home is not None:
            from .memory import Memory
            memory = Memory(home)
        self.tools: dict[str, Tool] = {}
        for tool in registry:
            if tool.name in ALLOWED and not tool.destructive:
                bind = getattr(tool, "bind_memory", None)
                if callable(bind) and memory is not None:
                    bind(memory)          # remember and what_you_know read RED_HOME\memory
                self.tools[tool.name] = tool

    # --- the loop ---------------------------------------------------------------

    def serve(self, stdin: TextIO, stdout: TextIO) -> int:
        """Answer every line until stdin ends. Never raises for one bad message."""
        for line in stdin:
            line = line.strip()
            if not line:
                continue
            reply = self.answer(line)
            if reply is not None:
                stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
                stdout.flush()
        return 0

    def answer(self, line: str) -> dict[str, Any] | None:
        """One line in, one reply out (None for a notification)."""
        try:
            message = json.loads(line)
        except ValueError:
            log.warning("MCP: not JSON: %r", line[:300])
            return _error(None, PARSE_ERROR, "Parse error")
        if not isinstance(message, dict):
            return _error(None, INVALID_REQUEST, "A message must be a JSON object")
        return self.handle(message)

    def handle(self, message: dict[str, Any]) -> dict[str, Any] | None:
        request_id = message.get("id")
        method = message.get("method")
        if not isinstance(method, str) or not method:
            return _error(request_id if "id" in message else None, INVALID_REQUEST,
                          "Invalid Request: no method")
        params = message.get("params")
        if params is None:
            params = {}
        if not isinstance(params, dict):
            reply = _error(request_id, BAD_PARAMS, "params must be an object")
        else:
            try:
                reply = self.dispatch(method, params, request_id)
            except Exception:  # noqa: BLE001 - one bad call mustn't end the session
                log.exception("MCP: %s failed", method)
                reply = _error(request_id, INTERNAL_ERROR, "Internal error")
        # A notification (no id) never gets a reply, not even an error.
        return reply if "id" in message else None

    def dispatch(self, method: str, params: dict[str, Any],
                 request_id: Any) -> dict[str, Any]:
        if method == "initialize":
            wanted = params.get("protocolVersion")
            return _result(request_id, {
                "protocolVersion": wanted if isinstance(wanted, str) and wanted else DEFAULT_PROTOCOL,
                "serverInfo": {"name": "red", "version": __version__ or "0"},
                "capabilities": {"tools": {}},
            })
        if method == "notifications/initialized":
            return _result(request_id, {})
        if method == "ping":
            return _result(request_id, {})
        if method == "tools/list":
            return _result(request_id, {"tools": [
                {"name": tool.name, "description": tool.description,
                 "inputSchema": tool.args_schema}
                for tool in self.tools.values()
            ]})
        if method == "tools/call":
            return self.call_tool(params, request_id)
        return _error(request_id, METHOD_NOT_FOUND, f"Unknown method: {method}")

    def call_tool(self, params: dict[str, Any], request_id: Any) -> dict[str, Any]:
        name = params.get("name")
        arguments = params.get("arguments")
        if arguments is None:
            arguments = {}
        if not isinstance(name, str) or not name:
            return _error(request_id, BAD_PARAMS, "tools/call needs a tool name")
        if not isinstance(arguments, dict):
            return _error(request_id, BAD_PARAMS, "tools/call needs arguments as an object")
        tool = self.tools.get(name)
        if tool is None:
            return _error(request_id, BAD_PARAMS,
                          f"Unknown tool: {name}. The tools here are {', '.join(self.tools)}.")
        try:
            jsonschema.validate(instance=arguments, schema=tool.args_schema)
        except jsonschema.ValidationError as e:
            first = (e.message or "").splitlines()[0]
            return _error(request_id, BAD_PARAMS, f"Bad arguments for {name}: {first}")
        try:
            text = tool.run(**arguments)
        except ToolError as e:
            return _result(request_id, _text(str(e), is_error=True))
        except Exception:  # noqa: BLE001 - the client gets a short line; the traceback goes to the log
            log.exception("MCP tool %s failed", name)
            return _result(request_id, _text(f"{name} failed. The details are in Red's log.",
                                             is_error=True))
        return _result(request_id, _text(str(text)))


def _text(text: str, is_error: bool = False) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def _result(request_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _log_to(path: Path) -> logging.Handler:
    """Every log line goes to the file: stdout is the protocol."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    return handler


def main(registry=None) -> int:
    """`python -m red mcp`: the server on this process's stdin and stdout."""
    from .config import load_settings
    settings = load_settings()
    handler = _log_to(settings.logs_dir / "mcp.log")
    for stream in (sys.stdin, sys.stdout):
        try:
            stream.reconfigure(encoding="utf-8")     # a pipe's default codepage isn't UTF-8
        except (AttributeError, ValueError):
            pass
    try:
        log.info("MCP server ready for %s", settings.home)
        server = Server(registry=registry, home=settings.home)
        log.info("MCP exposing: %s", ", ".join(server.tools))
        try:
            return server.serve(sys.stdin, sys.stdout)
        except Exception:  # noqa: BLE001 - a broken pipe at quit is still a clean exit
            log.exception("MCP server stopped")
            return 1
    finally:
        log.info("MCP server stopped")
        logging.getLogger().removeHandler(handler)     # let go of the file
        handler.close()
