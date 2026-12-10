# AGENTS.md

Perch is a quiet local companion for Windows. Its main job is to carry out the user's requests (apps, files, mail, code), using plugins as its capabilities grow. It gives brief answers and reports what each tool did. A local LLM turns a command into one JSON tool call, and Perch validates it before anything runs. Work happens on `main`.

**Names and licence:** the product is called **Perch** (user-facing text, installer `Perch-Setup.exe`, window titles). The code keeps its old names on purpose: the `red` package, `python -m red`, `RED_HOME` and the `RED_*` settings, the install folder `%LOCALAPPDATA%\Red`, the folder name `red` inside the repo (on GitHub the repo is `AryanLanke/Perch`), and the companion id `red` (Milo). Perch is GPL-3.0-or-later (`LICENSE`), because the installer bundles GPL-3.0 `piper-tts`.

**Perch is the companion (since 2026-12-10).** `companions/perch/` is the only shipped pack and the default; its pictures ship in `companions/perch/look/` (`notch_pocket.png` and the peek frames, drawn by `scripts/perch_render/render.py` from the app icon, pale and see-through). Milo, Remy, Asha, Bruno and Winston are **on the shelf**, not deleted: `shelf/companions/` (see `shelf/README.md`). A shelved id is never offered, the user's old edits of it are skipped, and a saved choice of it falls back to Perch (`companions.shelved`). Tests written for several companions run with the shelf put back (`with_shelf` in `tests/conftest.py`); Perch's own world is `tests/test_perch.py`. Every feature stays; only the companions moved. **Perch sits at the notch** (top centre, upright, the pocket's corners against the screen's top edge, 60 px wide at medium) and only its eyes are alive, drawn live (`avatar/notch.py`, `avatar/perch_draw.py`): always out, mostly resting (no eyelids: no blink, no half-closed lids; about once a minute a slow look around), watching the cursor for a few seconds after the mouse rests on it, tucked into the top edge after a quiet minute (2026-12-11). Only one voice Perch runs at a time (`red/single.py`, a named mutex; a second start stops before loading anything). The old companions' effects (bubbles, marks, zip, sleep, dragging, placements...) are in `shelf/avatar/`, to be made again from scratch.

**Where things are** (read only what the task needs; every one of these is large):
- [plan.md](plan.md): what is next for Perch. Read it when choosing the next task, not every session.
- [docs/architecture.md](docs/architecture.md): how Perch is built. §17 "Developer reference" holds the per-part wiring (one call, LLM backends, light on the PC, voice, hearing, MCP, Gmail, SearXNG, memory, plugins, companion, conversation mode). Update it in the same commit when a design changes.
- [README.md](README.md) is for users; keep developer planning out of it. The old plans and progress logs were removed from the tree after the 1.0.0 release; comments that cite `docs/archive/plan-v1.md` refer to them. Read them with `git show ad58f82:docs/archive/plan-v1.md` (or `git log` for that path), and grep, never read whole. The 1.1 backlog is [docs/backlog-1.1.md](docs/backlog-1.1.md).

**Reading big files:** before opening a file over 30 KB (`__main__.py`, `llm.py`, `chat.py`, the big tests), grep for the name or read a line range. Do not read it whole.

## Commands

Windows and PowerShell only. Python 3.11 or newer. On this machine `RED_HOME` is `D:\Perch`, the venv is `D:\Perch\.venv`, the repo is `D:\Perch\red`. Set `$env:RED_HOME = "D:\Perch"` first; otherwise Perch uses `%LOCALAPPDATA%\Red` and downloads a second copy of Ollama and the model (about 6 GB).

