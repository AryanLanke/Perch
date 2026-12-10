# plan.md: Red v1, what is still open (2026-12-09)

The full v1 plan (the 10 days, every finished part with its numbers, the design sections, the flaw log) is in git history (`git show ad58f82:docs/archive/plan-v1.md`, 158 KB). **Do not read it whole**: grep it for the part id you are working on (`A2i`, `W5`, `### 1f`) and read that section. The developer reference it used with it is [docs/archive/progress.md](docs/archive/progress.md). How Red is built: [docs/architecture.md](docs/architecture.md).

**What Red is (the user, 2026-11-14):** "a problem-solving assistant, not a fun assistant." Getting the job done comes first; personality is how it talks while doing that, never instead of it.

**Open question for the user:** v1 was to ship Tue 2026-11-24 and has not. Move the date, or cut scope (the cut line is at the end of this file)?

## The user's to-do (everything else is automated)
| What | Why |
|---|---|
| Accounts (all free): SignPath Foundation, SourceForge, itch.io, Microsoft Partner Center, Chocolatey. Texts are in `docs/accounts.md` | Signed installer and the download sites |
| Listen to the voice, laugh, whistle and nature sheet (`D:\Perch\cache\voice-picks-young\`) and pick; also the bake-off sheet (`D:\Perch\cache\voice-bakeoff\2026-11-14-1941\sheet.html`) | Only you can judge how they sound |
| Look at the UI sheets in `D:\Perch\cache\overnight\2026-11-21\sheets\` and approve (W5 steps 1-4) | Ticks W5 |
| Say yes to re-rendering the 15 cut hand frames with a wider crop (B-4: Red 11, Remy 3, Asha 1) | Smooth animation |
| Allow "keep clips Red misheard" (stays on this PC) | Misheard voice feeds the tests |
| Check on the desktop: right-click menu opens every time (fix is on `main`), Settings… from the menu, `web_search` no longer steals focus | Not confirmed live |
| Use Red for a day and fill the 10-line score sheet; approve the website text and store listings; say "go" | RC1, release |

## How a session works
1. Take the first unchecked part below, unless the user names one. Do only that part.
2. Work on `main` in `D:\Perch\red`. Commit after every small working step (`type(scope): what`), message in a file, `git commit -F <file>`. Push to `main`; never force-push it.
3. Before pushing, run the full suite:
   ```
   $env:RED_HOME="D:\Perch"; $env:QT_QPA_PLATFORM="offscreen"; $env:QT_QPA_FONTDIR="C:\Windows\Fonts"
   D:\Perch\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider --basetemp=D:\Perch\cache\pytest-tmp
   ```
   `tests/test_google.py` has 5 calendar tests that fail on today's date; they fail on the base commit too.
4. Tick the part and add one line under it: the date, the commits, the numbers measured against its exit check, and what the user should try.
5. A headless session can't ask the user anything: write the question under the part and stop without ticking it.
6. **One heavy session at a time.** Heavy = anything on the real model (`red.sim run`, `red score`, evals, `bench`), avatar renders, voice renders, training, model downloads. Take the lock: `python scripts\heavy.py run <name> "<what>" -- <command>` (`status` says who has it).

## Never do these
- Never edit `D:\Perch\config\.env`, start a second Ollama, or delete the user's files, memory, recordings or models.
- Never put anything on drive C. Downloads, caches, models and training output go under `D:\Perch`.
- Never commit secrets, voice recordings (including misheard clips), memory or the wake corpus.
- Never use Bash heredocs for code (`python - <<'EOF'`): they mangle backslashes and have crashed Claude Code. Write scripts with the Write tool and run them.
- Never play sound through the speakers or use the real microphone, windows or hotkeys in tests.
- Never weaken a safety rule (confirmations, allowlists, never running model-written text) to make a test pass.
- Never use an asset without a recorded licence (CC0, CC-BY with credit, Pixabay, Apache/MIT). No rips, no paid packs.
- Don't read whole big logs or big files: use `Select-String`, `-Tail`, grep, line ranges.
- Avatar renders run from PowerShell only (Edge exits silently under Git Bash).
- Restart the hidden Red only after a part that changed how it talks or listens: `git pull --ff-only`, `python -m red stop`, `python -m red background`, then check `logs\red.log` for "listening for".

## Open parts (section ids point into the old v1 plan in git history)
**Flaws first** (full text under "Flaws the user noticed"):
- [ ] Right-click menu: fixed on `main` (b79aea7), **not confirmed by the user**. Also `fix/right-click-and-search` holds 2 commits not on main.
- [ ] `web_search` and focus: fixed, not confirmed; open question whether the user meant answers from Red's own SearXNG.
- [ ] A-3 names wake the companion ("Hey Remy", bare "Red", "Raid"; false wakes in 1 h ≤ 1); A-4 "Remy, switch to Red" in ≤ 1 s; A-5 the user's own name for the assistant (`RED_NAMES`-style, wizard and Settings field).
- [ ] A-1 fast everyday commands and A-2 close/volume/minimize as tools: built, "not recorded either way": check on the desktop.
- [ ] Shutdown: a `talk` reply that claims an action no tool did; remembering the shutdown time.

**Brains and voice (track A):**
- [ ] **A2f** short replies for short remarks; **A2g** never cut off mid-thought.
- [ ] **A2i** understanding what was meant (misheard speech, like Wispr Flow); **A2j** seeing pictures and GIFs.
- [ ] **A2c4** light on the PC: CPU, SearXNG, the exit check; **A2d** the Lite run (`red bench --lite-run`, needs 2.5 GB free RAM).
- [ ] **A3** `red/expressive.py`, clip banks, young distinct voices, reaction packs and habit sounds (credits in `THIRD_PARTY.md`).
- [ ] **A4** "Hey Red" hidden / names visible, the three mic modes, the misheard-clip loop.
- [ ] **A5** rewrite the 3 personas with the user (Red code and games, Remy music, Asha nature and books), separate mind each, memory of the user.
- [ ] **A6** dictation (`red/dictation.py`, §1c), real work with clear feedback; **A6b** hands (§1f: typing into an app, keys, at a set time); **A6c** *(cuttable)* click by name, OCR.
- [ ] **A7b** training the ears (§4b). (The Red-voice LoRA tooling was removed; it is in git history before the "remove the LoRA training tooling" commit.)
- [ ] **W6** companion roster, personality specs and the silent noisy one; **W7** instant voice cues, dictation, hands; **W8** MCP (server step 1 exists in `red/mcp_server.py`; the client half is open); **W10** UI actions by control name; **W12** routines and agent mode.

**Body, app and shipping (track B):**
- [ ] **W5** the clean-UI UI (steps 1-4 built, waiting for the user's approval; then the rest).
- [ ] **B5** climbing, knock and handling frames for all three; **B6** climbing paths (start from branch `night2/motion-wip`), knocking, habits played by the window; **B7** handling reactions, quiet life, tray update check and "Free memory now".
- [ ] **W9** now-playing and the music bar; **W11** habits, focus, briefing and notes cards.
- [ ] **B8** installer RC1 on the user's PC; **B9** README, CHANGELOG, website, store pages, winget; **B10** tag v1.0.0 when the user says go.
- [ ] **A8-A10** RC1 with the user's day, fixes, final model choice, `docs/architecture.md` matches what ships, clean-Windows run (CI VM; this PC has Smart App Control and no Sandbox).
- [ ] From `progress.md`: README install steps checked on a clean machine; a safety section for every v0.1 tool.

## Cut line if time slips (moves to v1.1)
Sitting on top of app windows; games; the mail-help offer; Desktop-only mode; Bruno and Winston; Chocolatey and Scoop listings; A6c; W9; W10; W11; W12; the MCP client (W8's second half).
**Never cut:** the installer; speed; no dropped requests; the tests and nightly run; distinct young voices with laughs; self-knowledge; a separate mind per companion; dictation; silent hover and consistent size; climbing with both hands and knocking; the first-run wizard; GitHub Releases, website, SourceForge and winget; light on the PC; hands (typing and keys, now and at a set time); the clean-UI UI (W5); the roster and the silent companion (W6); instant cues and dictation (W7); the MCP server (W8).

## Who owns what
- **Track A, brains and voice:** `red/` except `red/avatar/`, `red/app/`, `red/tray.py`, `red/windows.py`; plus `scripts/` (not `scripts/avatar_render/`), `companions/`, `sounds/`, `training/`, `red/sim/`, and their tests.
- **Track B, body, app and shipping:** `red/avatar/`, `red/app/`, `red/tray.py`, `red/windows.py`, `scripts/avatar_render/`, `installer/`, `docs/`, `README.md`, `CHANGELOG.md`, and their tests.
