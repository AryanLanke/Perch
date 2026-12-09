"""The MCP server over in-memory streams: no process, no network (docs/archive/plan-v1.md W8 step 1)."""

import io
import json

import pytest

from red import __version__, mcp_server
from red import scheduler as sched_mod
from red.mcp_server import Server
from red.tools.base import Tool, ToolError, ToolRegistry


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("RED_HOME", str(tmp_path))
    monkeypatch.setattr(sched_mod, "_default", None)   # this test's RED_HOME gets its own scheduler
    return tmp_path


def ask(server, message):
    return server.answer(json.dumps(message))


def request(method, params=None, id=1):
    message = {"jsonrpc": "2.0", "id": id, "method": method}
    if params is not None:
        message["params"] = params
    return message


def call(name, arguments=None, id=1):
    params = {"name": name}
    if arguments is not None:
        params["arguments"] = arguments
    return request("tools/call", params, id)


class Boom(Tool):
    """A tool that fails in a way Milo didn't plan for (not a ToolError)."""

    name = "tell_status"
    description = "Explodes."
    args_schema = {"type": "object", "properties": {}, "additionalProperties": False}

    def run(self) -> str:
        raise RuntimeError("something inside broke")


# --- the handshake -------------------------------------------------------------

def test_initialize_handshake(home):
    server = Server(home=home)
    reply = ask(server, request("initialize", {"protocolVersion": "2025-03-26",
                                               "capabilities": {},
                                               "clientInfo": {"name": "test", "version": "1"}}))
    assert reply["jsonrpc"] == "2.0" and reply["id"] == 1
    assert reply["result"]["protocolVersion"] == "2025-03-26"          # echoed
    assert reply["result"]["serverInfo"] == {"name": "red", "version": __version__}
    assert reply["result"]["capabilities"] == {"tools": {}}


def test_initialize_without_a_protocol_version_gets_the_default(home):
    reply = ask(Server(home=home), request("initialize", {}))
    assert reply["result"]["protocolVersion"] == mcp_server.DEFAULT_PROTOCOL


