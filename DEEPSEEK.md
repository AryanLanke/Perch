# DEEPSEEK.md: one session for DeepSeek V4.1 Flash

You are a coding agent working on Red, a local voice companion for Windows. This file is your whole brief
for **one session**. Do the one task below, as far as you can get it working and tested, then stop.
You don't need to finish the plan. Doing one thing well is the goal.

## 1. Before you start (read, don't skim)

1. `D:\RED\red\AGENTS.md`: how Red is built, and the rules that come from the design.
2. In `D:\RED\red\plan.md`, read only these sections:
   - "How a session works"
   - "Never do these"
   - "Who owns what"
   - the part **W8** (search for `**W8. MCP`)

   Skip the rest of the plan. It isn't your job today.

## 2. Where to work

PowerShell, from `D:\RED`. Set these in every new shell:

```powershell
$env:RED_HOME = "D:\RED"; $env:QT_QPA_PLATFORM = "offscreen"; $env:QT_QPA_FONTDIR = "C:\Windows\Fonts"
```

Use your own worktree, never `D:\RED\red` and never `D:\RED\worktrees\track-a` or `track-b` (other sessions use them):

```powershell
git -C D:\RED\red fetch
git -C D:\RED\red worktree add D:\RED\worktrees\deepseek -b deepseek origin/main   # first time only
cd D:\RED\worktrees\deepseek
git fetch; git rebase origin/main
```

Python is `D:\RED\.venv\Scripts\python.exe`. Don't install packages: everything you need is already there.

## 3. The task: W8 step 1, the MCP server

Build `python -m red mcp`: a **Model Context Protocol server over stdio**, so another app (an MCP client such as
Claude Desktop) can use some of Red's tools. Plan W8, step 1, says what it is. Here is exactly what to build:

1. **New module `red/mcp_server.py`.** JSON-RPC 2.0, one JSON message per line on stdin/stdout. Hand-rolled:
   **no new dependency.** It handles:
   - `initialize`: reply with `protocolVersion` (echo the client's, or `"2025-06-18"`), `serverInfo`
     (`{"name": "red", "version": <red.__version__ or "0">}`) and `capabilities: {"tools": {}}`.
   - `notifications/initialized`: a notification, so no reply.
   - `tools/list`: each exposed tool as `{"name", "description", "inputSchema"}`. Take the description and
     schema from the tool's own `description` and `args_schema`.
   - `tools/call`: run the tool, and reply `{"content": [{"type": "text", "text": <result>}], "isError": false}`.
     A `ToolError` gives `isError: true` with its message. Anything else gives `isError: true` with a short
     message, and the traceback goes to the log, never to stdout.
   - `ping`: reply `{}`.
   - An unknown method gets JSON-RPC error `-32601`. Bad JSON gets `-32700`. Bad params get `-32602`.
2. **Which tools.** Build an allowlist in the module. Expose only tools that are in it **and** have
   `destructive = False`:
   - `set_timer`, `set_reminder`, `list_reminders`, `cancel_reminder` (`red/tools/reminders.py`)
   - `todo` (`red/plugins/todo/tools.py`)
   - `remember`, `what_you_know` (`red/tools/memory.py`)
   - `tell_status` (`red/tools/quick.py`)

   `forget` is destructive, so it is out. Get the tools from `red.tools.default_registry()`. Validate the
   arguments against `args_schema` with `jsonschema` (already a dependency) before running. **Never** expose
   a tool that opens apps, types, presses keys, sends mail, or shuts down.
3. **The command.** Add `mcp` in `red/__main__.py` the same way `doctor` and `app` are added (an early
   `if args.cmd == "mcp":` before the voice loop starts). It must start **no model, no Ollama, no
   microphone, no Qt**. Logging goes to `RED_HOME\logs\mcp.log`, never to stdout (stdout is the protocol).
4. **Same files as a running Red.** Reminders live in `RED_HOME\data\reminders.json` (`red/scheduler.py`).
   **Check whether a running Red picks up a reminder another process wrote.** Today it reads the file only
   at start. If it doesn't pick it up, make the scheduler re-read the file when its modification time
   changes, in the scheduler's own loop, with a test. If that turns out bigger than an hour, don't do it:
   write it as a question (section 6) and carry on.
5. **Tests: new file `tests/test_mcp_server.py`.** Drive the server with in-memory streams (`io.StringIO`
   or a pipe), never a real process or network:
   - the initialize handshake;
   - `tools/list` holds exactly the allowlisted, non-destructive tools;
   - `tools/call set_timer` works against a temporary `RED_HOME` (`load_settings(tmp_path)` /
     `monkeypatch`, as the other tests do);
   - bad arguments are rejected with `-32602`;
   - an unknown tool, and an unknown method, give errors;
   - a tool that raises gives `isError: true`, not a crash;
   - nothing but JSON-RPC lines is written to stdout.
6. **Docs.** Add one short paragraph to `AGENTS.md` under "Architecture" (what `python -m red mcp` exposes,
   and that destructive tools never are). Add `python -m red mcp` to the Commands block there.

**Leave out W8 step 2 (the MCP client).** It's for a later session.

## 4. Rules you must not break

- **Tests never** open windows, use the microphone or speakers, press real keys, start Ollama, or touch
  the real `D:\RED\memory`, `D:\RED\data` or `D:\RED\config`. Use `tmp_path` and fakes. Copy the patterns in
  `tests/conftest.py` and `tests/fakes.py`.
- **No heavy work.** Don't run `red.sim`, `red score`, `red bench`, or anything that loads the language model,
  Whisper or a voice. You don't need any of them for this task.
- Never edit `D:\RED\config\.env`. Never delete the user's files, memory, recordings or models. Nothing on drive C.
- Never weaken a safety rule or a test to make something pass.
- Don't touch track B's files: `red/avatar/`, `red/app/`, `red/tray.py`, `red/windows.py`, `installer/`,
  `site/`, `docs/`, `README.md`, `CHANGELOG.md`.
- Don't restart the hidden Red (`python -m red stop` / `background`).
- **No Bash heredocs** (`python - <<'EOF'`). Write scripts and commit messages to files with your file tool.
- **Commits:** small, one per working step, `type(scope): what` (for example `feat(mcp): tools/list and
  tools/call over stdio`). Write the message to a file and run `git commit -F <file>`. **No AI attribution:
  no `Co-Authored-By`, and no tool or model names in commit messages.**

## 5. Finishing: get it onto main

When the tests for your part pass:

```powershell
cd D:\RED\worktrees\deepseek
git fetch; git rebase origin/main
D:\RED\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider --basetemp=D:\RED\cache\pytest-tmp-deepseek
git push origin HEAD:main        # only when the whole suite is green
git -C D:\RED\red pull --ff-only
```

- If the push is refused, `git fetch; git rebase origin/main`, rerun the suite, and push again.
  **Never force-push.**
- `tests/test_system_check.py` can fail once from timing in a full run. If it does, rerun it alone, and if
  it passes, carry on.
- If the suite has a failure you didn't cause, don't fix other people's code. Say so in your report.

## 6. Last: update the plan and report

1. In `plan.md`, under **W8**, add a line beginning `- **Progress (<date>, DeepSeek session):**`. Say:
   - what was done, with the commits;
   - the test count;
   - what's left (step 2, and the reminder pickup if you skipped it);
   - any **Question for the user:** lines.

   Don't tick W8: it's done only when step 2 and the live check are done. Commit that and push to main.
2. Stop. In your last message, say in 3 to 5 lines what you built, what's on main, and how the user can
   try it:

   ```
   python -m red mcp
   ```

   then paste `{"jsonrpc":"2.0","id":1,"method":"tools/list"}`.

If you get stuck on something, commit what works, write down what's stuck and what you tried, push the
working part, and stop. A smaller piece that works and is on main beats a big one that isn't.