```powershell
pip install -r requirements-dev.txt   # core + voice + ui + pytest
$env:QT_QPA_PLATFORM = "offscreen"     # overlay tests without a window
python -m pytest --basetemp="$env:RED_HOME\cache\pytest-tmp"            # unit tests (integration tests are skipped)
python -m pytest tests\test_router.py::test_shutdown_is_destructive    # one test
$env:RED_INTEGRATION = "1"; python -m pytest tests\test_integration_llm.py tests\test_integration_c_tools.py tests\test_voice_models.py   # real models, slow

python -m red setup                   # Ollama, the LLM, Whisper, Piper, the wake word; copies the example config files
python -m red doctor                  # read-only checks with fixes
python -m red                         # voice loop with the overlay (Ctrl+C quits)
python -m red --typed                 # typed loop that runs actions; --dry-run only shows tool calls
python -m red run "open Downloads"    # run one command; `route` prints the tool call instead
python -m red wake-test               # 30 s of live "Hey Perch" checks
python -m red plugins list            # plugins, on or off, and why one was skipped
python -m red score | bench | footprint | mcp | startup on|off   # see `python -m red --help` and docs/architecture.md
python scripts\voice_bakeoff.py check|fetch|run
```

**Replay tests** (`tests/test_replay.py`, `red/replay.py`): every real sentence from `logs\commands.jsonl` is labelled once in `tests/replay/*.toml` (the tool it should reach, `talk`, `noise` or `zip`; no private details) and played through the real turn loop with no model on every commit. A new real sentence gets a label there (`replay.unlabelled(log)` lists them).

There is no build step, linter or formatter. Dependencies are pinned exactly in `requirements*.txt`.

## Map of the code

The flow in `red/__main__.py`: `load_settings()` → `llm.connect(settings)` → `Router(default_registry(), llm)`. Voice mode (the default) gives Qt the main thread (`run_with_overlay`) and runs a `VoiceApp` on a worker: hotkey or wake word → record → Whisper → router (or the one call) → Executor → Speaker. Typed, `run`, `--dry-run` and `route` need no voice packages and no Qt.

- The voice and UI modules are imported lazily (`load_voice()`, imports inside functions) so the core and its tests work without them. `VoiceApp` takes every part in its constructor and the `tests/test_voice_*.py` files drive it with the fakes in `tests/voice_support.py`.
- **Tools** (`red/tools/`): each subclasses `Tool` with `name`, `description`, `args_schema`, `destructive`; register it in `default_registry()` (`tools/__init__.py`). The description and schema go straight into the router prompt, so wording changes routing; the schema bounds are the safety limits. A new tool also needs a one-line entry in `red/tool_lines.py` `BRIEF` (`tests/test_tool_lines.py` checks). `none` is a reserved pseudo-tool.
- **Router** (`red/router.py`): `fastpath.py` first, then the model; the schema is built from the registry and `Router.parse()` re-checks it with `jsonschema`, no LLM needed (most router tests call it directly).
- **Config** (`red/config.py`): all paths come from `Settings`, built on `RED_HOME`. Never hard-code a path. Environment variables win over `RED_HOME\config\.env`; every `RED_*` setting is a `Settings` field and is listed in `.env.example`.
- **Executor** (`red/executor.py`): asks `confirm()` before a destructive tool, runs it, writes one line to `logs\commands.jsonl`. A `ToolError` message becomes the reply; any other exception becomes a short apology.
- **Plugins** (`red/plugins.py`, `red/plugins/<name>/`, never give that folder an `__init__.py`): loaded from files, not imported, so they look unused to a grep. New features that can be turned off go in as plugins.
- **LLM** (`red/llm.py`): every client implements `complete_json(system, user, schema)`. Downloads are pinned to a version and a SHA-256: change a version, change its hash. Whoever calls `connect()` owns the returned server and must `stop()` it in a `finally`.
- **Where the big modules went** (each old module still re-exports its names): `__main__.py` keeps `main`, `_voice_mode`, `_setup_voice`; the rest is `voice_app.py` (`VoiceApp`, with the mixins `voice_ears.py` and `voice_exchange.py`), `voice_load.py`, `voice_common.py`, `model_keep.py`, `setup_cmds.py`, `typed_mode.py`. `avatar/window.py` is Perch's small notch window, whole, with `notch.py` (what the eyes do) and `perch_draw.py` (drawing them) (since 2026-12-11; the old window's `win_*` mixins, `tuning.py`, `geometry.py` and `idle.py` are in `shelf/avatar/`), with `frames.py`. Also split: `llm` → `llm_models/gpu/files`, `chat` → `chat_prompts/persona/humanize`, `windows` → `windows_targets/watch/foreground`, `chat_window` → `code_files/chat_bridge/chat_window_qt`, `overlay` → `overlay_base/card/glow/simple`, `stt` → `stt_models/text/runtime`, `tools/online` → `fetching/weather/news`, `app/pages` and `app/first_run` into page modules. Tests: `tests/avatar_support.py` and `tests/voice_support.py` hold the shared fixtures and fakes.
- **Patching in tests:** `monkeypatch.setattr(module, "name", ...)` only works on the module whose code reads `name`. After a split that is the new module, not the old one that re-exports it (`voice_ears.foreground_title`, `model_keep.RESUME_CHECK_SECONDS`, `chat_window_qt.MAX_MESSAGES`). `main`/`_voice_mode` pass `load_voice` and `attach_reminders` in explicitly so patching `__main__` still works.
- **Companion** (`red/avatar/`), **overlay** (`red/overlay.py`), **settings app** (`red/app/`), **chat window** (`red/chat_window.py`), **memory and personality** (`red/chat.py`, `red/memory.py`), **voice** (`audio`, `stt`, `tts`, `listener`, `wakeword`, `unsure`, `echo`): see docs/architecture.md §17.