def test_initialized_is_a_notification_with_no_reply(home):
    server = Server(home=home)
    assert server.answer(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"})) is None


def test_ping(home):
    assert ask(Server(home=home), request("ping"))["result"] == {}


# --- which tools ---------------------------------------------------------------

def test_tools_list_is_exactly_the_safe_allowlist(home):
    listed = ask(Server(home=home), request("tools/list"))["result"]["tools"]
    names = [tool["name"] for tool in listed]
    assert sorted(names) == sorted(mcp_server.ALLOWED)
    assert "forget" not in names                 # destructive
    for tool in listed:
        assert tool["description"]
        assert tool["inputSchema"]["type"] == "object"


def test_a_destructive_tool_is_left_out_even_if_it_is_allowlisted(home):
    class Destructive(Boom):
        destructive = True

    server = Server(registry=ToolRegistry([Destructive()]), home=home)
    assert server.tools == {}
    assert ask(server, request("tools/list"))["result"]["tools"] == []


def test_tools_outside_the_allowlist_are_left_out(home):
    from red.tools.quick import LockPC
    server = Server(registry=ToolRegistry([LockPC(lock=lambda: None)]), home=home)
    assert server.tools == {}


# --- running a tool ------------------------------------------------------------

def test_tools_call_set_timer_writes_the_shared_file(home):
    server = Server(home=home)
    reply = ask(server, call("set_timer", {"minutes": 5}))
    assert reply["result"]["isError"] is False
    assert reply["result"]["content"][0]["type"] == "text"
    assert "5 minutes" in reply["result"]["content"][0]["text"]
    saved = json.loads((home / "data" / "reminders.json").read_text(encoding="utf-8"))
    assert saved["reminders"][0]["text"] == "Your 5 minute timer is done."

    listing = ask(server, call("list_reminders", {}))
    assert "the 5 minute timer" in listing["result"]["content"][0]["text"]


def test_a_tool_error_is_an_error_result_not_a_crash(home):
    reply = ask(Server(home=home), call("set_timer", {"minutes": 0}))
    assert "error" not in reply
    assert reply["result"]["isError"] is True
    assert reply["result"]["content"][0]["text"] == "How long should the timer be?"


def test_an_unexpected_failure_is_a_short_error_and_a_logged_traceback(home):
    server = Server(registry=ToolRegistry([Boom()]), home=home)
    reply = ask(server, call("tell_status", {}))
    assert "error" not in reply
    assert reply["result"]["isError"] is True
    assert "tell_status failed" in reply["result"]["content"][0]["text"]
    assert "RuntimeError" not in reply["result"]["content"][0]["text"]   # the traceback is in the log


def test_remember_uses_the_shared_memory(home):
    reply = ask(Server(home=home), call("remember", {"fact": "my sister is Priya"}))
    assert reply["result"]["isError"] is False
    assert "remember" in reply["result"]["content"][0]["text"]


# --- the model is only started when a question needs it ------------------------

class FakeLLM:
    """Just enough of OllamaClient for ask_model: one JSON answer."""

    def __init__(self):
        self.prompts = []

    def complete_json(self, system, user, schema):
        self.prompts.append(user)
        return json.dumps({"answer": "Your sister is Priya."})


def test_no_model_starts_for_the_list_or_a_summary(home):
    made = []

    def factory():
        made.append(FakeLLM())
        return made[-1]

    server = Server(home=home, llm_factory=factory)
    ask(server, request("tools/list"))
    ask(server, call("remember", {"fact": "my sister is Priya"}))
    summary = ask(server, call("what_you_know", {}))     # everything: no model needed
    assert summary["result"]["isError"] is False
    assert "Priya" in summary["result"]["content"][0]["text"]
    assert made == []


def test_a_specific_question_starts_the_model_once(home):
    made = []

    def factory():
        made.append(FakeLLM())
        return made[-1]

    server = Server(home=home, llm_factory=factory)
    ask(server, call("remember", {"fact": "my sister is Priya"}))
    assert made == []
    reply = ask(server, call("what_you_know", {"question": "what's my sister's name"}))
    assert reply["result"]["isError"] is False
    assert reply["result"]["content"][0]["text"] == "Your sister is Priya."
    assert len(made) == 1
    ask(server, call("what_you_know", {"question": "what's my sister's name"}))
    assert len(made) == 1                      # the client is kept, not started again


# --- bad input -----------------------------------------------------------------

@pytest.mark.parametrize("arguments", [{"minutes": "ten"}, {"minutes": -1}, {"nonsense": 1}])
def test_bad_arguments_are_rejected_with_32602(home, arguments):
    server = Server(home=home)
    reply = ask(server, call("set_timer", arguments))
    assert reply["error"]["code"] == -32602
    assert "set_timer" in reply["error"]["message"]
    assert not (home / "data" / "reminders.json").exists()


def test_a_missing_name_and_arguments_that_are_not_an_object(home):
    server = Server(home=home)
    assert ask(server, request("tools/call", {"arguments": {}}))["error"]["code"] == -32602
    assert ask(server, request("tools/call", {"name": "set_timer", "arguments": [5]}))["error"]["code"] == -32602


def test_an_unknown_tool_is_refused(home):
    reply = ask(Server(home=home), call("shutdown", {}))
    assert reply["error"]["code"] == -32602
    assert "Unknown tool: shutdown" in reply["error"]["message"]


def test_an_unknown_method_is_32601(home):
    reply = ask(Server(home=home), request("resources/list"))
    assert reply["error"]["code"] == -32601


def test_bad_json_is_32700(home):
    reply = Server(home=home).answer("{not json")
    assert reply["error"]["code"] == -32700 and reply["id"] is None


# --- the stream ----------------------------------------------------------------

def test_only_json_rpc_lines_go_to_stdout(home):
    server = Server(home=home)
    lines = [
        json.dumps(request("initialize", {"protocolVersion": "2025-06-18"})),
        "this is not json",
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        json.dumps(request("nope/nope")),
        json.dumps(call("set_timer", {"minutes": 1})),
    ]
    out = io.StringIO()
    assert server.serve(io.StringIO("\n".join(lines) + "\n"), out) == 0
    written = out.getvalue().splitlines()
    assert len(written) == 4                     # the notification wrote nothing
    for line in written:
        message = json.loads(line)               # every line parses
        assert message["jsonrpc"] == "2.0" and "id" in message


def test_stdin_ending_quietly_ends_the_server(home):
    out = io.StringIO()
    assert Server(home=home).serve(io.StringIO(""), out) == 0
    assert out.getvalue() == ""


# --- the command ---------------------------------------------------------------

def test_the_command_logs_to_a_file_and_keeps_stdout_clean(home, monkeypatch):
    import sys
    stdin = io.StringIO(json.dumps(request("ping")) + "\n")
    stdout = io.StringIO()
    monkeypatch.setattr(sys, "stdin", stdin)
    monkeypatch.setattr(sys, "stdout", stdout)
    assert mcp_server.main(registry=ToolRegistry([])) == 0
    assert json.loads(stdout.getvalue().strip())["result"] == {}
    logged = (home / "logs" / "mcp.log").read_text(encoding="utf-8")
    assert "MCP server ready" in logged


def test_python_m_red_mcp_starts_no_model(monkeypatch, tmp_path):
    from red import __main__ as cli
    monkeypatch.setenv("RED_HOME", str(tmp_path))
    seen = []
    monkeypatch.setattr(mcp_server, "main", lambda: seen.append("mcp") or 0)

    def no_model(settings):
        raise AssertionError("mcp must not start the model")
    monkeypatch.setattr(cli, "connect", no_model)
    assert cli.main(["mcp"]) == 0 and seen == ["mcp"]