## Rules that come from the design

- A tool must never pass LLM text to a shell or command line. App and folder names are only lookup keys into Windows' standard folders or `RED_HOME\config\allowlist.toml`. If nothing matches, say so instead of guessing.
- `destructive = True` tools (shutdown, restart, anything that changes files) must get a clear yes, typed or spoken, before they run (`confirm.is_clear_yes`: "yes", or "yeah, go ahead" with no no-word in it). A no-word anywhere ("no", "don't", "stop", "cancel"), an unclear answer like "okay", or 30 seconds with no answer cancels. Harmless tools never ask, even for "can you ...?". `cancel_shutdown` never asks.
- The `window` tool closes with `WM_CLOSE` and asks nothing (the user's decision, 2026-11-20). Never terminate a process, never touch the desktop or taskbar, and press only its fixed keys (Win+Left, Win+Right, Win+D).
- Tests must never open windows, use the microphone or speakers, hook the keyboard, or schedule a real shutdown. Inject fakes through constructors and follow the existing patterns: `FakeLLM` in `tests/test_router.py`; `FakeRunner`, `FakeStartfile`, `FakePopen`, `FakeAsk` in `tests/fakes.py`; the voice fakes in `tests/voice_fakes.py`; `monkeypatch` to clear `RED_*` variables with `load_settings(tmp_path)`; `monkeypatch` on `llm.start_ollama` / `llm.start_llama_server`.
- The wake phrase is "Hey Perch" (it was "Hey Milo" until 2026-12-10; `RED_WAKEWORD=hey_red`, the model folder keeps its old name). A voice profile learned for another phrase is ignored (`wakeword.profile_phrases`). Never use "Jarvis" as a wake word, default, prompt or user-facing text.
- Perch never calls a cloud model. Voice, screen and the AI stay on the PC. Perch talks only to accounts the user signs into through Perch: Google (mail and calendar) and plugins such as Spotify or other mail. Each service gets only what it needs. Tokens are encrypted with DPAPI and never go into git. Trading and financial automation are out of scope.
- Windows Smart App Control blocks unsigned binaries. Exit code `0xC0E90002` from llama-server means it was blocked; Ollama is the default for this reason.
- Conversation mode: every sentence is for Perch until a click, "that's all", "zip it" or `RED_CONVERSATION_IDLE`; what only sounds like dictation gets "For me?" and is never dropped silently (details: docs/architecture.md §17).
