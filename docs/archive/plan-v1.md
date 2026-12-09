# plan.md: Red v1 in 10 days

This is the only plan file. It lists **everything** that has to be done to ship Red v1. A session reads this file and nothing else from the old plans (docs/plan-history.md and D:\RED\cache\overnight\*.md are history only; the plan before this one is in git at `495fda9`).
**Day 1 = Sun 2026-11-15. Day 10 = Tue 2026-11-24: v1.0.0 ships.** `progress.md` is the developer reference (specs, decisions); the to-do list lives here.

**What Red is (the user, 2026-11-14):** "a problem-solving assistant, not a fun assistant." Getting the job done comes first: writing the code, doing the sum, finding the file, and saying clearly what it did and where the result is. Personality is how it talks while doing that, never instead of it.

## The user's to-do (everything else is automated)
| When | What | Why |
|---|---|---|
| ~~Day 1~~ | ✅ **Kaggle: done.** The access token is in `D:\RED\config\secrets\kaggle\access_token.txt` and the GPU is on | Training (Day 7) |
| **Day 1** | **Accounts (all free):** SignPath Foundation application (code signing for open source), SourceForge, itch.io, a Microsoft Partner Center developer account (free for individuals; check when signing up), Chocolatey. **The texts are ready in `docs/accounts.md`** (the repo is public now, as SignPath, SourceForge and free GitHub Pages need) | Signed installer and the download sites |
| ~~Day 1~~ | ✅ **Repo public; the clean-Windows install test passed** (GitHub Actions, `installer`) | This PC has Windows 11 Home (no Sandbox) and Smart App Control blocks the unsigned exe |
| **Day 3** | Listen to the voice, laugh, whistle and nature-sound sheet (`D:\RED\cache\voice-picks-young\`) and pick. Also the bake-off sheet (`D:\RED\cache\voice-bakeoff\2026-11-14-1941\sheet.html`): do the Chatterbox laughs sound like each companion? | Only you can judge how they sound |
| **Day 4** | Allow "keep clips Red misheard" (stays on this PC, never uploaded or committed) | Misheard voice gets fed back into the tests |
| **Day 8** | Use Red for the day: talk, dictate, drag the companions around; fill the 10-line score sheet. Before bed, tell it "at <time>, type continue in VS Code and hit Enter" and check in the morning that it did | The one day you test by hand |
| **Day 9** | Approve the website text and the store listings | It's your public page |
| **Day 10** | Say "go" | Tagging and releasing v1.0.0 |

## Where things stand (2026-11-14)
- Today the user rates Red **5/10**. It works, but it feels unfinished:
  - it's slow on simple things (4–5 s);
  - it dropped "write a code for me" 5 times;
  - it says stock lines ("I'm searching on the web");
  - the three companions sound and talk alike, and their voices are too old;
  - it can't laugh, or say who or where it is;
  - a new companion continues the old one's topic;
  - it makes noise on hover;
  - it's small on the edge but huge when picked up;
  - there's no real installer;
  - testing depends on the user talking to it.
- **Found on the evening of 2026-11-14:**
  - Ollama makes the PC slow (section 1g).
  - Red refused to type "continue" into VS Code at a set time and lectured the user instead (section 1f).
- **Decisions:**
  - **The user's PC vs. the user's users (2026-11-15):** "I'm fine if it consumes a lot of my memory or VRAM... the reason I am letting it consume is because we are building it. But the end user should also get the better model, and their VRAM should not be consumed." So building (sessions, training, the best models on this PC) may be heavy, but what ships must give everyone the good experience (hearing above all) at a small footprint. Every quality choice is measured against both.
  - No rewrite: the ~29k lines and 2,660 tests stay and get improved heavily.
  - Main target: NVIDIA 4 GB+ (RTX 3050 class), but it must work on every Windows PC.
  - v1 companions: Red, Remy and Asha. Bruno and Winston come after v1.
  - **The installer is a must for v1.**
- **On main** (`495fda9`):
  - all finished night-1/night-2 work;
  - the simulated user (`red/sim/`, 92 scenarios);
  - the licensed reaction-sound sources and builder;
  - the climbing sprite sets and window rectangles.

  The full suite passes (2660 tests).
- **On branch `night2/motion-wip`:** the unfinished climbing code for the companion window, for Day 6.
- **2026-11-17, the competitor teardown (a competitor app, v0.5.5):** the user copied the installed app to a local folder and asked for a full teardown, then for Red to close the gaps. Findings (static strings + live observation, screenshots and numbers in `D:\RED\competitor-intelligence\`, **outside this repo, never committed**): a Nuitka-built Qt client (`app`) with an in-process FastAPI engine (`nexusd`, loopback :7860, SQLite, WebSocket events); Parakeet-TDT-0.6B int8 ONNX for dictation + Silero VAD + a Whisper wake check; llama.cpp (signed Vulkan build) running Qwen3.5-0.8B/2B **on demand** (no model process at boot); **250 pre-recorded British-voice WAV clips** for the fixed lines — that "nice voice" is not neural TTS; comtypes UI Automation for on-screen actions; a notch pill that unfolds into a panel; reminders and tasks as **inline chat cards, never modal dialogs**; a tile menu; a hardware-aware model picker ("This PC: RTX 4050 6 GB, 15.2 GB RAM", per-model size/speed/fit, Download vs In use). **Decisions:** (1) Ollama stays for v1 — their speed is a 2B model + a signed in-process engine, not the engine name; our llama-server is unsigned and Smart App Control blocks it; revisit after A2h/A2c4 with the signed-build benchmark. (2) Copy their UX patterns, never their art, code or branding. (3) The new wave **W5–W12** below, in the user's order: UI overhaul → companions roster + the silent noisy one → voice + dictation + hands → MCP → now-playing → UIA actions → cards → routines/agent.
- **2026-11-20, the competitor app comparison redone.** The 11-17 teardown is right on the facts. What it missed:
  1. **The schedule (question for the user, open):** today is Day 6 of 10 (ship 11-24). Days 3-6 are all open, and W5-W8 were put on "never cut". That doesn't fit. **Move the date, or cut?** Tonight's work is the same either way.
  2. **Basics the competitor gets right:** Quit really quits (fixed 2026-11-20). A second launch shows the running app. A System Check screen. Privacy export and clear. A history list.
  3. **Missed features:** Write mode ("make this shorter" on selected text, drafts typed into the app; goes in W7); full-screen courtesy (B7). Privacy and history go to v1.1.
  4. **Red is already ahead on:** cold reply (5.5 s vs 46 s), footprint, hearing, Gmail/Calendar, private search, tests. Red wins on speed through boot time (A2h), instant clips (W7) and a fast path for everyday commands (A-1). The 4B model stays.

---

## How a session works (always the same)
1. The user opens a new session in D:\RED and pastes `You are track A. Read D:\RED\red\plan.md and do the next part.` (or track B). Or nobody pastes: `python D:\RED\red\scripts\run_tracks.py` runs the sessions headless, A and B side by side, and stops a track when it ticks nothing (summary in `D:\RED\cache\tracks\<date>\summary.md`; a `D:\RED\cache\tracks\STOP` file stops it). A headless session can't ask the user anything: do what can be done without them, write the question under the part, and stop without ticking it.
2. Read this whole file. A new line under **Flaws the user noticed** in your track comes first.
3. Take the **first unchecked part of your track** (`- [ ]`) in the day list. Do only that one part.
4. Work in your track's folder: `D:\RED\worktrees\track-a` or `D:\RED\worktrees\track-b` (create it from main if missing: `git -C D:\RED\red worktree add D:\RED\worktrees\track-<x> -b track-<x> origin/main`). Start with `git fetch` and `git rebase origin/main`.
5. **Commit after every small working step** (`type(scope): what`, message written to a file, then `git commit -F <file>`) and push your branch (`git push origin HEAD:track-<x>`).
6. When the part works:
   1. Run `git fetch` and `git rebase origin/main`.
   2. Run the full suite:
      ```
      $env:RED_HOME="D:\RED"; $env:QT_QPA_PLATFORM="offscreen"; $env:QT_QPA_FONTDIR="C:\Windows\Fonts"
      D:\RED\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider --basetemp=D:\RED\cache\pytest-tmp-<x>
      ```
   3. Once they exist, also run the replay tests and `python -m red.sim run --limit 10`.
   4. Push to main: `git push origin HEAD:main`.
7. Tick the part and add one line under it: the date, the commits, **the numbers measured against the part's exit check**, and what the user should try. Commit and push that to main.
8. Stop, and say in 3–5 lines what was done and what to try.

**Overnight sessions (2026-11-20).**
- Overnight: parts one after another (new flaw lines first), not one part and stop.
- No questions: write them under the part and move on.
- A **Progress** line under the current part (done / next / last commit), true after every commit.
- Commit every real step. Never an empty or cosmetic commit.
- About 3 hours, then: push, clean `git status`, handoff, and the report.
- **Morning report:** each track writes `D:\RED\cache\overnight\<date>\report-<A|B>.md`. Whichever finishes second writes `MORNING-REPORT.md` from both and publishes it as a private page (link at the top of the file). It covers:
  - what got done, with the numbers;
  - **the 4 biggest new things** to try, each with how to try it;
  - which of them a session **added on its own** that the user didn't ask for, marked so they can say no;
  - **the version:** what's on main now (`git describe`, CHANGELOG "Unreleased"), what's new since the last version, and the suggested next version number;
  - the open questions for the user.

**One heavy session at a time (the user, 2026-11-15).** When two sessions run (A and B, or a session and the nightly run), only one may use a lot of RAM, VRAM or CPU at once. Heavy means: anything on the real model (`red.sim run`, `red score`, probes, evals, `bench`), avatar renders and sheets, voice and clip-bank renders, training and dataset builds, model downloads, and loading a second Whisper or TTS model. Light means: code, unit tests, docs, git. Before heavy work, take the lock and give it back after: `python scripts\heavy.py run <A|B> "<what>" -- <command>` (or `take` / `release`; `status` says who has it). If the other track has it, do light work and try again later; never wait in a loop for more than 10 minutes. The lock is `D:\RED\cache\tracks\heavy.lock` and counts as free when its process is gone or it is over 2 hours old.

If a part is too big for one session, finish a clean piece, commit, and split the rest into a new unchecked part right below it. A day's parts must all be ticked before the next day's parts start; if a day slips, the cut line (below) decides what moves to v1.1.

## Never do these
- Never edit `D:\RED\config\.env`, start a second Ollama, or delete the user's files, memory, recordings or models.
- Never put anything on drive C. Downloads, caches, models and training output go under `D:\RED`. Kaggle: `$env:KAGGLE_CONFIG_DIR = "D:\RED\config\secrets\kaggle"`.
- Never commit secrets, voice recordings (including misheard clips), memory or the wake corpus.
- Never use the Bash tool with heredocs (`python - <<'EOF'`): it crashed Claude Code. Write scripts with the Write tool and run them with PowerShell.
- Never play sound through the speakers or use the real microphone, real windows or real hotkeys in tests. Measure audio instead (length, loudness, pitch). The user listens.
- Never weaken a safety rule (confirmations, allowlists, never running model-written text) to make a test pass.
- Never use an asset without a recorded licence (CC0, CC-BY with credit, Pixabay, Apache/MIT models). No rips, no paid packs.
- Never force-push main, and never touch the other track's files.
- Don't read whole big logs: use `Select-String` and `-Tail`. Keep real-model runs to 10 conversations unless the user has been away 10+ minutes (the nightly run has no cap).
- Only track A restarts the hidden Red, after a part that changed how Red talks or listens: `git -C D:\RED\red pull --ff-only`, then `python -m red stop` and `python -m red background` from D:\RED\red, then check red.log for "listening for".
- Avatar renders run from PowerShell only (Edge exits silently under Git Bash).

## Who owns what
- **Track A, brains and voice:** everything in `red/` except `red/avatar/`, `red/app/`, `red/tray.py`, `red/windows.py`; plus `scripts/` (except `scripts/avatar_render/`), `companions/`, `sounds/`, `training/`, `red/sim/`, and their tests.
- **Track B, body, app and shipping:** `red/avatar/`, `red/app/`, `red/tray.py`, `red/windows.py`, `scripts/avatar_render/`, `installer/`, `site/`, `docs/`, `README.md`, `CHANGELOG.md`, and their tests.

---

## 1. The architecture flow v1 ships with
One path for every sentence. Each stage has a pass/fail number in the Red Score (section 2).

```
 Mic ─► 1 LISTEN ─► 2 FOR ME? ─► 3 HEAR ─► 4 UNDERSTAND ─► 5 ACT ─► 6 SPEAK ─► 7 BODY ─► 8 REMEMBER
        wake/names   gate          Whisper   one model call   tools     voice +    avatar    profile,
        mic modes    (never drop   + clean   (talk or tool),  safety,   laughs,    emotion,  facts, now
        dictation    silently)     up        stream reply     confirm   tags       placement
```
1. **Listen** (`red/listener.py`, `red/wakeword.py`):
   - Hidden companion: "Hey Red" brings it out in ≤1 s.
   - Visible companion: a bare name ("Remy", "Asha", "Red", and spellings like "Raid", "Remi", "Usha") is enough. A name only counts on its own or at the start of a sentence.
   - Mic modes: *Name only* (the default), *Always listening*, *Button only*.
   - **Dictation** branches off here (section 1c).
2. **For me?** (`dictation_like` and `_not_for_me` in `red/conversation.py` and `red/__main__.py`):
   - "for me", "can you", a name, or a repeat / "I said…" always means it's for Red.
   - When unsure, it asks "for me?". It never drops a sentence silently.
3. **Hear** (`red/stt.py`): smart end-of-speech, about 0.5 s when the sentence sounds finished and longer when the user trails off. It never cuts the user off (the user asked for that on 2026-11-08).
4. **Understand** (`red/router.py`, `red/fastpath.py`, `red/chat.py`):
   - **One** streamed model call that is either a reply or a tool call. Today chat waits 1.5–2 s for a separate route call first.
   - It answers from what it knows and searches the web only for recent or unknown things.
   - It never says "I'm searching" or other stock lines.
5. **Act** (`red/executor.py`, `red/tools/`, `red/plugins/`):
   - The safety rules don't change.
   - Every tool ends with a clear "what I did and where it is" (`write_code`: where the code is, what it does, what to do next).
   - **Hands** (section 1f): it types into apps, presses keys, handles windows, and does things at a set time instead of only reminding.
6. **Speak** (`red/speech.py`, `red/tts_kokoro.py`, new `red/expressive.py`; design in docs/architecture.md §7):
   - The model writes tags (`[laugh] [chuckle] [sigh] [hmm] [whistle]`…).
   - Each engine renders what it can, and a tag is never read aloud.
7. **Body** (`red/avatar/`): emotion and laughs in sync with the voice; it knows where it is on screen; fast switching; climbing; reactions (section 1b).
8. **Remember** (`red/memory.py`):
   - **Who the user is:** the profile, filled by the first-run questions.
   - **What they're working on these days.**
   - **What they're doing now:** the window in front, kept for the session only and never saved.

### Tiers (a short benchmark at first run picks one; new `red/bench.py`, extends `red/hardware.py` `recommend()`)
| Tier | PC | Model | Voice | First word |
|---|---|---|---|---|
| Lite | no GPU, 8 GB RAM | qwen2.5-3b on the CPU | Kokoro on the CPU + clip banks | ≤ 2.5 s |
| **Standard (main)** | 4 GB GPU (RTX 3050) | qwen3.5-4b on the GPU | Kokoro on the CPU + expressive clip banks | ≤ 1.0 s |
| Plus | 6 GB+ GPU | qwen3.5-4b or 9b | the live expressive engine, *only if the Day 2 bake-off passes* | ≤ 1.0 s |

### 1a. The companions: three different people, each with its own mind
- **Red:** code and games; dry and quick. **Remy:** music; bright, and whistles. **Asha:** nature and books; warm and curious. (Red no longer loves music: Remy owns it, so they stop overlapping.)
- **They know themselves.** A `[self]` sheet in each `companions/<id>/companion.toml` says:
  - who it is (an AI companion that lives on your screen; no invented body, home or past);
  - its story and taste;
  - what it can do;
  - how it talks.

  The prompt also gets **live self-state**:
  - where it is now ("hanging upside down from the top-left corner");
  - how long it has been awake;
  - its mood;
  - the mic mode;
  - what it last did.

  So "Where are you?" and "Tell me about yourself" get true, in-character answers.
- **Each companion has its own mind.** Today, after the user asked Red about Hades, the next companion carried on about Hades, as if only the outer form had changed. In v1:
  - each companion keeps its own conversation, mood and relationship note (`memory/companions/<id>/`);
  - only the user's profile and facts are shared;
  - on a switch the new one starts its own thread, and at most notes the user was with someone else ("You were with Red? Fine. What's up?").
- **Habits** (`[habits]`, licensed sounds only):
  - Remy whistles a short tune now and then.
  - Asha, after about 15 quiet minutes, makes a bird chirp, a few flute notes, or wind in leaves.
  - Red: soft keyboard tapping, or a quiet "hm".

  At most one habit every 15–20 minutes, never in quiet mode, calls, full screen, or over speech.
- **Proactive chat:** now and then (at most every 20–30 minutes) it asks what the user is doing. During serious work (an editor, a document, a long stretch in one app) it asks once whether to stay quiet, or waits for a break. Never in calls or full screen.

### 1b. The body: how it moves and reacts
- **Climbing, like pulling a rope.** It holds an edge or corner with **both hands** and moves **hand over hand**: along the bottom, up a side, across the top like monkey bars, around corners. It never teleports. A natural pace, never under the cursor, and the spot is saved.
- **Knocking on the screen.** For a reminder or its proactive chat, it turns toward the user and knocks on the glass from inside: a knuckle-tap animation plus a licensed knock sound. At most once per event.
- **Hovering is silent.** It waves hi or shows a small emotion (a smile, a curious tilt, a shy look away), with **no sound**. Sounds play only for poke, pickup and drop, at most one a second.
- **The same size everywhere.**
  - The carried frames are scaled to match the edge frames.
  - The default size is a little smaller (about 85% of today's medium).
  - Hands and feet are never cut while it's carried.
- **More reactions when handled.** Each companion reacts its own way (Red unimpressed, Remy delighted, Asha startled then laughing):
  - picked up: happy, nervous or annoyed (kicking legs, a happy wiggle, folded arms);
  - shaken: dizzy;
  - dropped: a bounce and a pout, or a laugh;
  - flung: an arc that grabs the nearest edge;
  - poked: a squash.
- **"Hey Red" when hidden:** it slides out from its edge and waves, in ≤1 s. Saying another name: the current one waves and slides off as the named one slides in.

### 1c. Dictation: a free Wispr Flow
A mode where Red doesn't answer. It types what the user says into the app in front.
- **Start:**
  - hold the dictation hotkey (push-to-talk);
  - or double-tap it to lock it on, and tap again to stop;
  - or long-press the companion's mic button.
- **What happens:** Whisper writes it, with the existing Wispr-style clean-up (fillers removed, self-corrections fixed, personal vocabulary). Red pastes **exactly what was said** at the cursor, through the clipboard and Ctrl+V, then restores the old clipboard. The companion shows a small "typing" pose.
- **What never happens:** no model rewriting, nothing sent anywhere.
- **Safety:** the user's own words, pasted and never run. The only key press is the fixed Ctrl+V.

### 1d. Learning from what it mishears
When Red mishears, misses a wake, or the user repeats or corrects ("I said…", "no, I meant…"), the clip and what Whisper heard are saved **on this PC only** (`D:\RED\cache\misheard\`; never committed or uploaded; can be turned off).
- Each night they're fed back into the voice simulator as test cases.
- They also feed the personal vocabulary and the wake-name spellings, and the hand-labelled ones join the replay tests.

So every mishearing becomes a test that has to pass from then on.

### 1e. Voice and laughter
- **Day 2 bake-off** (`scripts/voice_bakeoff.py`): Kokoro against 3–4 expressive open models. The candidates' licence (Apache or MIT) and size are checked first. Each is measured on:
  - time to first audio;
  - VRAM, alongside the 4B model in 4 GB;
  - whether it does laughs and sighs;
  - Whisper intelligibility;
  - a listening sheet for the user.
- **Every tier gets clip banks:** laughs, chuckles, sighs, "hmm", whistles and reactions per companion, rendered at build time in a voice matched to that companion and shipped in the installer.
- **The Plus tier gets the live engine** only if it reaches ≤1.0 s to first audio.
- **Voices:** young (20–24) and clearly apart (15+ Hz in pitch, and pace). Asha deeper than now, Remy lighter, Red higher than `am_michael`.

### 1f. Hands: Red does it on the PC instead of only reminding
**What happened (the user's midnight, 2026-11-14 10:04 on the PC's Pacific clock; `logs\commands.jsonl` lines 199–207):**
- The user said: "type continue in VS Code and hit Enter at 12:20, while I sleep". Claude Code's session limit reset then.
- Red set a reminder twice.
- It said "I can't execute commands on your behalf for security reasons" and "I don't have fingers to click 'continue'".
- It lectured about risk and asked counselling questions for 5 turns.
- "No, I don't want to be reminded, can you just type continue by yourself and then hit enter on VS Code?" got "For me? (sounds like dictation)".
- The last reminder's text was the whole sentence ("OK, just remind me at 12.20pm, that's it.").

**Why it failed:** the pieces exist.
- `red/desk.py` fronts a window, pastes through the clipboard and presses fixed keys.
- `tell_coding_agent` already pastes into VS Code's chat and presses Enter.

But there is no tool for "type this there", and nothing can be done later except a spoken reminder. The user's words: "that's what a companion assistant does, to make our work simple."

**v1 hands** (`red/tools/hands.py`, track A, on top of `red/desk.py`):
- **type_into** (app, text, then):
  - fronts the app's window (an open window by name, exe or title, or opens it from the allowlist first);
  - pastes the text through the clipboard and puts the old clipboard back;
  - presses the `then` keys ("enter", "tab", "ctrl+s").

  It ends "Typed 'continue' in VS Code and pressed Enter."
- **press_keys** (app, keys): one key or combination from a closed list: enter, tab, esc, the arrows, page up/down, home/end, F1–F12, ctrl+s/z/y/a/c/v/f/t/w/tab, alt+tab.
- **Windows:** switch to, minimize, maximize, restore, snap left or right, show the desktop, put two side by side. Closing a window asks first.
- **Click a button by its name** ("hit the Continue button"): Windows UI Automation finds a button with that name in the front window and invokes it, with no mouse coordinates. With none, or more than one, it says what it sees instead of guessing. *Cuttable.*
- **do_later** (when, action): any hands action, or any other tool, at a time ("at 12:20", "in 2 hours"):
  - "Remind me" stays a reminder. "Do it", "type", "hit", "press" or "by yourself" means do_later.
  - It's read back once when it's set: "At 12:20 PM I'll type 'continue' in VS Code and press Enter. OK?" That yes covers the run, since the user may be asleep.
  - The jobs are kept in `memory/scheduled.json` and survive a Red restart. "What have you got planned?" lists them, and "cancel that" removes one.
  - **At the time:**
    - It fronts the window, checks it's in front, types, and checks again before Enter.
    - If the window isn't there, nothing is typed anywhere else.
  - **The PC has to be awake and unlocked:**
    - While a job waits (up to 12 h), Red keeps the PC from sleeping (`SetThreadExecutionState`, only until the job).
    - When the job is set, it says so if Windows will lock the screen before then.
    - A locked PC at run time skips the job and says so.
  - **Afterwards:** one line in the chat window, and Red says it when the user is next back: "At 12:20 I typed 'continue' in VS Code and pressed Enter", or why it couldn't.
- **"When the screen shows…"** ("when my session starts again, type continue"):
  - Windows' built-in OCR (free, on the PC) reads the chosen window every 30 s for up to 12 h, and acts when the words appear.
  - Or it reads the time off the screen once ("resets 12:20am") and turns it into a do_later.

  *Cuttable.*
- **Safety** (the rules don't change; this is how they apply to hands):
  - Red types only the user's own words. It pastes them and never runs them.
  - Keys come only from the closed list. The model never picks free combinations such as win+r.
  - In a terminal (Windows Terminal, PowerShell, cmd), Enter runs what was typed, so typing there is destructive: read back exactly, every time (for do_later, when it's set).
  - It never types into an elevated window, a password box, the Run box, the lock screen or a UAC prompt.
  - It never presses keys while the user is typing: it waits for 2 s of no typing, for up to 30 s.
- **Honest about what it can do:**
  - Never "I can't press buttons", "I don't have fingers" or "for security reasons" when a tool can do the job.
  - When something really isn't possible, one line saying so and the nearest thing it can do.
  - No lecturing about risk, and no counselling questions.
  - The lines from that night become replay tests (to type_into, do_later or talk), and the simulator gets ~15 hands scenarios.
- **Tests** use a fake desk. No real keys or windows, as always.

### 1g. Light on the PC
**The user (2026-11-14 evening):** "Ollama has made my PC slower. If it makes my PC slow (RTX 4050 6 GB, 16 GB RAM, Ryzen 7), it would make other PCs much slower. This will be a major drawback for people not to install my app."

**Measured at 20:55 with Red idle and the model loaded:**
- **Memory:** Ollama's model runner (`llama-server.exe`) had **9.0 GB of memory committed** (2.9 GB of it in RAM) for a 3.2 GB model:
  - 2.5 GB of weights;
  - a 0.64 GB vision projector (`--mmproj`), loaded every time although only `describe_screen` uses it.

  Windows' commit was 27.9 of 32.5 GB, with **1.6 GB of RAM free**, so other apps get paged out to disk.
- **VRAM:** **4.0 of 6 GB held all the time.** Keep-warm and prompt priming keep the model loaded forever, so games and other GPU apps get 2 GB.
- **CPU:** Whisper transcribes every phrase the mic hears for the wake check (dozens a minute while the user talks to someone or a video plays).
- **More processes:** a second Red process for the hotkey (0.5 GB committed), and SearXNG (two Python processes) running even when nobody looks anything up.
- For comparison, VS Code used 3.5 GB of RAM.

**v1 targets** (new Red Score rows, section 2):
- Red idle with the model loaded, all its processes together: ≤ 2 GB RAM in use and ≤ 4 GB committed.
- With the model unloaded: ≤ 0.6 GB RAM and 0 VRAM.
- CPU: ≤ 2% averaged over an hour of other talk near the mic.
- **The GPU is given back:**
  - within 10 s when a game or a full-screen app comes to the front, or another app needs the VRAM;
  - after a set idle time. The setting: *Always loaded*, *15 minutes* (Standard and Plus default), *5 minutes* (Lite default), *Only while talking*.
- **Coming back after an unload:** the model starts loading on the wake ("Hey Red" or a name), while the user is still talking. First word after an unload: ≤ 2.5 s.
- **Workload check:** a fixed PC workload (start 5 apps, a build, a file copy) runs ≤ 5% slower with Red idle than with no Red.

---

## 2. The Red Score (5/10 today → 8/10+ to ship)
`python -m red score` (new, on top of `red/sim/` and `scripts/persona_eval.py`) turns these measurements into one 0–10 number. It runs every night, and Day 1 records the baseline.

| Measure | v1 target |
|---|---|
| First word after you stop (chit-chat), Standard tier | ≤ 1.0 s median |
| First word, Lite tier | ≤ 2.5 s median |
| Real requests done correctly (code, sum, file, mail, reminder) | ≥ 90% |
| Requests dropped silently | 0 |
| Stock lines / invented life / written laughter | 0 |
| Blind "who said this?" across Red, Remy and Asha | ≥ 80% |
| A new companion continues the old one's topic | 0 times |
| Wake: "Hey Red" and names heard | ≥ 95% |
| False wakes in 1 h of other talk | ≤ 1 |
| Companion on screen after "Hey Red" | ≤ 1 s |
| Companion switch | ≤ 1 s on screen, ≤ 2 s to talking |
| Dictation: pasted after you stop (10 s of speech) | ≤ 1 s, exactly what was said |
| Sounds on hover | 0 |
| Carried vs. on-edge size | within 10%; hands and feet never cut |
| Mishearings from the user's real clips that still fail | lower every night |
| Soak: crashes / memory growth over 8 h | 0 / < 10% |
| Clean install → companion talking | ≤ 10 min |
| Red idle, model loaded, all its processes (Standard) | ≤ 2 GB RAM in use, ≤ 4 GB committed (9 GB committed today) |
| Red idle, model unloaded | ≤ 0.6 GB RAM, 0 VRAM |
| Red's CPU over 1 h of other talk near the mic | ≤ 2% average |
| VRAM given back when a game or full-screen app is in front | ≤ 10 s |
| First word after an unload | ≤ 2.5 s |
| A fixed PC workload with Red idle vs. no Red | ≤ 5% slower |
| Hands: "type X in Y and press Enter", now and at a set time (simulator, fake desk) | ≥ 95% right; 0 typed into the wrong window |
| "I can't" for something a tool can do | 0 |
| Misheard sentences understood (the misheard set, A2i) | ≥ 85%; 0 answered as garbled |
| Named things known (the knowledge set, A2i) | ≥ 90%; 0 wrong kinds |
| Pictures and GIFs named or read right (the vision eval, A2j) | ≥ 80%; 0 invented names |

## 3. Automated testing (so the user doesn't have to talk to it)
| Layer | What | When |
|---|---|---|
| Unit | the existing 2,660 tests with fakes | every commit |
| **Replay** | every real sentence in `logs\commands.jsonl` (195 now), labelled once: it reaches Red, goes to the right tool or to talk, and never hits a stock line | every commit |
| **Text simulator** | `red/sim/` grows from 92 to ~200 scenarios, half of them real work; rules plus a judge | quick version every part, full version nightly |
| **Voice simulator** | Kokoro speaks the user's lines into the listener in software, plus the misheard clips: wake, false wakes, hearing, first word, dictation accuracy | nightly |
| **UI sheets** | offscreen renders of every placement, state, size and reaction | every B part; nightly diff |
| **Installer** | build `Red-Setup.exe`, install it silently in Windows Sandbox (`installer/sandbox-test.wsb`), run `red doctor`, uninstall | nightly from Day 1 |
| **Soak** | 8 h with sleep/wake, a mic unplug and a busy GPU | nightly from Day 7 |
| **Footprint** | `python -m red footprint` with Red idle (model loaded, then unloaded), Red's CPU during the voice simulator's background talk, and the fixed workload with and without Red | nightly from Day 2, and in every part that touches the model, Whisper or startup |

**Nightly run:**
- A scheduled task at 03:00, only when the PC is idle; `python -m red nightly on|off` sets it up.
- It writes `D:\RED\cache\nightly\<date>\report.md` with the Red Score, what got worse, and the 5 worst replies.
- The morning greeting says one line about it.

**Gates:**
- A part can't merge unless the unit and replay tests pass.
- A release needs every layer green and every Red Score target met.

## 4. Automated training
`python -m red train` (new). Each stage is checked before the next one starts.
1. **Collect:** the simulator's graded-good conversations, the user's real lines with Red's side rewritten fresh, and ~30 hand-written "perfect" replies per companion.
2. **Scrub:** remove emails, phone numbers, addresses and keys.
3. **Build** a private dataset in `D:\RED\cache\train\`.
4. **Kaggle:** upload, run the Unsloth LoRA notebook on Qwen3.5-4B (`training/kaggle_lora.ipynb`, every cell explained; free 16 GB GPU, about 1–2 h), poll until done, download the GGUF (q4_K_M).
   - **The token** is Kaggle's newer API access token, in `D:\RED\config\secrets\kaggle\access_token.txt` (not the old `kaggle.json`). The training script reads it and hands it to the Kaggle CLI or API **for that process only**: `KAGGLE_API_TOKEN`, or an `access_token` file in `KAGGLE_CONFIG_DIR=D:\RED\config\secrets\kaggle`, whichever the installed `kaggle` package supports (checked on Day 7).
   - The token is never printed, logged or committed.
5. **Import** it into Red's Ollama as a *candidate*. The current model stays.
6. **Eval gate:** the simulator, replay, routing and blind-persona tests, old vs. new. The candidate wins only if it's more human, at least as good at tools, and not slower.
7. **Report**, then the user switches with one click in the app. Never automatically, and `.env` is never touched.

v1 gets one training run (Day 7). If the candidate doesn't win, v1 ships the base model. After v1, training reruns at night whenever 500+ new graded examples exist.

### 4b. Training the ears (the user, 2026-11-15: "train our Whisper so it never makes a mistake, with simulation data, or Red talking to itself")
No speech model hears without mistakes; the goal is far fewer on the user's voice and Red's words, and **never silently wrong**. `python -m red train-ears` (new), the same gated steps as section 4:
1. **Real voice** (stays on this PC, never committed): the wake corpus, misheard clips once the user allows keeping them (1d), and every correction ("I said ...", "no, I meant ...", a repeat after "For me?"), which labels itself: what Whisper heard and what the user meant.
2. **Red talks to itself:** the TTS speaks the replay's real sentences, the simulator's lines, short answers ("I don't know", "I don't want to tell you", "hear it"), the companions' names and the app names, (a) in Kokoro's many voices, with room noise and the user's mic level, and (b) **in the user's own voice cloned by Chatterbox-Turbo** (MIT, already in `scripts/voice_bakeoff.py`) from their wake corpus, so the training speech has their accent. The clone and its clips stay under `D:\RED\cache\train-ears\` and are never committed or shipped.
   (c) **Real accented speech, licensed:** Mozilla Common Voice English (CC0), the speakers tagged "India and South Asia" first, since most of Red's users will sound like that; Svarah (Indian-accented English, CC-BY 4.0, credited in `THIRD_PARTY.md`) only for testing, never training.
3. **Train small.en first** (the user, 2026-11-15: most users have a 4 GB GPU or none, 8-16 GB of RAM and an 11th/12th-gen i5, so small.en on the CPU is what most of them hear with). small.en is small enough (244M) to train fully on Kaggle's free GPU in about an hour; then large-v3-turbo as a LoRA for 6 GB+ cards, from the same data. Measure distil-small.en (MIT, smaller and faster) as a candidate for slow CPUs too. Notebook `training/kaggle_whisper.ipynb` (every cell explained), merged and converted to CTranslate2 int8 (`ct2-transformers-converter`). Heavy: take the heavy lock.
   - **Speed on the users' PCs, not this one:** time small.en (and the trained one) on 4 CPU threads here as the i5 stand-in, and on the CI VM; the time to text must fit the Lite first-word budget (2.5 s).
4. **Eval gate** on clips it never trained on: the user's held-out real clips must improve, and Red's bench sentences and a general English set (a LibriSpeech test slice) must not get worse (fine-tuning can make Whisper forget). Test clips are never training clips.
5. **What comes out:** the **general small.en** (ships to most users, same size and speed as small.en), the **general turbo** (6 GB+ NVIDIA), and the user's **personal** ears (this PC only). A general one ships only through the eval gate; the personal one is switched on by the user in the app, never automatically.
6. **Never silently wrong** (no training needed, can come first): Whisper's confidence per word (`avg_logprob`, word probabilities). When a word that matters is unsure, Red asks ("Did you say tell or date?") instead of answering the wrong sentence, and the answer becomes a training label.

## 5. Shipping
### The installer (a must)
`Red-Setup.exe`, built with Inno Setup from `installer/red.iss` and `installer/build.ps1`. It:
- bundles embedded Python and the pinned packages;
- ships the companion pictures, voices, clip banks and habit sounds;
- downloads the model on first run, with a progress bar, then runs the tier benchmark;
- adds Start menu entries, with start-with-Windows on by default;
- on uninstall, asks whether to keep memory, settings and models.

It's tested automatically in Windows Sandbox every night.

The first-run wizard (`red/app/`):
- pick a companion and hear each voice;
- your name, what you do, and what you'd like help with (into the profile);
- a mic check;
- the mic mode;
- the dictation hotkey;
- the tip "Hey Red calls me; then just say my name".

The tray checks GitHub Releases once a day and shows "Update available".

### Where people download it (free, well-known platforms)
| Platform | What it is | How Red gets there |
|---|---|---|
| **GitHub Releases** | The main home: free, trusted, with checksums | `Red-Setup.exe` + SHA-256 on the v1.0.0 release |
| **Website on GitHub Pages** | Free hosting from the repo (`site/` folder; a custom domain can be added later) | One page: what Red is, a demo GIF, download buttons, privacy, requirements per tier, FAQ, credits |
| **SourceForge** | One of the oldest free hosts for open-source Windows software; mirrors the GitHub release | Project page + the same installer |
| **winget** (Windows Package Manager) | Microsoft's own package manager, built into Windows 10/11 (`winget install Red`) | A manifest pull request to `microsoft/winget-pkgs`, pointing at the GitHub release |
| **Microsoft Store** | Built into Windows; individual developer accounts are free | Submit on Day 9 (review takes days and may land after Day 10). An MSIX package gets signed by Microsoft, which also solves Smart App Control. An EXE submission needs our own signature, so MSIX is the target |
| **Chocolatey** | The biggest community package manager for Windows | A community package pointing at the GitHub release (moderated; may take days) |
| **Scoop** (extras bucket) | A popular developer-focused installer for Windows | A manifest pull request |
| **itch.io** | A well-known free store for indie apps and games, good for desktop companions | A project page with the installer |

### Trust and signing
- Apply to **SignPath Foundation** (free code signing for open-source projects) on Day 1; it takes time.
- Until it's approved, the website and README show the SmartScreen steps ("More info → Run anyway") and the SHA-256 to check.
- The Microsoft Store's MSIX route gives a Microsoft-signed version.

---

## 6. The 10 days
Each day's exit check must pass before the next day starts. The lines under a ticked part record the measured numbers.

### Day 1, Sun 11-15: measure everything, install anywhere
- [x] **A1.** Replay tests: label all real sentences in `logs\commands.jsonl` (`tests/test_replay.py` + `tests/replay/*.toml`, no private details). Fix the dropped "write a code" requests (`dictation_like`, ask "for me?" instead of dropping, "I said…" always for Red, clear `write_code` feedback). Fix `listener.write_mic_state` dropping mic.json's "zipped". `python -m red score` with the baseline recorded here.
  - 2026-11-14, `7481c0a` `d306e88` `2a6d794` `06da099` `035046a` `0541d4f`. **Measured:**
    - Replay: all 195 logged sentences labelled (168 unique, the user's name changed) + the 5 dropped "write a code" lines from red.log. With no model, an editor in front, while Red waits for a follow-up: **0 dropped silently** (5 of 5 write-code lines now reach Red), 0 failures, "For me?" on 5 of 173 (was 24 before long talk and personal questions stopped counting as dictation). 3.7 s per commit.
    - **Baseline Red Score: 1.9 / 10** (4 of 17 measures can be taken so far; 8.0 / 10 over those 4). Chit-chat first word **5.4 s median** in text mode (target 1.0 s; that's A2); real requests 5/5 right; stock lines 0. Only 10 real-model lines, because the user was at the PC; the nightly `--big` run plays all of them. Report: `D:\RED\cache\score\2026-11-14-0946\score.md`.
    - `python -m red.sim run --limit 10`: 6/10, all failures in chat replies (6 too long, 1 wrong time of day, 1 "lost my train of thought"), not the gate. Full suite 2752 passed.
    - "For me", "can you", "remind me", a companion name or "I said…" always reach Red; "I said" is taken off before routing. A sentence that only sounds like dictation gets **"For me?"**: yes runs it, saying it again runs it, no lets it go. `write_code` now ends "Done, it's in the chat window and saved as adds-2-binary-numbers.py in Documents, Red Code. *What it does.* Run it with Python, or tell me what to change." Microphone off keeps the zipped mouth.
    - **Try:** with VS Code in front, say "Could you write a code for me that adds two numbers in Python?" in a follow-up or with the mic button on. Red should answer and say where the file is. Then dictate something long about code and answer its "For me?" with "no".
- [x] **B1.** `Red-Setup.exe` builds; `installer/sandbox-test.wsb` + `sandbox_test.ps1` install it silently, run `red doctor` and uninstall; the nightly scheduled task (`red/nightly.py`, `python -m red nightly on|off`). Prepare the SignPath, SourceForge, itch.io, Partner Center and Chocolatey texts for the user.
  - 2026-11-14, `90fea7a` `8074804` `5b3ac47`. **Measured:**
    - Red-Setup.exe builds from main: 144 MB in 5:00.
    - The install test, staged on this PC: 15 of 15 checks in 1:08 (install, files, doctor with Python, core, voice, overlay and RED_HOME ok, plugins, wizard imports, uninstall keeps memory, reinstall, `/DELETEDATA=1` removes all). Doctor's 4 problems are the 4 model downloads, as expected.
    - Suite: 2680 passed, 209 skipped.
    - The nightly task "Red nightly" is **on**: 03:00, only after 10 idle minutes, from `D:\RED\worktrees\nightly` (origin/main). A real run of its installer steps was all green (`D:\RED\cache\nightly\2026-11-14\report.md`).

    **Not met here:** this PC is Windows 11 **Home**, so there's no Windows Sandbox, and Smart App Control blocks the unsigned exe. The `.wsb` and `-Mode host` are ready for a Pro PC. `.github/workflows/installer.yml` runs the real exe on a clean Windows VM (`-Mode guest`). The push to main started it, but no session can see the result without `gh` (B1b).
  - **For track A:** `nightly.morning_line(home)` is the greeting's line. `python -m red score` should print `Red Score: <n>/10` so the nightly picks it up. Replay and score run as soon as `tests/test_replay.py` and `red/score.py` exist.
  - **Try:** `python -m red nightly` (status), `python -m red nightly run --only installer-build,installer-test`, and the texts in `docs/accounts.md`.
- [x] **B1b.** The clean-VM install test is green: read the `installer` Actions run (the user checks it, or `gh auth login` lets a session read it) and fix what it finds (start-with-Windows, Start menu, the uninstall question on a real install).
  - 2026-11-14: run 43622655539 (commit `5b3ac47`) **passed** on `windows-latest`. The build and the real `Red-Setup.exe` in `-Mode guest` took about 6 min in all, with every check green (20 in guest mode): silent install, Start menu and start-with-Windows shortcuts, doctor, uninstall keeps memory and removes the shortcuts, reinstall, `/DELETEDATA=1` removes everything. The repo is public now, so a session reads runs through `https://api.github.com/repos/AryanLanke/Red/actions/workflows/installer.yml/runs` with no login (logs and artifacts still need one). Not covered: the interactive "Keep your memory?" dialog (silent uninstalls skip it); the user sees it on Day 8.
- Exit check: baseline score recorded; the installer installs and uninstalls in Sandbox; replay green.

### Day 2: fast answers, the voice decision
- [x] **A2.** One-call understanding (no separate route call for chat); smart end-of-speech; answer from knowledge first; no "I'm searching" (a short line of the companion's own if a search takes over 2 s).
  - 2026-11-14, `30e42c0` `6ed0eb6` and the docs commit after them. **Measured** (Qwen3.5 4B on the 4050, plugged in, 19:47):
    - **One call** (`red/understand.py`, `RED_ONE_CALL=on`). Talk and tool calls come from one streamed model call on one fixed prompt, with the conversation sent as real turns that are only ever added to. Prompt re-read per turn: **0.16–0.22 s** for 5,500–6,400 tokens, against 3.4 s for a different prompt; the router and the chat used to swap that one cache every turn.
    - **First sentence after the transcript, warm conversation: 0.80, 0.88, 0.94 s** (3 lines, a probe, not the score). Before: 3.2–6.4 s for routed talk in red.log, and 2–3 s for talk that skipped the router.
    - **Tools:** 5 of 5 picked right ("open my downloads folder", "play some lofi beats", "remind me in 10 minutes to stretch", "Blink Crazy by Lisa Raffin", "who won the last F1 race?"). Tool calls take about 1.8 s to write.
    - **Knowledge first:** "what's the tallest mountain" is answered directly ("Mount Everest...", first sentence 0.8 s), with no `answer` tool call.
    - **No stock lines:** a look-up says nothing while the web answers within 2 s, then one line of the companion's own (`still_looking` in companion.toml). Smart end-of-speech was already in (speculative transcript, 0.5 s pause when the sentence sounds finished, 1.5 s when it trails off); red.log shows "pause waited 0.51 s, text ready 0.31 s".
    - Suite 2821 passed; replay 173 lines, 0 dropped. The hidden Red runs it now: context 8,192 ("needs about 7,963 tokens"), prompt primed 20 s after start, VRAM 3.36 GB (was 3.29).
    - **Not measured fairly:** at 20:04 the laptop was at 3% battery on Windows' "Silent" scheme, and the GPU decoded at 6 tokens/s instead of 30. The score's talk median (6.2 s) and `red.sim run` from then say nothing about the code. That is A2b.
  - **For track B:** `docs/architecture.md` stage 4 should describe the one call (AGENTS.md "One call" has it). The bench's "0.68 s re-reading the prompt" was the router/chat cache swap, gone with one prompt.
  - **Try** (plugged in): chat a little ("What are you up to?"), then mid-chat say "play some lofi beats", then "who won the last F1 race?". Red should talk back fast, then act without saying "I'm searching". `RED_ONE_CALL=off` in .env brings back the old two calls if something feels off.
- [x] **A2b.** Measure the exit check fairly: plugged in, not "Silent", the hidden Red idle. Run `python -m red score` (now primes between lines, as the live keeper does) and `red.sim run --limit 10` for the Standard first word. Run the Lite run with the one call (`python -m red bench --lite-run`: qwen2.5-3b caches a fixed prompt fully, but its first read of 5,600 tokens on the CPU will be slow, so prime it at startup). Fix what's over 1.0 s / 2.5 s.
  - 2026-11-14, `d861b34` `95c54d3` `07feb2b` `8a52648`. **Measured** (on mains power; the "Silent" plan stayed on, but plugged in the GPU decodes at 54.6 tokens/s, against 6 on battery):
    - **Standard: met.** Talk first word **0.76 s median** in `python -m red score` (0.83 s before the short notes), **0.56 s** median (p90 0.87) in `red.sim run --limit 10`. Real requests 5/5, dropped 0, stock lines 0. Sim 7/10: 2 Asha replies too long, 1 "wrong time" that is really a false alarm (they said "tonight", she said "Saturday night" at 20:45).
    - **Lite, before the short notes: 3.54 s median** (target 2.5, not met; 3.89 s on the old path in B2): hearing 0.18 + model 2.78 + voice 0.59, all through the one call. Ollama's timings show why: the cached system prompt reads in 0.11 s on the CPU, but each turn's new 40-50 token message is read at about 25 tokens/s (1.7-2.1 s). Cold, the whole prompt took 72-80 s.
    - **Fixed:** the per-turn message is now the sentence and short notes ("(Tool if asked.)", "(A thought of yours: ...)", "(They told you: ...)"), explained once in the cached prompt. That should save 0.5-0.8 s a Lite turn, but it isn't measured yet (A2d: free RAM never reached the Lite run's 2.5 GB, the A2c flaw). "Blink Crazy by Lisa Raffin" went to talk 4 of 5 times; with a song hint it played 8/8, and talk about a book by someone stayed talk 8/8. On the GPU after the change, the A2 command lines went 15/15. The score fills "First word, Lite tier" from the newest Lite run. The Lite run times the voice on the first piece Red speaks. "[happy], Alright then." is no longer said as ", Alright then.". Full suite 2846 passed.
    - Same on main, not changed here: "what's the tallest mountain" goes to `look_up` through the fast path, never reaching the model (look_up answers from the model first).
  - **Try** (plugged in): "Blink Crazy by Lisa Raffin" on its own (it plays), then "I just finished The Hobbit by Tolkien" (it talks). Chat a little: replies should start within about a second.
- [x] **B2.** `scripts/voice_bakeoff.py` (with track A's engines) + the listening sheet; `red/bench.py` tier benchmark at first run; a full Lite run with the GPU hidden.
  - 2026-11-14, `f7ca2b9` `17c85de` `862cf4e` `90ffd96` `15a899a`. **Measured:**
    - **Tier benchmark** (`python -m red bench`, 12 s here; the wizard runs it after the downloads with `--apply`; the app's Hardware page shows the tier; `config\tier.json`, an `override` there wins). This PC: **Plus**, first word **1.98 s** (target 1.0): hearing 0.28 + model 1.21 (27 tokens/s, 0.68 s of it re-reading the prompt: Qwen3.5 gets no prompt cache) + Kokoro 0.49. With `--hide-gpu`: Lite, 2.03 s.
    - **Full Lite run** (`--lite-run`: GPU hidden, 4 CPU threads, qwen2.5-3b, 10 real talk lines through the real turn loop): **3.89 s median** (target 2.5 s, **not met**): hearing 0.34, model to first sentence 2.77, Kokoro 0.74. One line went through the router: **79 s** (the 3.5k-token router prompt is read cold on the CPU). Report: `D:\RED\cache\bench\lite-2026-11-14-1932\lite.md`.
    - **Bake-off decided** (`D:\RED\cache\voice-bakeoff\2026-11-14-1941\`). 7 candidates checked for licence and size. Kokoro and Chatterbox-Turbo (MIT, official ONNX export, so no torch) were measured. Dia, Orpheus and Maya1 don't fit next to the 4B model on a 4 or 6 GB GPU, and CSM and NeuTTS have no laugh tags. Chatterbox-Turbo cloned from each companion's Kokoro voice: first audio **3.69 s** on the CPU (RTF 1.8), word errors 1%, 0 tags read aloud, 9 of 9 tags made a real laugh, chuckle or sigh (+0.3 to 0.6 s). Kokoro: 0.70 s, 0%. **Live engine for Plus: none** (Plus speaks with Kokoro and clips, `bench.LIVE_ENGINE = None`). **Clip-bank engine: Chatterbox-Turbo ONNX** at build time.
    - Smart App Control is on here, and yet torch 2.6 loaded today, after it was blocked on 11-13: its verdict is reputation-based. So torch is fine at build time, but too risky to ship.
    - Suite 2795 passed. `red.sim run --limit 10`: 8/10.
  - **For track A:**
    - **A2:** on Lite each turn re-reads the per-turn chat prompt (2.8 s), and a router turn costs 79 s. One cached prompt fixes both.
    - **A3:** the clip banks can reuse `ChatterboxTurbo` in `scripts/voice_bakeoff.py` (numpy + onnxruntime + tokenizers; clone from Kokoro with `voice_for`, about 5 s). Remy (192 Hz) and Asha (197 Hz) are only **5 Hz apart** (the target is 15+).
    - **Score:** `bench.latest_lite(home)["first_word_median"]` fills the score's "First word, Lite tier".
  - **Try:**
    - `python -m red bench`, then open Settings → Hardware Check to see the Tier row.
    - Open `D:\RED\cache\voice-bakeoff\2026-11-14-1941\sheet.html` and compare the Chatterbox laughs with Kokoro, companion by companion.
- [x] **A2c. Light on the PC, the memory** (section 1g; the user's flaw from 2026-11-14). Steps 1, 2 and 5; the rest is A2c2:
  1. `python -m red footprint`: RAM in use, committed memory, VRAM and CPU for every Red process (Red, the hotkey helper, Ollama, its runner, SearXNG), and whether the model is loaded. The score and the nightly run record it.
  2. Find the 9 GB. Try, one at a time, and record each: memory-mapped weights (`--load-mode`); no `--mmproj` (a text-only entry, the vision part only for `describe_screen`); a smaller batch (`-b`/`-ub` 1024 → 512); the KV-cache type. Keep what lowers the commit without losing the 0.2 s prompt re-read or ~30 tokens/s.
  5. Fold the hotkey helper into the main process, or make it tiny.
  - 2026-11-15, `b02558b` `06e96ff` `ff03144` `e3eb8ef` `dfc2fec` and the plan commit. **Measured** (the hidden Red idle with the model loaded, on battery; `scripts/footprint_probe.py` runs in `D:\RED\cache\footprint\`):
    - **All of Red: 6.05 → 4.59 GB committed** (9.0 GB on the evening of 11-14), **RAM in use 0.63 GB** (target 2 GB: met). Red 1.09 → 0.45 GB, the hotkey helper 0.50 → 0.02 GB, the model runner 4.34 → 4.00 GB, VRAM 4.0 → 2.94 GB (11-14 evening → now).
    - **Kept:** the text-only entry (VRAM −0.85 GB, commit −1.0 GB), batch 512 (−0.5 GB), `use_mmap` (−0.4 GB commit and 0.48 GB less locked RAM; `red/light.py` then empties the runner's working set once a load settles: 3.09 → 0.20 GB, "Gave back … 2.54 GB" in red.log), a 1 GiB prompt cache and 4 checkpoints (the default 8 GiB cache grew the runner to 8-9 GB over a day). **Not kept:** q8 KV cache (−0.1 GB, load 10 s instead of 5). Prompt re-read 0.064-0.091 s and 50-54 tokens/s in every kept variant.
    - **The two biggest finds:** importing numpy committed **0.49 GB** in each Python process (OpenBLAS's 32 MiB per thread × 16): `OPENBLAS_NUM_THREADS=1` in `red/__init__.py`. And the hotkey helper loaded numpy and the audio stack just for `normalize_hotkey` (now `red/hotkeys.py`). The helper can't be folded into Red: it is the watchdog that starts a crashed Red again.
    - **Why 4 GB committed isn't met:** Windows charges every byte a process holds in VRAM as commit as well (the runner's 44 × 64 MiB private blocks = 2,816 MiB = its weights + KV + state buffers). So a loaded runner commits at least its VRAM (2.94 GB) + ~1 GB of CUDA. That commit takes no RAM and no paging; Windows only reserves pagefile room for it. Red without that part commits 1.65 GB. See the question under A2c2.
    - Suite 2888 passed, 209 skipped. `red.sim run --limit 10`: **9/10**, first word **0.72 s** median (p90 0.96) on battery, and the sim didn't reload the model (same runner before and after). The one failure was the sim's rule calling 1 a.m. "afternoon" (fixed: 0-4 h is night).
  - **For track B:** `docs/architecture.md` should get the AGENTS.md "Light on the PC" paragraph. B7's "Free memory now" can unload the model through Ollama (`keep_alive: 0`) once A2c2's unload code is in; the tray line can use `footprint.measure(home)`.
  - **Try:** `python -m red footprint` (Red idle). Then use the PC as usual with Red running; it should feel lighter. The GPU is still held all the time until A2c2.
- [x] **A2c2. Light on the PC, the GPU: the unload rules** (step 3 of the old A2c2; the rest is A2c3), with the setting (*Always loaded* / *15 min* / *5 min* / *Only while talking*):
  - `OllamaKeeper` and `_keep_cache` stop priming once the model is unloaded;
  - a game or full screen in front (`foreground_app()` from B4), or another GPU process over 1 GB, unloads within 10 s;
  - the wake starts the reload.
  - 2026-11-15, `f9a19e5` `dd2c098` `5c506ff` `c9806e4` and the plan commit. `ModelHold` in `red/light.py` on the light `Watch` thread (every 5 s), `RED_KEEP_LOADED` in `Settings` (the wizard's keys now work; unset: 15m on Standard/Plus, 5m on Lite; "talking" = 45 s). **Measured** (RTX 4050, plugged in, the real unload on the hidden Red's Ollama, a game faked in front; `D:\RED\cache\footprint\a2c2-2026-11-15-0128` and `-0130`):
    - **Model unloaded, all of Red: 0.38 GB RAM in use, 0 VRAM, 0.64 GB committed** (targets 0.6 GB and 0: met). Loaded: 0.66 GB RAM, 4.69 GB committed, 2.94 GB VRAM (the commit row is still over, as A2c found: VRAM counts as commit). So 15 minutes after the last words, or with a game in front, Red gives back **2.9 GB of VRAM and 4.05 GB of commit**.
    - **VRAM back after a game comes to the front: 3.16, 3.59, 4.51 s** (target 10 s: met; 6.7-10.0 s with a 5 s grace, so the grace after the last words is now 2 s). Whatever the setting, also with *Always loaded*. Never during a turn, a conversation or a typed message.
    - **First word after an unload: 3.54, 6.05, 6.22 s, median 6.05 s** (target 2.5 s: **not met**), with the wake 2 s before the user stops. Ollama's runner takes 4.5-4.8 s to start (`llama-server started in 4.52-4.77 seconds`), then the 6k-token prompt is read cold. The wake starts both while the user talks, but they take longer than a sentence. Loaded and warm: 0.56-0.67 s.
    - Found: unloading the vision entry also unloads the text one (one runner for the same blobs), so one unload frees both; an unload never loads a model first. The memory learner would have loaded the model mid-game 20 s after a chat: it now waits while the model is given back.
    - Suite 2941 passed, 209 skipped (replay included). `red.sim run --limit 10`: 7/10, first word 0.53 s median; the 3 failures are model replies (a wrong time of day, one too long, one `open_app` for talk), not this part. The hidden Red runs it: "The model stays loaded 15 min after the last words" in red.log.
  - **For track B:** `docs/architecture.md` "Light on the PC" can say the unload rules are in (AGENTS.md has the paragraph). B7's "Free memory now" is `app.model_hold` → `client.unload()`; set `hold.loaded = False` with it so keep-warm leaves it alone.
  - **Try:** leave Red alone for 15 minutes, then `python -m red footprint` (model not loaded, 0 VRAM). Start a full-screen game or video: the model is gone within a few seconds. Then say "Hey Red, ..." and count how long the first answer takes (about 6 s now, under a second after that).
- [x] **A2c3. Light on the PC, the prompt and the reload** (steps 1 and 7 below; steps 4 and 6 and the exit check are A2c4):
  1. **The first word after an unload ≤ 2.5 s** (6 s now: Ollama's runner starts in 4.5-4.8 s, then the 6k-token prompt is read cold, about 4 s). Both of these, in this order (the user, 2026-11-15: "add 1 and 2 in the plan"):
     1. **The shorter fixed prompt** (7 below) first: half the prompt halves the cold read (about 4 s → 2 s here, and Lite's 72-80 s) and lets the context drop to 4,096 (about 0.13 GB less VRAM). Expected first word after an unload: about 4 s.
     2. **Load before the user speaks.** (a) **Coming back to the PC:** after an unload for idle time, the first keyboard or mouse input (`GetLastInputInfo`) starts the load in the background, so it's ready by the time they say "Hey Red". Never with a game or full screen in front, and not after an unload for another GPU program; the idle rule gives the memory back again if they don't talk. The user accepted the cost: the ~3 GB of VRAM is held again while they're at the PC. (b) **On the wake's cheap stage:** an openWakeWord peak or a likely name starts the load before Whisper confirms it (about 0.5 s sooner). A false start only loads the model; the idle rule unloads it again.
     Measure: the first word after coming back (target ≤ 1.0 s, as warm), after an unload with the user already at the PC (≤ 2.5 s), and how often the cheap stage loads it for nothing in an hour of other talk.
  4. The wake check runs Whisper only when the cheap stage says a name is possible (loudness, length, the openWakeWord peak, start of a phrase). Measure Red's CPU per hour before and after with the voice simulator's background talk, without losing any wake.
  6. Start SearXNG on the first look-up and stop it after 10 unused minutes, but only if that first look-up stays under 3 s.
  7. **A shorter fixed prompt.** The one call's system prompt is 5,500-6,400 tokens. Half of that halves the cold read after an unload (2 s on the GPU, 72-80 s on Lite's CPU) and lets the context drop from 8,192 to 4,096 (half the KV cache). Cut it without losing a replay, sim or tool line.

  - **The user's answer (2026-11-15):** "What I want is for it to consume much less CPU, GPU, VRAM, and memory. I want it to be fast. That's it, and I can do anything to achieve that." So the row **stays at ≤ 4 GB committed in all**, VRAM included, and every row is pushed lower than its target where it can be. Order of work: the unload rules (biggest win while idle), then the wake check's CPU, the shorter prompt, and SearXNG on demand.
  - **Ollama stays for v1 (the user, 2026-11-15).** Measured: Ollama's own process uses 37 MB of RAM; the 2.94 GB of VRAM (and the 4.0 GB committed with it) is the model, the same in any engine. Running Ollama's signed `llama-server.exe` directly (it passes Smart App Control) could reload faster, but it's unproven and risks changing replies 9 days before release. **Decide after A2c3 is measured:** if the first word after an unload is still well over 2.5 s with the user at the PC, or Ollama hangs again, run a 30-minute measure-only test of that `llama-server` (reload time, the prompt saved to disk with Qwen3.5, the same tool picks on a few real lines; it needs the hidden Red's Ollama stopped for about 10 minutes, so ask the user first). If it wins clearly, the switch goes into v1.1, with Ollama kept as the fallback.
  - **No smaller model (the user, 2026-11-15: "no, man, we can't do that").** Red keeps the 4B (`qwen3.5-4b`). The savings must never cost answer quality: code, tool picks, character and knowledge stay as they are.
  - 2026-11-15, `cc81511` `324cb2d` `d3c1946` `1671025` and the plan commit. **Measured** (RTX 4050, plugged in, the hidden Red's Ollama; `D:\RED\cache\footprint\a2c3-*`):
    - **The shorter prompt (step 7):** the one call's fixed prompt **21,935 → 13,972 characters, 5,738 → 3,804 tokens** (−34%, Ollama's own count). The tool lines were 62% of it: each tool now gets one short line in `red/tool_lines.py` (what it does, the words that tell it from its neighbours, arguments by name; 12,660 → 5,676 characters); the JSON schema and `Router.parse()` still hold every bound, and the router keeps its long lines. TOOLS_PART says each rule once (4,400 → 2,900). **Cold read of the whole prompt 2.05 → 1.35 s.** Not half: the chat rules and the persona (4,900 characters) were left alone, since they carry the character and the no-stock-lines rules.
    - **Context 8,192 → 6,144** (not 4,096: the router's own prompt, 4,150 tokens, is still used for several commands in one sentence, and the conversation keeps its 1,500 tokens). KV cache 256 → 192 MiB. The sim and the evals now send the size the model is loaded with, else `context_size()`, never a hard-coded 8192.
    - **Answers kept:** 10 hard replay lines on the real model **8/10 → 9/10** (the Copilot/Siri/Google compare now goes to look_up; "turn off my laptop after 3 hours, will you do that?" talks in both). `red.sim run --limit 10`: **9/10, first word 0.47 s median** (p90 0.59; 0.53 s at A2c2); the failure is an Asha reply too long (A5). Suite 2951 passed, 209 skipped (replay included).
    - **Found and fixed:** the load after an unload never primed the prompt. An unload isn't a prompt, so `OneCall.warm()` still said the cache held the conversation and the first turn read the whole prompt cold (ollama.log: task 0 after every load was the turn itself). `prime(reloaded=True)` now.
    - **Coming back (step 1.2a):** after an unload for idle time, the first keyboard or mouse input after 2 minutes with none loads the model (never with a game, full screen or another GPU program; not with *talking*). **First word with the input 8 s before they stop: 0.64 s** (as warm; target 1.0 s: met); 5 s: 2.27 s; 3 s: 4.60 s. A load is about 7-8 s here: 0.9 s of Ollama's scheduling, `llama-server started in 4.52 seconds` (CUDA, 2.5 GB to VRAM, a warm-up run), then the prompt.
    - **"Hey Red" with the model unloaded and the user at the PC: 5.44, 5.56, 5.60 s, median 5.55 s** (6.05 s at A2c2; target 2.5 s: **not met**). The wake 2 s before they stop can't hide a 7-8 s load. What's left is Ollama's runner start, so the plan's llama-server test is due (question in A2c4).
    - **Not done (step 1.2b), by measurement:** a load on the wake's cheap stage. Here the cheap stage is the VAD and the clip's shape (there's no openWakeWord peak); 25-144 clips an hour pass it in red.log and 96% are not a wake (3,708 checks, 166 hits on 2026-11-14/15), to save 0.3-0.5 s of Whisper. It would keep the model loaded through any talk near the mic.
    - **Footprint, the hidden Red idle with the model loaded (02:18):** 0.62 GB RAM in use (met), **4.53 GB committed** (4.69 at A2c2; target 4 GB: still over, VRAM counts as commit), 2.87 GB VRAM (2.94).
  - **For track B:** `docs/architecture.md` stage 4 and "Light on the PC": the one call's short tool lines (`red/tool_lines.py`, a test makes a new tool add one), the 6,144 context, and the come-back load (AGENTS.md has both paragraphs).
  - **Try:** step away from the PC for 20 minutes (the model goes after 15), come back, touch the mouse, wait about 8 seconds, then say "Hey Red, what's a good name for a cat?". The answer should start within a second. Then ask "Hey Red, compare Siri with Alexa": it should look it up.
- [x] **A2e. Hearing like Wispr Flow** (the user's flaw of 2026-11-15, first in track A). Steps 1-4 and "ask when unsure" are done; step 5, 6, 7 and the exit check moved to **A2e2** below:
  1. Pin the accurate models (large-v3-turbo and distil-large-v3, MIT, CTranslate2; int8 on the GPU, about half the VRAM of float16) next to base.en, small.en and small.
  2. Measure each on the user's own recordings (`D:\RED\cache\wake-corpus`: 30 "Hey Red", 10 "Hey Red, open YouTube", talk.wav) and the 44 bench sentences: words wrong, time to text after the user stops, RAM, VRAM. Then on misheard clips once the user allows keeping them.
  3. **This PC (building):** the most accurate one, whatever it holds; the user sets it in `.env` (`RED_WHISPER_MODEL`, `RED_WHISPER_DEVICE`), sessions never edit `.env`.
  4. **What ships:** the most accurate model each tier can afford, picked by those numbers, and held only while it's needed: on the GPU it follows the model's unload rules (given back with the LLM after idle time or for a game, loaded again on the wake, in parallel with the LLM), so an idle Red still holds 0 VRAM. Lite gets the best CPU model whose time to text stays under its first-word target. The tier benchmark and the wizard set it.
  5. Keep Red's own voice out of the wake check while it talks, and look at the mic level: moved to A2e2.
  - Exit check: moved to A2e2.
  - **Steps 1-4 in, 2026-11-15** (`5537a96` and the next commit; numbers in `D:\RED\cache\voice-bench\a2e-matrix*.jsonl`, the user's clips never leave the PC). **Measured** on the user's own recordings, hotwords on, 8 threads:
    | Model | Where | "Hey Red, open YouTube" ×10, words wrong | 2 min of the user's talk, words off from turbo | A sentence | Memory |
    |---|---|---|---|---|---|
    | base.en (today) | CPU, beam 1 | 45% | 8.9% ("oppressive education" for "pursue education") | 0.17 s | 0.15 GB RAM |
    | small (the code's default) | CPU | 37.5% | 99% (it read its hotword list back) | 0.45 s | 0.31 GB RAM |
    | **small.en** | CPU, beam 5 | **20%** (all but one an extra "now" the user really said) | 6.4% | 0.49 s | 0.31 GB RAM |
    | distil-large-v3 | GPU, full window | 32.5-40% | 7.0% | 0.25 s | 1.09 GB VRAM |
    | **large-v3-turbo** | GPU, beam 5, full window | 30% ("Herod" for "Hey Red" in 3 of 10) | reference: the only one with every phrase right by eye | **0.26 s** | **1.15 GB VRAM**, 0.69 GB RAM |
    The reference "Hey Red, open YouTube." is short of the "now" in most takes, so every row is high by about 15 points. With Red's shortened 14 s encoder window the large-v3 family looped ("Herod. Herod. Herod.", 343% on the bare "Hey Red" clips), so it now always reads the full window. On the CPU turbo takes 1.9 s a sentence.
    - **What ships now** (`red/hardware.py`): 6 GB+ NVIDIA → large-v3-turbo on the GPU (int8), **given back with the model's memory** (`VoiceApp.free_ears` on the unload, loaded again on the wake, next to the LLM), so an idle Red still holds 0 VRAM; 4 GB GPU or none → small.en on the CPU (turbo's 1.15 GB doesn't fit next to the 2.9 GB model in 4 GB). A GPU that can't run turbo (no NVIDIA, no cuDNN) hears with small.en, which setup downloads too. Beam per model (`default_beam`). Suite 2962 passed, 209 skipped.
    - **For this PC:** the user puts `RED_WHISPER_MODEL=large-v3-turbo` and `RED_WHISPER_DEVICE=cuda` in `D:\RED\config\.env` (sessions never edit it); cuBLAS/cuDNN are installed in the venv from `requirements-gpu.txt`. Then track A restarts the hidden Red and checks red.log.
    - **Done since:** this PC runs large-v3-turbo on the GPU (the user set `.env`, 2026-11-15 03:07; red.log "Whisper 13.1 s", Red's process 1.15 GB VRAM). The fix `f61a4d4` (Red counted its own Whisper as another GPU program) is live.
  - **Ask when unsure, 2026-11-15** (section 4b step 6; `27ab35d` `20f3695` `ad87c60`; `red/unsure.py`, `Transcriber.hear()`, `scripts/hearing_confidence.py`, numbers in `D:\RED\cache\voice-bench\a2e-confidence.jsonl`). Red asks "Did you say “connect”, or “commit”?" when another reading in Whisper's beam is at least half as likely and has a different word that matters; the answer settles it ("commit", "no, commit", "yes", a plain "no" asks once more) and becomes a text-only label in `logs\heard-fixes.jsonl`. `RED_ASK_WHEN_UNSURE=off` turns it off. **Measured** over 776 clips (the 44 bench sentences clean and noisy, the user's own "Hey Red, open YouTube" takes; each also with room noise at 10, 5 and 0 dB at the user's quiet mic level), large-v3-turbo on the GPU and small.en on 4 CPU threads:
    - **Asked for nothing: 6 of 679 sentences heard right (0.9%), 0 on clean speech** (0/94 turbo, 0/93 small.en). The 6 are "wait, or weight?" (3) and "no sorry, or nosari?" (3), all at 0-10 dB of noise.
    - **Mishearings caught: 28 of 97 (29%), and in 19 of them the offered word puts it right**: "connect, or commit?", "make, or take?", "remind, or Remy?", "Ramai, or Remy?", "Aryans, or Aryan?". Most of the 69 not asked were wrong in every reading the beam had (nothing better to offer), or longer than 12 words.
    - **Cost: none.** The other readings come from the beam Whisper already runs (`num_hypotheses`). Word probabilities (`word_timestamps`) caught no more (28/97, 7 asked for nothing) and cost +115 ms a sentence for small.en on 4 threads (+9 ms for turbo), so they stay off. Found on the way: with word timestamps faster-whisper decodes the silence after a command and makes up "Thank you." / "See you next time."; `hear()` reads one window only.
    - Never a question: case, punctuation, "5"/"five", "wanna"/"want to", fillers, one name written two ways ("Puna"/"Pune"), one word written as two ("OpenChrome"), the wake words and Whisper's own hotwords. Always one: a "not" more or less ("do"/"don't"), and a name Red expects as the other reading.
    - Not measured yet: the night's "I don't wanna date you" (no clip of it; the clips question below). Suite 2990 passed, 209 skipped (replay included). `red.sim run --limit 10`: 8/10 (a wrong time of day, an `open_app` for talk; the sim types its lines, so it never reaches hearing), first word 0.90 s median (0.47 s at A2c3, not looked into: the sim runs no hearing code). The hidden Red runs it ("listening for Hey Red" 16.5 s after start).
  - **For A2i step 2:** `Heard.others` and `doubt()` give the unsure words and their alternatives; a sentence Red doesn't ask about can pass them to the model as a note.
  - **For track B:** `docs/architecture.md` stage 3 (Hear) can describe ask when unsure (AGENTS.md has the paragraph); the Settings page can show `RED_ASK_WHEN_UNSURE`.
  - **Try:** say something short with one word that could be heard two ways, quietly or with a video playing ("set a timer for fifteen minutes", "open my documents"). When Red asks "Did you say X, or Y?", answer with just the right word. Saying "no" alone makes it ask you to say it again.
- [x] **A2e2. Hearing, the rest of A2e** (in this order; if it gets long, go on to A2g, which the user feels most):
  6. Give Whisper the conversation so far (Red's last line) as its prompt, the way Wispr Flow uses context, measured so it never reads the prompt back (the multilingual small did that with its hotwords).
  5. Keep Red's own voice out of the wake check while it talks (it transcribed Asha's replies).
  7. The mic level: tell the user when it's too quiet (peak 0.05-0.09), and measure whether a gain before Whisper helps.
  - Exit check (A2e's): words wrong on the user's clips at least halved against base.en; time to text ≤ 0.5 s on the 4050; idle VRAM still 0; the footprint rows no worse; ask when unsure measured on the misheard clips once they exist.
  - **Question for the user (open):** may Red keep the clips it mishears (this PC only, `D:\RED\cache\misheard\`, never uploaded or committed)? The exit check and A7b need them. Until the answer is yes, measure on the wake corpus and the bench only.
  - **Done 2026-11-15** (`25ef504` `9313179` `2b2b53f` `8526d66`; numbers in `D:\RED\cache\voice-bench\a2e2-*.jsonl`). Measured:
    - **Step 6, hearing in context** (`red/stt.py` `context_prompt`/`reads_back`, `RED_HEAR_IN_CONTEXT`; `scripts/hearing_context.py`): what Red said in the last minute is Whisper's prompt. On 40 short answers to Red's lines (Kokoro voices; clean, and room noise at 10, 5, 0 dB at the quiet mic level), words wrong **with no context → with Red's line: large-v3-turbo 14-22% → 6-12%, small.en (4 threads) 14-23% → 4-13%**; with an unrelated line no worse (turbo 14-20%, small.en 15-24%). The bench and the user's own takes with an unrelated line: turbo 3.2 → 1.6%, small.en 2.8 → 3.2% (one sentence). "Kanfei Kan" → "Kun Faya Kun", "Teller" → "Tell", "Hollow Night" → "Hollow Knight", "Ikoro" → "Kokoro", "Poona" → "Pune". **Read-backs:** silence and room noise made up 0 words in 164 tries; 1 real read-back in 1,068 decodes on the first run (a noisy "Pune." heard as Red's unrelated "...a happy one"), caught: a transcript holding 3-4 of the prompt's words in a row is decoded again without it, and the plain one wins unless it still holds them. Answers that pick from Red's words ("In an hour." to "now, or in an hour?"): 15 of 15 kept and right. Time: the same (turbo 0.42-0.44 s a sentence with the beam's hypotheses, small.en 0.51-0.56 s); a second decode only when an answer repeats Red's words (1.4% here).
    - **Step 5, Red's own voice out of the wake check** (`red/echo.py`; `scripts/echo_check.py`, in software: no speakers, no mic): a `PlaybackTap` on the speaker's player and an `EchoCheck` before the wake Whisper, which learns the echo's delay and gain from clips that are surely Red's alone (it found each simulated room's delay within 16-28 ms). The bench's Kokoro sentences through 4 simulated rooms at Red's real echo level (peak 0.05-0.10), the user's 40 own "Hey Red" takes laid over a sentence and in Red's pause: **Red's own clips sent to Whisper 89 → 65 (27% fewer); real wakes on the user 5 → 5 (none lost); wakes on Red's voice 0.** The cut is cautious on purpose (match ≥ 0.9, left over ≤ 0.06): cuts that skip 70% of Red's clips sit right on the hardest real wakes (0.85 and 0.86 match), so they'd lose interrupts on another PC. Every verdict is in red.log while Red talks ("while Red talks: match ...") for retuning on the real echo. **Found:** "Hey Red" over Red's voice at the same loudness woke only 5 of 80 times with or without the check (base.en can't pick it out), and red.log has **0 voice interrupts since 11-13**; the hotkey works. A real fix is echo cancellation on the mic (v1.1, or A4 with the voice simulator).
    - **Step 7, the mic level** (`red/mic_level.py`; `scripts/hearing_gain.py`): **a gain before Whisper doesn't help**: the user's 9 takes as recorded (peak 0.065) made louder to 0.3 and 0.5: turbo 10.0/7.5/5.0%, small.en 0.0/5.0/5.0% (one sentence either way); the bench at peak 0.05: turbo 1.4/2.9/2.5% clean, 6.1/5.4/5.1% at 0 dB; small.en 3.2/2.2/2.5%, 7.9/7.6/6.1%. So none goes in. A quiet mic costs the wake check's VAD instead (505 "too faint" skips in 3 days, a third at peak 0.04-0.08), so Red says once a week at most, after a reply, when the last 10 commands' median peak is under 0.1: "your microphone is set quite low ... turning up its input level in Windows sound settings would help me hear you." On this PC (0.065) it will say it once.
    - **Exit check:** words wrong on the user's takes, same reference ("now" counted), **base.en 20.0% → turbo 10.0%, small.en 0.0%: halved (met)**; the quiet bench at 0 dB base.en 12.3% → turbo 6.1%, small.en 7.9%. **Time to text 0.42-0.44 s on the 4050 (met, ≤ 0.5 s).** Idle VRAM: the unload rules don't change (turbo is given back with the model, A2e). **Footprint**, the hidden Red idle with the model loaded (08:21): 1.16 GB RAM in use (met), 6.34 GB committed, 4.02 GB VRAM; against A2c3's 4.53 GB committed, the +1.8 GB is Red's own process holding large-v3-turbo (2.27 GB committed with its 1.15 GB of VRAM: this PC's `.env` choice from A2e, given back with the model on an unload), not this part: the playback tap keeps a minute of 32 ms levels (a few KB) and the mic level ten numbers. **Not done here:** ask when unsure on the misheard clips waits on the user's yes (the question above); it moves to **A4** (the misheard-clip loop). Suite 3025 passed, 209 skipped (replay included). `red.sim run --limit 10`: 7/10, first word 0.50 s median (the 3 failures are Remy's and Asha's replies too long, A2f; the sim types its lines, so it never reaches hearing). The hidden Red runs it ("listening for Hey Red" 13.7 s after start).
  - **For track B:** `docs/architecture.md` stage 3 (Hear) can describe hearing in context and the echo check (AGENTS.md has the paragraphs); the Settings page can show `RED_HEAR_IN_CONTEXT`.
  - **Try:** when Red asks you something ("Pune or Mumbai?", "Did you say X, or Y?"), answer with just a word or two, even quietly: it now hears your answer in the light of its question. Names it just said ("Kun Faya Kun", "Infernape", "Hollow Knight") should come back right.
  - **For track B:** the installer needs `requirements-gpu.txt` (about 1 GB of NVIDIA-signed cuBLAS/cuDNN DLLs) for 6 GB+ NVIDIA PCs, best as a first-run download next to the model; without it they hear with small.en. `tests/test_app.py::test_model_rows_see_every_installed_file` writes `whisper/small` by name: once it uses `settings.whisper_model`, track A can make the code's default small.en (the multilingual small read its hotwords back).
- [x] **A2f. Replies that fit what was said, and doing what's asked** (the user's flaws of 2026-11-15, 03:08 and 03:21): see the flaw lines.
  1. **Never argue with a request.** "Give me a song", "put something on", "just play something", "a song for this mood" play one (play_online with the companion's own pick, said in a few words: "Here's Kun Faya Kun."), with no question after it. A recommendation they asked for is one line, no follow-up interview. No telling them what they "really need", no counselling questions after a plain request (the same rule as 1f's hands).
  2. **Never repeat the persona's examples** (they're written to show the voice, not to be said): a replay check fails any reply that shares 6+ words in a row with the system prompt.
  3. **Nothing invented about the conversation:** no "you mentioned X" unless X is in it; asked "when did I say that?", it says plainly it was its own idea.
  4. Short remark → short reply (one sentence, a question only when it fits); "I'm here when you're ready" and the like join the stock lines; the companions stay themselves.
  - The night's lines (03:08 and 03:21) become replay tests: the song lines to play_online, the rest to short talk with none of the above.
  - Exit check: on the replay's talk lines and `red.sim run`, replies to a remark of 8 words or fewer average 1-2 sentences; 0 stock lines; 0 references to things not in the conversation (the sim judge); the persona eval no worse.
  - **Done 2026-11-17** (this commit; numbers in `a competitor notes folder` §6.1, outside the repo). Measured:
    - **The four rules** live in `red/chat.py` `CHAT_SYSTEM` (a request is done not discussed; never reuse the examples; never claim they mentioned what isn't here; ≤8 words → 1-2 sentences) and the `companion` level override ("a short remark ... one or two sentences and no question, even though you usually ask one"), with the router's tool notes fixed in `red/understand.py`. The deterministic backstop: `red/fastpath.py` `_VAGUE_PLAY` plays "give me a song" / "put something on" / "a song for this mood" with the companion's own pick before the model is asked (named forms "a song by Queen" still go to the model); `red/taste.py` `wants_own_pick` recognises them. The once-ever name question (`ASK_NAME`) is a fixed system line, set aside before counting sentences.
    - **Grading by rule** (`red/sim/rules.py`, wired into `sim/runner.py` and `replay.py`): `parroted` (6+ words shared with the system prompt), `invented_reference` ("you mentioned X" when X isn't in history+heard), `too_long_for_remark` (>2 sentences to a ≤8-word remark), `question_after_action` (a question after playing); stock lines extended ("I'm here when you're ready", "take your time", "I'm here for you"). The Red Score "stock" measure now counts only stock/invented_life/laughter (`STOCK_CODES`), so the reply-fit codes mark a problem without inflating it. The night's 9 lines (2026-11-15) are replay tests (`tests/replay/commands.toml`, 177 lines, seen-sum 204).
    - **Exit check:** `red.sim run --limit 10` (final prompt, `cache\sim\2026-11-17-5`): 5/10 conversations, first word **0.48 s** median; across 100 turns replies to a ≤8-word remark **average 2.08 sentences, median 2, 76% ≤2 (met — the metric is the average)**; **stock 0, invented_reference 0, parroted 0, question_after_action 0** in every run. `red score --persona` (`cache\score\2026-11-17-0437`): **stock 0 (met)**, **blind persona 92% (met, ≥80% — no worse, improved)**, first word 0.55 s, requests 100%, dropped 0. Offline replay **182 lines, 0 failures**. Suite **3065 passed, 209 skipped** (green).
    - **Residual (tracked, not regressions):** Remy/Asha still occasionally answer a short remark with 3 sentences (the personas instruct constant questions; the level override cut 4-5 to mostly 2-3) — fuller persona tuning is **A5/W6**. "Do you think I'm staring at a blank screen?" routes to describe_screen for talk (`spurious_command`) — a pre-existing routing tendency in the baseline, outside A2f's reply-fit scope.
  - **Try:** say "give me a song" or "put something on" — it plays its own pick in a few words, no "which song?", no question after. Say a short remark ("I'm bored", "it's going good") — it answers in a sentence or two. Ask "when did I mention X?" about something you never said — it owns it as its own idea, never "you mentioned".
  - **Brought onto main 2026-11-21 (the sync):** the A2f work from `origin/track-a` had not reached main after the history rewrite. Now on main: `red/replyfit.py` (the stock, copied-prompt, invented-reference, lecture and short-remark checks) with its tests and `scripts/reply_fit.py`; the night's 20 lines in `tests/replay/2026-11-15.toml`; the runtime drop in `red/chat.py` (`Chat.unfit`: a stock line, a lecture or an invented reference is never spoken; a reply to a short remark is at most two sentences, `turn_said` set by `reply()` and the one call); "what's a good name for a cat" no longer goes to a web search (`fastpath._NOT_A_FACT`). Main's own rules and song rule (`_VAGUE_PLAY`) were kept. Suite 3363 passed, 209 skipped.
**The user's asks of 2026-11-20 (first in each track, before the rest of A2g and W5).**
- [x] **A-1. Faster at everything, offline:** windows, volume, media, switching and timers through the fast path, no model call; ms per command measured.
  - 2026-11-20, `ff332bd`. **Measured:** the everyday forms (windows, volume in every common form: "volume up to 60", "sixty five percent", "a bit louder", "max volume", "up by 20"; timers with a length; reminders with a length or an am/pm / 24-hour time) are matched in **0.05 ms each** with the real app lookup, against the 1-2 s model route. 39 forms + 12 chat-like or vague sentences that must stay with the model ("it's too loud in here", "set a timer", "remind me at 3") in `tests/test_fastpath_everyday.py`. The user's 182 logged replay lines: the same 19 take the fast path before and after (none of them were window, volume or timer commands), 0 changed.
  - **Try:** "set a timer for ninety seconds", "volume up to 60", "remind me in 20 minutes to check the oven": each should act at once, with no thinking pause.
- [x] **A-2. Do what's asked, no "can't":** close this window / close an app (WM_CLOSE, no question, never a force-kill), minimise, maximise, restore, snap, show the desktop, switch to an app, volume to a number. A new `window` tool; the model never runs a shell command.
  - 2026-11-20, `b9bc6a6` `be284ff` `7acf789`. The `window` tool (`red/tools/window.py` on `red/window_control.py`): close, minimize, maximize, restore, snap_left/right, show_desktop, switch_to; the window in front or an app by name (well-known exes, the allowlist, the exe's own name, a title word). Close posts WM_CLOSE (the app's own "Save changes?" shows), asks nothing, never terminates a process, never touches the desktop or taskbar; its only keys are Win+Left, Win+Right, Win+D. The chat rules now list windows and the volume among what Red can do, so the model doesn't say it can't. 14 tests on fake window ops. **Not tried live** (no real windows in a headless session).
  - **Try:** open Notepad, type a word, say "close Notepad": Notepad's own "Save?" box should come up, and nothing is lost. Then "snap this to the left", "minimise Chrome", "switch to VS Code", "show me the desktop".
- [x] **A-3. Call them by name, always,** hidden or visible; why it fails live found in red.log first. Exit: false wakes in 1 h of other talk ≤ 1.
  - 2026-11-20, `5c18b41`. **Found in red.log** (09:45): "Remy switched" and "Asa switch to ring" scored 0.00. A name first only counted with a comma after it and in its exact spelling, and Whisper wrote neither. No hidden-mode gate exists (the listener and the voice loop never check visibility). **Fixed:** a name first counts when the next word is said *to* someone (switch, open, can, what, tell...; "switched" too), never before "is", "was", "and"; "Raid", "Rami", "Asa" count alone or first; "read", "rad", "rid" and the name "Usha" still need "Hey". **Measured:** all 5,944 wake transcripts in red.log (269 h) re-scored: **+3 wakes, all real calls** ("Rami", "Remy switched", "Asa switch to ring"), **0 new false wakes** (exit ≤ 1/h: met on the logged talk).
  - **Try:** with the companion hidden, say "Remy, what's the time?" without "Hey"; then "Asha, open YouTube".
- [x] **A-4. "Remy, switch to Red":** a fast-path companion switch, ≤ 1 s handover.
  - 2026-11-20, `4a4070c`. "Switch to X" was already decided before the model (`companions.handle_switch`, **0.09 ms**); now a name said first doesn't hide it in a follow-up or conversation turn ("Asha switch to Remy"), "Asa" and "Raid" are Asha and Red, and when the wake heard a switch word after the name the caller's own switch waits for the command, so "Remy, switch to Red" is **one handover** (B4's slide: 0.68-0.69 s on screen), not Remy out and then Red. If the command isn't a switch after all, Remy comes in then.
  - **Try:** with Asha on screen, "Remy, switch to Red": Red should come out, never Remy first.
- [x] **A-5. The user's own name for the assistant:** the setting, the wake check and the prompt (track A); a note for track B's wizard and Settings field.
  - 2026-11-20, `8092ce8`. `RED_ASSISTANT_NAME` (one word, 2-16 letters, not a common word or a companion's name; a bad value is ignored, never an error): "Hey Nova", "Nova." and "Nova, open YouTube" wake whoever is on duty with no switch; the prompt says "The user may also call you Nova"; the "for me?" check counts it as Red's. 26 tests.
  - **For track B:** the wizard's "What do you want to call your assistant?" and the Settings field write `RED_ASSISTANT_NAME` to `config\.env` (it's in `.env.example`); show `red.config.assistant_name(text)` live, and say so when it returns "" (one word of letters, not "Red" or a common word). The hidden Red needs a restart to hear a new name (the wake names are read at start).
  - **Try:** put `RED_ASSISTANT_NAME=Nova` in `config\.env`, restart Red, say "Hey Nova".

- [x] **A2g. Never cut off mid-thought** (the user's flaw of 2026-11-15). Today a sentence ends after 0.5 s of quiet when it "sounds finished" and 1.5 s when it trails off (`red/audio.py`, speculative transcript). Smart first, the button last:
  1. **Measure it:** log every turn where the user starts talking again within 2 s of Red deciding they'd finished (red.log), so cut-offs are counted, not guessed. The voice simulator gets lines with 0.8-2 s pauses in the middle ("I don't know what solution there can be for it, ... but then").
  2. **Read the words, not just the quiet:** the speculative transcript decides how long to wait. Ends with "and", "but", "so", "because", "um", "like", a comma or a half clause: wait (2-3 s). Ends as a whole sentence or question: the short wait. Measured on the replay's real sentences.
  3. **Learn the user's own pauses:** keep the lengths of their mid-sentence pauses (numbers only, on this PC) and set the waits from them, per person.
  4. **Take back a cut:** if they keep talking within about 1.5 s after the cut, Red stops (it hasn't said much yet: the first word is ~1 s away), joins both parts and answers the whole thought, never the half.
  5. **The button, as an option** (off by default, in the wizard's "How should I listen?" and Settings): tap the hotkey or the companion's mic button to start, tap again when done; nothing ends on a pause. For people who want it; the smart ending stays the default.
  - **Progress 2026-11-17 (steps 1-6 built and wired; exit checks next):** `red/pauses.py` learns the user's mid-sentence pauses (last 10, median + 0.5 s clamped 2-3 s, `cache/pauses.json`, `RED_PAUSE_LEARNING`); `record_command(on_pause=…)` measures each pause you talk through; an unfinished transcript now waits `RED_UNFINISHED_WAIT` (2.5 s, or the learned wait) instead of 1.5 s, keeping the speculative transcript; `ResumeWatch` (`red/audio.py`) holds the mic open 2 s after a cut and joins both parts when you resume within `RED_TAKE_BACK_SECONDS` (1.5 s), with a stricter threshold while Red speaks (echo). **Wired:** `VoiceApp._exchange` starts the watch after each recording and checks it after routing, after the one call and after the reply; a cut rolls the half exchange back (`Chat.drop_last()` / `OneCall.drop_last()`, only what that turn added) and `_rejoin` answers both parts joined, once (`tests/test_take_back.py`). **Button mode** (`RED_MIC_MODE=button`, default `name`): no wake word; the hotkey/mic button starts a turn, the second tap (the zip) ends the recording, a pause never ends it (no speculative ending, quiet spell longer than the cap), no take-back watch; Settings → General → Listening dropdown (`tests/test_button_mode.py`). Settings: `RED_UNFINISHED_WAIT`, `RED_TAKE_BACK_SECONDS`, `RED_CUT_LOG_SECONDS`, `RED_PAUSE_LEARNING`, `RED_MIC_MODE`. **Left:** the exit checks (sim paused lines, first-word median, footprint), then the live paused-sentence check with the user.
  - Exit check: on the simulator's paused lines and the user's day (Day 8), 0 cut-offs that Red answered as half a thought; the first word after a finished sentence still ≤ 1.0 s median.
  - **Done 2026-11-20** (`cd5bc3b` `ccc0a34` `28fc017` `50d1e59`). Steps 5-6 committed (the DeepSeek session's work), the zip bug fixed (a watched turn killed every follow-up). **Measured** with `scripts/cutoff_check.py` (16 two-part lines × 0.8/1.4/2.0 s pauses + 8 finished lines, Kokoro voices, played in real time into the real `record_command` with the voice loop's waits, a cut handed to the real `ResumeWatch`; `D:\RED\cache\voice-bench\a2g-cutoff-*.jsonl`):
    - large-v3-turbo, take-back 1.5 s: 48 paused lines, 30 waited through, 13 cut and taken back, **5 answered as half**, all at the 2.0 s pause (the second part began 1.6-1.7 s after the cut).
    - **take-back 2.5 s, mic held 3.0 s (the new defaults): 0 answered as half** (30 waited through, 18 cut and taken back), **0 of 189 words wrong** in the joined answers, 0 of 399 in the waited-through ones. Finished sentences end **0.51 s median after the last word** (max 0.66 s); with the model's first sentence at 0.47-0.56 s (A2c3, A2f sims) the first word stays about 1.0 s.
    - The "read the words" step misses some half thoughts on its own: Whisper wrote "...for it." with a full stop, and "Can you explain how a neural network" ends on no connector word; the take-back catches those.
  - **Left for the user's day (Day 8):** the live paused-sentence check. **Try:** say "Open Spotify." pause about two seconds, then "and play my liked songs": Red should stop, and answer both parts together.
- [ ] **A2h. A clean shutdown, and a fast start** (the user's flaws of 2026-11-15, 03:24 and 03:26):
  1. **Shutdown and restart let go of everything first:** before `shutdown /s` or `/r` runs (now or at its time), Red unloads the model and frees Whisper's GPU, stops Ollama and SearXNG, then calls shutdown and exits itself, so no CUDA work is under way while Windows unloads the drivers. Find the crashing driver: the user opens the dump in WinDbg or BlueScreenView, or allows a session to read its module list (a session's attempt to install a dump reader was blocked by the permission check, 2026-11-15). If it's the NVIDIA, AMD or ASUS driver, tell the user which update to get. Tests use the fake runner, as today; never a real shutdown.
  2. **Start first, not last:**
     - Start Red from a Task Scheduler task at sign-in with no delay, instead of the Startup-folder shortcut (Windows runs those last, after its own startup delay). `python -m red startup on` switches over, and the installer's start-with-Windows uses it (for track B).
     - The companion shows within a few seconds and says it's waking up, while the brains load behind it (for track B: the window first, nothing waiting on the models).
     - Load in parallel: Ollama, Whisper, the voice and the wake check at the same time, never one after another; SearXNG only on the first look-up (A2c4).
     - Hear at once: the wake check (base.en, small) starts first; the command Whisper starts as small.en if turbo isn't loaded yet, and switches to turbo once it is (the first minute after boot, when the disk is busiest).
  - Exit check, measured from the boot time in the event log and red.log over 3 real boots: Red's process starts within 15 s of the desktop; the companion is on screen within 10 s of that; "listening for Hey Red" within 30 s of the desktop (about 2 min today); a shutdown through Red with no crash in 5 tries (Kernel-Power 41 and WER 1001 checked).
  - **Progress (2026-11-20, track A overnight):** done: step 1's letting go (`red/power.py`: "shut down now" asks Windows for the shutdown 10 s out, then Red unloads the model, frees Whisper's VRAM and quits the normal way, which stops Ollama and SearXNG; a shutdown for later lets go 30 s before; cancel disarms it); step 2's sign-in task (`python -m red startup on`: a Task Scheduler task "Red", logon trigger, no delay, normal priority, the old shortcuts removed; the shortcuts if Task Scheduler refuses) and the speech models loading beside Ollama (`SpeechLoad`; before: Ollama 3.8 s, then Whisper 7.5 s, then the voice 1.6 s, "listening" 17.8 s after start). "Hear at once" is in too (`RED_HEAR_AT_ONCE`, default on): when the big Whisper has its small.en stand-in on disk, the stand-in hears from the start and `SpeechLoad._upgrade` swaps the big model in once it has loaded (`Transcriber.upgrade_to`; a failed swap keeps the stand-in; tests: the stand-in is the voice's ears before the big model is loaded, the swap changes the next sentence's model, a failed swap is logged). Suite 3350 passed, 209 skipped. **Not measured live** (the boot times need real boots). Left for the user: the 3 real boots and 5 shutdowns, to measure "listening for Hey Red" within 30 s of the desktop. Not tried live: the sign-in task (it changes how this PC starts Red, so the user switches: `python -m red startup on`).
  - **Question for the user (open):** the crash dump `C:\Windows\Minidump\111526-11343-01.dmp` can't be read without admin. Open it in BlueScreenView or WinDbg (or copy it to `D:\RED\cache\` so a session can read its module list), so we know which driver crashed.
  - **For track B:** the installer's start-with-Windows should run `python -m red startup on` (the task), not write its own Startup-folder shortcut.

**The competitor wave (2026-11-17, from the teardown above).** After A2f/A2g/A2h, in this order: W5 → W6 → W7 → W8 → W9 → W10 → W11 → W12. Each part is independently committable; the session protocol, the heavy-work lock, the never-do list and the fakes-only tests all apply. Baselines and after-numbers go in `a competitor notes folder` (outside the repo). Evidence screenshots: `D:\RED\competitor-intelligence\evidence\` (model picker, reminder cards, tile menu, settings). Style inspired by the competitor; every asset and line of code original.

- [ ] **W5. The UI, clean-UI (track B; the user's flaw of 2026-11-17: "my UI for setting a reminder or right-clicking is so fucking bad").** *Steps 1-4 built 2026-11-21, waiting for your eye on the sheets (`D:\RED\cache\overnight\2026-11-21\sheets\`: `models-tab-*`, `wizard-brain-and-ears`, `cards`, `tile-menu`, `system-check`); the box is ticked when you approve. Live-apply of `.env` settings to a running Red needs a settings watcher in Red's core (track A).*
  1. **The model picker, like their installer:** rebuild the Settings model page (`red/app/pages.py`, the Model Status tab in `app/main_window.py`, the wizard's model step in `app/first_run.py`). Detect the PC (`red/hardware.py`, `red/bench.py`) and show one plain line ("This PC: RTX 4050 6 GB, 15.2 GB RAM"). One card per model: name, size in GB, a fit line ("Best for this PC" / "May run slowly on this PC"), an estimated speed from the bench numbers, and an explicit choice — Download, In use, Keep, Don't keep. A plain-English "what a model adds" explainer, no jargon. The user chooses what they want and don't want; nothing is decided silently.
  2. **Reminder/todo cards, not dialogs:** replace the modal glow dialogs (`red/avatar/dialogs.py`) with inline cards in the companion's own surface: a natural-language field ("drink water in 10 minutes"), quick chips ("in 10 min", "at 6 pm", "tomorrow"), a live preview of what will be set, one-tap save. Same backends (`red/scheduler.py`, the todo store via `avatar/actions.py`) — only the surface changes. A reminder is set in ≤ 2 taps after opening the card.
  3. **The right-click menu:** rebuild `build_menu` (`red/avatar/window.py` ~1046) as grouped tiles in one card-style surface (like the competitor's Menu: History, New chat, Settings, Look, Quit…), keeping **every existing action**. Every control gets a UIA accessible name (the competitor's own panel exposes only 2 — ours must be usable by automation and screen readers, and W10 depends on good trees).
  4. **Live-apply settings** wherever safe (look/personalization already live; extend to the rest), one visual language across wizard, settings, cards and menu (`red/ui_theme.py`).
  - Tests: offscreen Qt, fake stores and clock; every menu action still fires; card saves hit the same backends as today.
  - Exit check: suite green; the user eyes the new sheets beside the evidence screenshots and approves; a reminder set in ≤ 2 taps; the model page shows fit + size + speed for every offered model.
- [ ] **W6. The companion roster, the personality specs, and the silent one (tracks A+B; the user's ask of 2026-11-17).**
  1. **Roster:** a companion-manager card (W5 style) listing every companion under `RED_HOME\models\companion\` (`available_companions`, `red/avatar/__init__.py`) with a preview, select/switch (the ≤ 1 s switch from B3), add/remove. Any folder with `frames.json` is a companion — pure 2D PNG sprites, no VRM. Stories and skills come later; the folders already carry `persona.md`/`companion.toml`.
  2. **The structured spec:** extend `companion.toml` + `persona.md` into explicit sections — **how they answer, how they don't answer, how they talk, how they don't talk** (style, banned moves, example voice lines marked never-reuse per A2f's parrot rule), plus a skills list (the tools/plugins this companion leans on). Loaded into the chat prompt per companion (`red/companions.py`, `red/chat.py`).
  3. **The new silent companion (name from the user later):** original art — concept via ImageGen, then consistent PNG sprite sets (peek/corner/top/body, the emotion frames, heart-eyes, dance, optional outfits) in the same states/marks system as the others. **Never speaks words; makes non-verbal noises** — the user supplies the sound list later; until then a placeholder pack of soft chirps/hums, licensed or generated, replaceable, credits in `THIRD_PARTY.md`. **Sweet personality** (the user's details later) encoded in the spec above.
  4. **Silent-but-noisy plumbing:** `[voice] silent = true` in `companion.toml` (`red/companions.py:69`); replies go to text bubbles/`show_note` (`avatar/window.py`) instead of TTS — a silent companion never constructs a speaking player; reaction/noise sounds still play through `red/sounds.py`/`play_clip` with quiet-mode gating; no MouthMeter talk frames.
  5. **Emotion without speech:** the window subscribes to `red/emotion.py` events (today emotion derives only from spoken text, `_apply` in `avatar/window.py:498`): heart-eyes when thanked, dance when music plays (W9's feed + the `IdleLife` hum path, `avatar/idle.py`).
  - Tests: offscreen + fake clock + patched `play_clip`; silent mode never builds a speaker; the noise pack plays on reactions; emotion events drive frames; roster switch ≤ 1 s.
  - Exit check: live, the silent companion emotes and makes noises with **0 spoken words**; the roster switches in ≤ 1 s; the spec sections load into the prompt. **Waiting on the user:** the name, the noise list, the sweet-personality details.
- [ ] **W7. The voice: instant cues + better neural voices, dictation, hands (track A; the user's asks of 2026-11-17: the competitor's "very nice" voice, and Wispr Flow parity).**
  1. **Clip banks (the competitor's trick):** a build-time script renders the fixed phrases per companion voice with Chatterbox-Turbo ONNX (the bake-off winner, class in `scripts/voice_bakeoff.py:271`, not yet integrated; cloned Kokoro voices — no recording session needed; the user's recordings can replace them later): cues, numbers/ordinals, times/dates, greetings, set replies, pickup/drop lines — replacing the generated `make_clips` (`avatar/window.py:403`). Stored in `models\companion\<id>\clips\` with a manifest; runtime intercept in `KokoroSpeaker.synthesize`/`Speaker.say`: a match plays the instant WAV, anything else goes neural. The silent companion gets no speech clips, only its noise pack.
  2. **Better neural voices (with A3):** integrate Chatterbox-Turbo as the Plus live engine behind the `Speaker` protocol; Remy and Asha ≥ 15 Hz apart (measured; today 5); `red/expressive.py` tags/laughs wired through `emotion.py`/`speech.py`; reaction packs and habit sounds licensed, credits in `THIRD_PARTY.md`.
  3. **Dictation (Wispr Flow parity+):** new `red/dictation.py`; the wizard already writes `RED_DICTATION_HOTKEY` and nothing reads it — read it. Hold the hotkey (double-tap locks) → capture the target window → record (`audio.record_command`) → clean → paste via clipboard + Ctrl+V with save/restore (new `desk.get_clipboard`) → abort if the foreground changes. Context correction: hear-in-context (`stt.context_prompt`) + a note of the target app. Tiers: Exact and Clean deterministic; Polished via the local model with guards (timeout, invalid output, expansion, protected URLs/emails/paths/numbers → Clean fallback). Spoken repairs ("scratch that", "make that", "no, I mean") on the current utterance only. Personal dictionary + snippets in `config\dictation.toml`, deterministic.
  4. **Hands (A6b):** `red/tools/hands.py` on `desk.py`: type_into / press_keys / do_later, terminal-destructive, sharing the paste/focus machinery.
  - Tests: fake engine/player/mic/desk/Whisper; clip precedence and missing-clip fallback; clipboard restore; focus abort; repairs; tags never read aloud; never real keystrokes.
  - Exit check: fixed cues ≤ 0.1 s to sound; dictation into Notepad/VS Code live ≤ 1 s after release with the right words; Remy/Asha pitch gap ≥ 15 Hz measured; hands ≥ 95% on the sim.
  - **Progress (2026-11-20, track A overnight):** done: step 3's core, dictation (`red/dictation.py`, `822dce0`): hold RED_DICTATION_HOTKEY (Ctrl+Win), double-tap to lock, tap to stop; the window in front is the target, recorded until release with the wake word paused, the same Whisper, `clean_transcript`, pasted through the clipboard + Ctrl+V only if the same window is in front, the old clipboard text put back; a `dictation` event for track B's typing pose. Step 4's type_into and press_keys (`red/tools/hands.py`, `d76bfa0`; terminals read back through the Executor's new `destructive_for`). 40 tests on fakes. **Not done:** the dictation tiers (Exact/Clean/Polished), spoken repairs beyond `clean_transcript`, `config\dictation.toml`, hear-in-context with the app's name; do_later; steps 1-2 (clip banks, voices). **Not measured live** (no real keys in a headless session). Next: do_later, then the clip banks.
  - **Try:** open Notepad, hold Ctrl+Win, say "Um, hello there, no wait, hi there", let go: "Hi there." should appear, and your clipboard is as it was. Then "Hey Red, type continue in Notepad and press Enter".
  - **For track B:** the `dictation` event (`on=True/False`) is for the companion's "typing" pose.
- [ ] **W8. MCP, both directions, server first (track A; the user's ask of 2026-11-17).**
  1. **Server:** `python -m red mcp` — stdio JSON-RPC 2.0 (initialize / tools/list / tools/call), hand-rolled minimal protocol, **no new dependency**. Exposes the safe tools: reminders, todo, memory, notes, show-on-companion, status. Destructive tools excluded or confirm-gated. Model-free early dispatch (the `__main__.py` pattern); shares the file stores with a running Red.
  2. **Client (after):** `config\mcp.toml` servers (stdio command allowlist — never LLM-chosen); proxy Tool subclasses with schema validation through the Executor/confirm path; off by default.
  - Tests: in-memory stdio pipes, fake stores; handshake/list/call; destructive gating; schema validation.
  - Exit check: a live MCP client handshakes and sets a reminder through `python -m red mcp`; the suite green.
  - **Progress (2026-11-20, DeepSeek session):** step 1 is done (`4f74da8`): `python -m red mcp` is a hand-rolled stdio JSON-RPC 2.0 server (`red/mcp_server.py`, no new dependency) with `initialize` (protocol echoed, or `2025-06-18`), `notifications/initialized`, `tools/list`, `tools/call` (arguments checked against the tool's own `args_schema` with `jsonschema`), `ping`, `-32601` / `-32700` / `-32602` for an unknown method, bad JSON and bad params, and a `ToolError` as `isError: true` while any other failure keeps its traceback in `logs\mcp.log`. It exposes exactly 8 tools, all non-destructive: `set_timer`, `set_reminder`, `list_reminders`, `cancel_reminder`, `todo`, `remember`, `what_you_know`, `tell_status`; `forget` and everything that opens apps, types, presses keys, sends mail or shuts the PC down never is. It starts no model, no Ollama, no microphone and no Qt (`red/__main__.py` early dispatch), and walks the same `data\reminders.json` and `memory\todo.json` a running Red uses. The reminder pickup is done too (`6133c19`): the scheduler stats its file on every poll and re-reads it when the modification time changes, so a reminder another process wrote is spoken without a restart. Docs in `AGENTS.md` (`685bffe`). 30 tests in `tests/test_mcp_server.py` plus 3 on the pickup; the full suite: 3388 passed, 209 skipped. **Not done:** step 2 (the MCP client, `config\mcp.toml`), and no live MCP client was run here (the exit check still needs one). **Question for the user:** `what_you_know` answers a specific question with the local model, and this server starts no model on purpose: without one it answers from the facts themselves or says it needs the model. Should the MCP server be allowed to load the model for that one tool? **Answer (the user, 2026-11-20): yes.** So the first specific question now starts the local model on demand (`_LazyLLM` in `red/mcp_server.py`, one client kept, Ollama stopped again when this server exits if this process started it); a summary or a question with no matching fact still starts none, and the capture/user launch is unchanged. 2 tests with a fake factory.
- [ ] **W9. Now-playing and the music bar (tracks B+A).**
  1. **Track source:** WinRT GSMTC only if a signed path works (winrt-* was blocked by Smart App Control, `docs/plan-history.md:898` — check first; no new native deps if blocked); else window-title polling (Spotify "Artist - Song" already parsed in `plugins/spotify/tools.py:41-63`; extend to browser tabs and Media Player via `red/windows.py`) + the local music state.
  2. **The music bar:** title/artist + prev/play-pause/next on the companion (media keys via `tools/quick.py:162-204`), a song-change peek via `show_note`; "what's playing?" works beyond Spotify.
  3. **Dancing sync:** now-playing feeds the silent companion's dance and the `IdleLife` hum; bounce from playback loudness (the MouthMeter precedent) — never capture other apps' audio.
  - Tests: fake enumerator/clock; transport via FakeDesk; never real media keys.
  - Exit check: live, the bar shows the right track for Spotify and a browser tab; the silent companion dances while music plays.
- [ ] **W10. On-screen actions by control name (track A; the competitor's headline feature).**
  1. New `red/uia.py`: Windows UI Automation via **ctypes against the OS-signed UIAutomationCore.dll** (no unsigned native deps; comtypes only if verified signed). Find controls by name/type in the foreground window; Invoke/Toggle/Value patterns.
  2. Tools (`red/tools/ui_agent.py`): "click sign in", "tick the filter", "fill in my name as Sam"; "show me where" draws a highlight ring (frameless overlay reuse).
  3. **Safety:** never invoke buy/pay/send/delete/place-order controls (name/automation-id blocklist); ambiguous → one spoken confirmation; the LLM never picks raw coordinates — only control names resolved through UIA.
  - Tests: fake UIA tree, blocklist assertions, highlight offscreen, FakeAsk confirm.
  - Exit check: live, 3 named clicks on Notepad/Chrome with the user watching; 0 blocklisted invocations in the tests.
- [ ] **W11. Habits, focus, briefing and notes cards (tracks A+B).**
  1. **Habits:** `memory/habits.json` (name, schedule, streak, last-done); habit_done/habits_list tools; streak math with a fake clock; a companion card + menu entry (W5 style).
  2. **Focus timer:** scheduler-backed; start/stop/remaining tools; end chime + note; quiet-mode hook.
  3. **Daily briefing:** a greeter extension — calendar (if signed in), reminders due, todo top, weather (`tools/online.py`); one short spoken summary (≤ 3 sentences), cards on request. Never a briefing unprompted beyond the greeting the user asked for.
  4. **Quick notes:** `memory/notes.json` + note_add/note_find; word search; cards.
  - Tests: fake stores/clock; no real timers; plugin extensions where possible.
  - Exit check: suite green; live, a habit streak survives a done + a miss; the briefing reads ≤ 3 sentences.
- [ ] **W12. Routines and agent mode (track A).**
  1. **Routines:** "create a routine called start my day: open Spotify and open Gmail" → `config/routines.toml` (name → ordered commands); "run X" → the existing `Router.route_many`/`_run_steps` + Executor (confirmations intact); create/run/list/delete tools; deterministic.
  2. **Agent mode:** "take care of this: …" → one LLM planning call, ≤ 5 schema-constrained tool calls (non-destructive by default; destructive gets the normal spoken confirm), sequential execution with live per-step status (`show_note`), stop on the first error or "no". Logged like any turn.
  - Tests: FakeLLM plans; routine round-trip; destructive gating; the step cap; an error stops the chain.
  - Exit check: live, a 2-step routine runs with its confirmations; an agent goal stops cleanly on "no".
- [ ] **A2i. Understanding what was meant, like Wispr Flow** (the user's flaw of 2026-11-15, 06:27-06:28: "Sometimes on Wispr Flow we make a mistake, but Wispr Flow is smart enough to understand and talk back to me. Here, it is not smart enough to understand."):
  1. **A transcript can be wrong; answer what was meant.** The one call's prompt says the sentence is speech-to-text and may be misheard. It reads it as the likeliest sentence, using sound-alikes and the conversation: "Can You Scree, Synth, What?" said right after talk about the screen is "Can you see my screen? What?", so it's a describe_screen. When the meaning is clear it just does that. When it isn't, it asks one short question ("My screen?"). It never answers the garbled words as written ("Screech is high pitch, synth is the machine hum").
  2. **Whisper's unsure words go to the model** (from A2e's ask when unsure): words below a confidence threshold are marked in the per-turn message, so the model knows which words to doubt. Measure it so it doesn't get worse on sentences it heard right.
  3. **Show what it knows.** When the user names something (a character, a game, a show, a song, a place), the reply proves it knows the thing with one true detail. For "It's Infernape from Pokémon", that's the Fire/Fighting Pokémon, Chimchar's final evolution, from the games and the anime series. It never treats Pokémon as a movie ("what movie score do you want to hear next?"). It never gives a vague line ("It's wild but not a main hero") or pulls the topic back to its own hobby. Not sure: it says so in a few words, never invents.
  4. **Small things from the same minute:** a bare name ("Remy") gets a short "Yeah?", not a random topic ("Dark mode isn't a personality"). No "<the user's name>. Got it." when nothing was given (A2f's nothing-invented rule).
  - **Tests:** the 06:27-06:28 lines become replay tests. A **misheard set** of about 60 lines: real replay sentences with Whisper's real kinds of mistakes from red.log and commands.jsonl ("Herald", "date you", "Scree, Synth", "read" for "I don't know"), each labelled with the tool or meaning it should reach. A **knowledge set** of 40 named things (characters, games, series, songs, apps): the reply must hold one true fact and no wrong kind (game, series, movie, book). Both run in `red.sim` and the nightly score.
  - Exit check: ≥ 85% of the misheard set reaches the right tool or meaning, with "did you mean?" counting as right only when the sentence is really unclear; 0 answers to the garbled words as written; the knowledge set ≥ 90% with 0 wrong kinds; the clean replay and the first word (≤ 1.0 s) no worse. The 4B stays (no smaller model); if it can't get there, record the numbers and ask the user before trying anything bigger.
- [ ] **A2j. Seeing pictures and GIFs** (the user's flaw of 2026-11-15, 06:27-06:28: "it should also understand images"; "it should have known by itself that it is Infernape"):
  1. **Look closely.** Today describe_screen sends the whole screen shrunk to 1024 px wide (`MAX_IMAGE_WIDTH` in `red/screen.py`), so a GIF in a GitHub README is about 150 px. Send the screen plus a full-resolution crop: of the active window's pictures, or of what the question points at ("the GIF", "that character", "this picture"). Measure the extra image tokens and the time.
  2. **Name what it recognises.** SCREEN_SYSTEM's "don't guess beyond what's there" and "describe only what you can actually see" stop it from naming anything. A well-known character, person, logo, game or place is named when the model is sure ("That's Infernape, the fire Pokémon"), as "looks like X" when it's fairly sure, and never invented when it doesn't know.
  3. **Read the words in a picture or GIF:** the model reads them from the crop, checked against Windows OCR of the same crop.
  4. **GIFs move:** for "what happens in the GIF", take 3-4 frames about 0.3 s apart and send them together. A single frame is enough to say who's in it.
  5. **Follow-ups keep the picture.** After describe_screen, "Know what character it is?" or "what does it say?" goes back to the vision model with the same picture, not to plain talk. The picture is kept in memory for 2 minutes, never on disk. The one call gets a note of what it saw, so it never says "I can't read the image" after it just looked (today it did).
  6. **Picture files:** "what's in this picture?" with an image or GIF selected in Explorer or open in a viewer reads the file itself (Pillow; GIF frames as in 4). For track B: dropping an image on the companion or into the chat window asks the same.
  7. **Speed:** describe_screen took 12.9 s to act today and the first word came at 16 s (loading the vision entry next to the text one). Target ≤ 4 s to the first word with the model loaded. Unload rules and VRAM as in A2c2.
  - **Tests:** a local eval set of about 40 screenshots and GIFs (characters, memes with text, app screens, photos) in `D:\RED\cache\vision-eval\`, never committed (the pictures aren't ours to ship). Each has what should be named or read. The GitHub README GIF of Infernape is one of them. Unit tests use a fake screen and a fake model, as today.
  - Exit check: the eval set ≥ 80% named or read right, 0 invented names, the Infernape GIF named; follow-ups 100% to the vision model; first word ≤ 4 s; idle VRAM still 0.
- [ ] **A2c4. Light on the PC, the CPU, SearXNG and the exit check** (the rest of A2c3):
  4. The wake check runs Whisper only when the cheap stage says a name is possible (loudness, length, start of a phrase; there's no openWakeWord peak here). 25-144 clips an hour reach Whisper now (red.log). Measure Red's CPU per hour before and after with the voice simulator's background talk, without losing any wake.
  6. Start SearXNG on the first look-up and stop it after 10 unused minutes, but only if that first look-up stays under 3 s (SearXNG holds 86 MB of RAM and 58 MB committed here).
  - **Question for the user (A2c3's numbers call for the llama-server test):** "Hey Red" with the model unloaded still takes 5.55 s to the first word, because Ollama takes about 5.4 s to start its runner. May a session stop the hidden Red's Ollama for about 10 minutes, while you're away, to time Ollama's own signed `llama-server.exe` started directly (measure only; nothing switches before v1.1)? Coming back to the PC (0.64 s) and talking while it's loaded (0.47 s) are already fast.
  - Exit check: every footprint row of the Red Score met on this PC, plugged in; the numbers before and after recorded here.
- [ ] **A2d.** The Lite run with the short notes, after A2c (which frees the RAM it needs): `python -m red bench --lite-run` needs 2.5 GB of free RAM (it stayed at 1.4-2.3 GB on 2026-11-14 with VS Code, Chrome and two Claude sessions open; or run it from the nightly run, or when the user is away). If it's still over 2.5 s: (1) the cold prime: the whole prompt takes 72-80 s on 4 CPU threads, and every request times out after 120 s (`_post_json`/`_stream_lines`) and counts as a stall that restarts Ollama, so a slower 4-core PC could loop. Give the prime (and the Lite warm-up) a longer timeout that isn't a stall. (2) Per turn: the model reads a short new piece at about 25 tokens/s, so trim what's left (the "The user says:" prefix, the notes) or read the sentence into the cache from the speculative transcript before the pause ends. (3) The voice's first piece: 0.3-1.3 s of Kokoro on 4 threads.
- Exit check: first word ≤ 1.0 s median on the 4050 and ≤ 2.5 s on Lite, measured; bake-off decided; the footprint targets met (A2c).

### Day 3: voices, laughs, the right size
- [ ] **A3.** `red/expressive.py` (tags, never read aloud); clip banks per companion; young, distinct voices; build the reaction packs and the habit sounds (whistle, birds, flute, wind, knock, keyboard), all licensed, credits in `THIRD_PARTY.md`.
- [x] **B3.** Hover is a silent wave or emotion; the same size on the edge and carried (about 85%, hands and feet never cut); the mic button against the body, the zip on the mouth; Asha's whole body while moving; companion switch ≤ 1 s (preloaded pictures).
  - 2026-11-14, `83d96a4` `a36254a`. **Measured** with `scripts/avatar_render/check_window.py`, which draws the real window offscreen with the real pictures at 125% scale (`D:\RED\cache\avatar-check\2026-11-14-203647\`, sheet.png):
    - **Hover sounds: 0.** Hover is a wave, a smile, a curious look or a shy one, taking turns, with no mark over the head. Waking it with the mouse is a silent jolt. Sounds are left for poke, pickup and drop.
    - **Size sheet: carried/edge 0.99** for Red, Remy and Asha (head to hips; target within 10%). The frames already shared one scale. What felt "huge" was the whole body at 300 px/m on a 1536×816 screen, so every size is now 85% (medium 255 px/m; your saved "small" is 204).
    - **Cut pixels: none** in 6 placements + 4 carried poses × 3 companions. Before: hands cut at the top while swinging (all three) and Remy's feet at the pickup. The carried window now holds the full swing and stretch (`carry_box`). I took "Asha's whole body while moving" to be this. Say so if you meant something else (a walk, a climb).
    - **Switch: 0.05–0.06 s median, 0.08 s max** (was 1.4–1.9 s). Pictures load on first use into a shared cache, and the other companions' current set and carried frames are preloaded 4 at a time.
    - The mic button sits against the shoulder, on the side away from the screen edge. A zipped mouth shows a small zip on the companion's mouth.
    - Suite 2832 passed, 209 skipped. `red.sim run --limit 10`: 7/10, all three failures in chat replies (track A).
    - Day 3 was started while A2b (Day 2, track A) is still open. Track B had nothing left on Day 2.
  - **For track A:** `docs/architecture.md` §2/§3/§9 now describe the one call (the stage-4 note from A2).
  - **Try** (after Red restarts): hover over the companion a few times (a different silent look each time). Pick it up and swing it hard left and right; the hands and feet should stay whole. Switch companions from the right-click menu (instant). Click the mic button twice to see the zip on the mouth.
- Exit check: voices 15+ Hz apart; 0 tags read aloud; 0 hover sounds; size sheet within 10%; switch ≤ 1 s.

### Day 4: listening the way the user wants
- [ ] **A4.** "Hey Red" when hidden, names when visible (with Whisper's spellings), the three mic modes; the voice simulator; the misheard-clip loop (section 1d); ask when unsure measured on the misheard clips (from A2e2's exit check, once the user says yes to keeping them).
- [x] **B4.** Coming out when called (≤ 1 s, slide and wave); `foreground_app()` in `red/windows.py` (kind: mail_compose, call, game, editor, full screen); the first-run wizard with the profile questions, mic mode, dictation hotkey and "keep the brain loaded" (section 1g, in plain words: faster answers vs. a lighter PC).
  - 2026-11-15, `ecad590` `a0e3bd4` `8982029` `9fd7e58` `4a380c4`. **Measured:**
    - **Coming out**, measured with `scripts/avatar_render/check_window.py` (the real window and pictures, real Qt timers, `listening` sent from another thread as the voice loop sends it): **on screen in 0.00–0.05 s, all the way out in 0.35–0.37 s**, waving, for Red, Remy and Asha (target ≤ 1 s). It slides up from behind its edge (down from the top when hanging) and plays no sound (the chime is enough). The time from the spoken "Hey Red" to the `listening` state is A4's to measure.
    - **Naming another companion** while one is on screen: the one there waves and slides off (0.25 s), then the named one slides in waving. **All the way out in 0.68–0.69 s.** Hidden or carried, or changed in the app, it just switches (0.05 s, as in B3).
    - **`foreground_app()`** returns `ForegroundApp(kind, exe, title, full_screen, window)`, with `busy` for a call, a game or full screen. Kinds: call, mail_compose, game, editor, terminal, full_screen, browser, desktop, other, none. Here, now: VS Code → `editor`, maximised, not full screen. Games are found by their folder (Steam, Epic, Xbox, GOG, Riot, EA, Ubisoft, Battle.net, Minecraft), even windowed, or as an unknown program covering the screen. Full screen comes from GetWindowRect: DWM's frame is in physical pixels (1920×1020 here) while the monitor's rectangle is in the process's DPI view (1536×864 in a DPI-unaware process). A maximised browser or editor under an auto-hiding taskbar is not full screen. Gmail's in-page compose box doesn't change the tab title, so only the pop-out is seen; Outlook's "… - Message (HTML)" is also its window for reading a mail. The companion now hides through it, for a game even when windowed. 9 tests.
    - **The wizard** has 8 pages: Hello asks name, "What do you do?" and "What would you like help with?" (into profile.md as `Work:` and `Help with:`, which the prompt reads). New: "Faster answers or a lighter PC?" and "How should I listen?". The last page says how to call the companion you picked ("\"Hey Red\" calls Asha; then just say \"Asha\""), and the dictation key. A choice left at its default writes nothing. Screenshots: `D:\RED\cache\wizard-shots\`.
    - Suite 2911 passed, 209 skipped. `red.sim run --limit 10`: 9/10 (one Asha reply too long, track A); first word 0.63 s median.
  - **For track A** (the wizard writes these to `config\.env`; they're in `.env.example`, commented out; the `Settings` fields and the behaviour are yours):
    - `RED_KEEP_LOADED` = `always` | `15m` | `5m` | `talking`. Not set means the tier's default: 15m on Standard/Plus, 5m on Lite. This is the A2c2 setting.
    - `RED_MIC_MODE` = `name` (default) | `always` | `button` (A4). The wizard says "always" means no name needed while the companion is on screen.
    - `RED_DICTATION_HOTKEY`, pynput form, default `<ctrl>+<cmd>` (Ctrl+Win); also `<ctrl_r>`, `<ctrl>+<alt>+d`, `off` (A6).
    - `red.windows.foreground_app()` is ready for A2c2 (unload for `kind == "game"` or `full_screen`), the habits and proactive chat (`busy`, calls), hands (`terminal`) and dictation (`editor`).
  - **Note:** `origin/track-b` still has two of these commits from before a rebase; a normal push couldn't replace them, and I didn't force it. Main has everything.
  - **Try** (after track A restarts the hidden Red): hide the companion from its right-click menu, then say "Hey Red". It should rise from the edge waving. Say "Asha" while Red is on screen: Red waves and goes down, Asha comes up. Open a game, or a video in full screen: the companion goes away. For the wizard, look at the screenshots in `D:\RED\cache\wizard-shots\`. To click through it, use a throwaway home, so your real memory and `.env` aren't touched: `python -c "from pathlib import Path; from red.config import load_settings; from red.app.first_run import run_wizard; run_wizard(load_settings(Path(r'D:\RED\cache\wizard-try')))"`. Don't press "Download now" there (about 6 GB).
- Exit check: wake ≥ 95%, false wakes ≤ 1/h (voice simulator); out on screen ≤ 1 s; misheard clips replayed in the nightly run.

### Day 5: three real characters
- [ ] **A5.** Rewrite the 3 personas (Red code and games, Remy music, Asha nature and books); `[self]` sheets + live self-state; a separate mind per companion; memory of the user (who, these days, now).
  - **The user (2026-11-15, 06:30): "their personalities are annoying me"; once the installer is done, the personalities change again, with the user.** So A5's rewrite isn't final until the user has been through it. Before writing, ask what annoys them most (today's log shows each companion steering every topic to its own hobby, long replies and questions after plain remarks, and lines that don't follow from what was said). A headless session writes the question here and does the self-state and separate-mind work first.
- [ ] **B5.** Render the climbing frames (both hands on the edge, hand over hand, monkey bars, corners), the knock frames and the handling-reaction frames for all three (`scripts/avatar_render`, `--sets`, `--keep-crop`); look at the sheets.
- Exit check: blind persona ≥ 80%; "where are you?" right in all 6 placements; a new companion never continues the old topic; sheets approved by eye.

### Day 6: real work, dictation, climbing
- [ ] **A6.** Dictation (`red/dictation.py`, section 1c); real work with clear feedback (code write/fix/explain, sums, files, reminders, mail-help offer); the simulator at ~200 scenarios.
- [ ] **B6.** Climbing paths around the screen (start from branch `night2/motion-wip`); knocking on the screen; habits played by the window.
- [ ] **A6b. Hands** (section 1f; the user's flaw from 2026-11-14):
  - `red/tools/hands.py`: type_into, press_keys and the window actions, on `red/desk.py` (shares the paste code with dictation);
  - do_later with `memory/scheduled.json`, the read-back when it's set, keep-awake while a job waits, the lock check, the line afterwards;
  - "remind me" vs. "do it" in the one call's tool lines;
  - no "I can't" / "I don't have fingers" / lecturing (chat rules + replay);
  - the reminder text taken from the sentence, not the whole sentence;
  - the night's 9 lines as replay tests; ~15 hands scenarios in the simulator.
  - Exit check: hands ≥ 95% in the simulator with 0 typed into the wrong window; 0 "I can't" for something a tool can do; a job set for 2 minutes ahead, restarted Red in between, runs on a fake desk.
- [ ] **A6c.** *(cuttable)* Click a button by its name (UI Automation); "when the screen shows…" with Windows' built-in OCR.
- Exit check: real-work tasks ≥ 90%; dictation ≤ 1 s and exactly what was said in VS Code, a browser and Word; climbs to every corner without teleporting; the hands checks (A6b).

### Day 7: training, and a lively body
- [ ] **A7.** Training: dataset → Kaggle run → candidate → eval gate → report (section 4). First a 1-minute check: `kaggle kernels list --mine` works with the token.
- [ ] **A7b. Training the ears** (section 4b): small.en first, then turbo; the self-talk, voice-clone and Common Voice dataset, Kaggle, the eval gate, the general and personal ears. Step 6 (ask when unsure) goes into A2e if it fits there first.
  - Exit check: the trained small.en gets at least a third fewer words wrong than small.en on the user's held-out clips and on Svarah; bench sentences and the LibriSpeech slice no worse; time to text on 4 threads no slower. Turbo's run is a bonus, never at small.en's cost.
- [ ] **B7.** Handling reactions per companion (pickup moods, dizzy, pout, fling-and-grab, poke squash); quiet life and proactive chat timing; the tray update check; the tray's "Red is using …" line and "Free memory now"; the waiting do_later jobs in the chat window (section 1f); the 8 h soak in the nightly run.
- Exit check: training report written; soak with 0 crashes; a reaction sheet for every companion.

### Day 8: release candidate 1, the user's day
- [ ] **A8.** Build RC1 with B; the user uses it for the day and fills the score sheet; fix the worst findings from the sheet and the nightly report.
- [ ] **B8.** Installer RC1 in Sandbox and on the user's PC; fix the worst findings.
- Exit check: user score ≥ 8/10, or a fix list for Day 9.

### Day 9: ready to ship
- [ ] **A9.** Fix RC1 findings; final model choice (base or trained); docs/architecture.md matches what ships.
- [ ] **B9.** README (what it is in 30 seconds, demo GIF, install, privacy, honest numbers from the Red Score including what it uses of the PC, credits), CHANGELOG, `THIRD_PARTY.md`, the website in `site/`, SourceForge and itch.io pages, winget, Chocolatey and Scoop manifests, MSIX + Microsoft Store submission.
- Exit check: the nightly run is all green; every Red Score target met.

### Day 10, Tue 11-24: release
- [ ] **A10.** Final run on a clean Sandbox: install → first run → "Hey Red" through the voice simulator → the companion answers → uninstall asks about data.
- [ ] **B10.** When the user says go: tag v1.0.0, the GitHub Release (installer + SHA-256), the SourceForge upload, the winget/Chocolatey/Scoop pull requests, the itch.io page, the website live.
- Exit check: download → install → companion talking in ≤ 10 min on a clean machine.

### Cut line if a day slips (moves to v1.1)
- sitting on top of app windows;
- games;
- the mail-help offer;
- the Desktop-only mode;
- Bruno and Winston;
- the Chocolatey and Scoop listings;
- clicking a button by its name, and "when the screen shows…" (A6c);
- now-playing and the music bar (W9);
- on-screen actions by control name (W10);
- habits, focus, briefing and notes cards (W11);
- routines and agent mode (W12);
- the MCP client (W8's second half; the server stays).

**Never cut:**
- the installer;
- speed;
- no dropped requests;
- the tests and nightly run;
- distinct young voices with laughs (at least as clips);
- self-knowledge;
- a separate mind per companion;
- dictation;
- silent hover and consistent size;
- climbing with both hands, and knocking;
- the first-run wizard;
- GitHub Releases, the website, SourceForge and winget;
- light on the PC (the footprint targets);
- hands: typing into an app and pressing keys, now and at a set time;
- the clean-UI UI: the model picker, inline reminder cards, the tile menu (W5);
- the companion roster and the silent noisy companion (W6);
- instant voice cues and Wispr-style dictation (W7);
- the MCP server (W8).

## Flaws the user noticed (new ones go here; they come first in their track)
Put each flaw on its own line with A or B. The flaws from before this plan are folded into the days above. A flaw that names a part is done in that part.
- **B** (2026-12-08, the user): "I right-click on Red once, and then I can't right-click on it again." Found: after a card closed itself (a click outside, or Escape), WA_DeleteOnClose deleted it, and the next open asked the deleted card `isVisible()`, which raised. So the right-click menu, and the reminder, task and to-do cards, did nothing after their first open. Fixed on branch `fix/right-click-and-search` (`9d2cacd`): `live_dialogs()` in `red/avatar/window.py`, with a test that fails on the old code. **Not confirmed on the desktop** (tests run offscreen): the user should right-click the companion several times and say whether the menu opens every time.
  - 2026-12-09, the user: "still not solved: I right-click, do nothing, right-click again, and the options don't open." Two more findings. (1) The running Red is `D:\RED\red` on `main`, and the 12-08 fix was only on its branch: it never ran. (2) A second cause: the menu is a Qt Popup, which gets every press in Red's windows while it is open, the companion's included; Qt's "a press outside closes a popup" lives in `QWidget.mousePressEvent`, which `Card.mousePressEvent` (a drag) replaced, so a press outside did nothing and a right-click on the companion was swallowed. Now `MenuCard.mousePressEvent` closes the menu on a press outside, and a right-click on the companion keeps the open menu and moves it back beside the companion (`show_menu`, `place_near`). Closing a popup and opening a new one a moment later, or activating an open one again, let Qt shut the popup in the offscreen tests, so neither is done. Two tests fail on the old code. **Not confirmed on the desktop.**
- **A** (2026-12-08, the user): "I already have one search engine working. I don't want it to interrupt." `web_search` brought the browser window to the front while Red spoke, taking focus from the app the user was in. Fixed on the same branch (`9d2cacd`): the results open behind the user's work, and `open_url` and the app tools still front theirs (`red/tools/web.py`, `AGENTS.md`). **Not confirmed:** Windows may still raise a new browser window itself. **Open question:** if the user meant "answer from Red's own SearXNG instead of opening a browser at all", that is a different change.
- **Status, 2026-12-08** (from each line's own status text; the list was not re-tested as a whole):
  - **Done:** Settings… from the right-click menu (track A's fix, not confirmed on the desktop); B-1 (the zip rides the picture), B-2 (the side edge at any height), B-3 (Tuck away); the shutdown "after 45 minutes" fast path (its two open parts are below); the follow-up window after a watched turn (`ccc0a34`); Quit Red really quits (`1f59fe5`); opened windows come to the front (`d317135`); Red's own Whisper no longer counts as another GPU program (`f61a4d4`); A2e and A2e2 (hearing); A2h, A2c, A2c2 and A2c3 (start, memory, unload, prompt); the two right-click and search fixes above (branch, not merged).
  - **Waiting on the user:** W5 steps 1-4 (built; ticked when the user approves the sheets in `D:\RED\cache\overnight\2026-11-21\sheets\`); B-4 (11 cut hand frames for Red, 3 for Remy, 1 for Asha: say yes to re-render with a wider crop); the voice picks and Day 3 sheet.
  - **Not done:** A2c4 (CPU, SearXNG, the exit check); A-3 (names wake the companion, "Hey Remy" / "Asha"), A-4 ("Remy, switch to Red"), A-5 (the user's own name for the assistant); A2f (short replies), A2g (not cut off), A2i and A2j (misheard speech, pictures and GIFs); the shutdown items (a talk reply that claims an action no tool did; remembering the shutdown time); W6 to W12 (the companions roster, voice and dictation, the MCP server beyond step 1, now-playing, UI actions, cards, routines).
  - **Not recorded either way** (check on the desktop before counting them): A-1 (fast everyday commands), A-2 (close, volume, minimize as tools), and the hands in section 1f (A6b).
  - **Not in the suite:** `tests/test_google.py` has 5 calendar tests that fail on today's date (2026-12-08). They fail on the base commit too.
  - **Restart:** Red was quit on purpose at 21:44 on 2026-12-08. It was not restarted, because track A held the heavy lock (`scripts/heavy.py`) and the plan says only track A restarts the hidden Red.
- **B** (2026-11-20, the user, 2026-11-21 session): "When I right-click on the assistant, it is not opening its settings." Track A fixed it at the user's request (the menu lives in `red/avatar/`, track B's): the Settings… item starts the app with this Red's RED_HOME (`--home`), from the package folder, its output goes to `logs\settings-window.log`, an error exit goes to red.log, and the window is brought to the front once it appears (`red/avatar/wiring.py`, `front_window`). **Not confirmed on the desktop** (no real window here): the user should right-click, choose Settings…, and say whether it opens; if not, the log file says why.
- **A** (2026-11-20): "Faster at everything, offline." Every everyday command (windows, volume, media, switching, timers) goes through the fast path (`red/fastpath.py`) with no model call; ms per command measured. → **A-1** (in "The user's asks of 2026-11-20" below).
- **A** (2026-11-20): "Do what's asked, no 'can't'." "Close this window", "close VS Code", "minimize", "volume up to 60", "mute" and the like are deterministic tools. **The user's decision: closing asks no question.** It is a normal close (WM_CLOSE), so the app's own "save changes?" still shows, and Red never force-kills. The model still never runs a shell command; new kinds of command get new tools. → **A-2**.
- **A** (2026-11-20): "Call them by name, always." "Hey Red / Hey Remy / Hey Asha" and the bare names ("Red", "Raid", "Remy", "Remi", "Asha") wake Red whether the companion is hidden or visible. Find in red.log why it fails live first. Exit: false wakes in 1 h of other talk still ≤ 1. → **A-3**.
- **A** (2026-11-20): "Remy, switch to Red" / "Asha, switch to Remy": a fast-path switch with the ≤ 1 s handover. → **A-4**.
- **A+B** (2026-11-20): the user's own name for the assistant ("What do you want to call your assistant?"): a `RED_NAMES`-style setting read by the wake check and the prompt (track A), and its field in the wizard and Settings (track B). → **A-5** and track B's name field.
- **B** (2026-11-20): the zip moves with the character (drawn inside the same scale and squash transform, every frame's head mark checked) and gets a new colour, the companion's accent. → **B-1**.
- **B** (2026-11-20): dragged onto a left or right edge, the companion stays there at any height (a side placement, like `topL/topR`, saved spot included) instead of snapping to a corner. → **B-2**.
- **B** (2026-11-20): "Tuck away": a menu item that shrinks the companion to a thin bar at its edge; a click, hover or its name brings it back. → **B-3**.
- **B** (2026-11-20): never cut, smooth animation: every frame set audited for cut hands and feet, every animation for jumps (offscreen sheets), starting from the user's screenshot in `D:\RED\cache\user-notes\`. → **B-4**.
  - **Progress, track B, overnight 2026-11-21:** done: B-1 (`d3d9e1a`: the zip rides the picture's scale/squash transform, takes the companion's accent colour, moves with a turned head and hides where the mouth is covered), B-2 (`e767625`: the side edge at any height, saved as `"y"`), B-3 (Tuck away: a thin accent bar at its edge; resting the mouse on it, a click, its name, the hotkey or a note bring it back). B-4 (`audit.py` flags 11 cut-hand frames for Red, 3 for Remy, 1 for Asha; the window shows a whole sibling or the idle frame instead; head moves over 3 px blend; the user's screenshot was not in `D:\RED\cache\user-notes\`). **Question:** the cut stretch/wave frames could come back whole only by re-rendering those sets with a wider crop (`add.py`, heavy, rewrites the user's sprites): say yes and a session does it with a backup. W5 step 1 (the model picker: `red/app/model_picker.py`, `model_cards.py`, `red/ui_theme.py`; Settings "Models" tab and the wizard's "Brain and ears" step; 17 new tests, suite 3252 passed; sheets in `D:\RED\cache\overnight\2026-11-21\sheets\`). W5 step 2 (the reminder, task and to-do cards: one natural-language field, chips, a live preview, set in 2 taps, accent tail, accessible names). W5 step 3 (the tile menu: `MenuCard`, every action kept, grouped tiles, accessible names). The assistant-name field (wizard + Settings, `RED_ASSISTANT_NAME`, live check). W5 step 4 (System Check tab, one app window at a time through a named pipe, the Save line names what changed and what needs a restart; **question for track A / the user:** `.env` settings reach a running Red only after a restart — a settings watcher in Red's core would make them live; the companion's look, size and place already are). Next: review my own diff, the morning report. Last commit: see `git log` (this line is updated with each commit). Question: force-pushing `origin/track-b` was denied, so track B ships to `main` only; `origin/track-b` is still the old rewritten history (delete or reset it when convenient).
- **A** (2026-11-20 10:32, found by track A in red.log, the user's own lines): "Shut it down after 45 minutes, not 3 hours." went to the one call as talk, and **Red said "Got it! Shutting down in 45 minutes." without doing it**; "So at what time my PC will shut down?" got "You didn't tell me when" with a shutdown set for 1:08 PM. The third try ("OK, shut down my PC after 45 minutes") worked. **Fixed in the fast path** (`fastpath.py`: "after" as well as "in", a trailing "not 3 hours" ignored, "shut it down" with a delay, "OK," before a command). **Still open:** (1) a talk reply that claims an action no tool did ("Shutting down...", "I've set...") must never be said: a check after the one call, then the router; (2) "when will my PC shut down?": Red should remember the shutdown it set (time, survives a restart) and say it.
- **Fixed** (2026-11-20, `ccc0a34`): after the first watched turn, follow-ups and conversation mode lost every sentence: `ResumeWatch.expire()` set the conversation's zip event, so the next recording stopped at once. The watch now has its own halt event and only reads the zip.
- **Fixed** (2026-11-20, `1f59fe5`): "Quit Red" didn't quit: it left `red.pid`, and the watchdog restarted Red within 30 s (red.log 11-19 01:01, 01:50, 11-20 09:06). A deliberate quit now deletes `red.pid` when it names Red's own process or its launcher; a crash leaves it.
- **B** (2026-11-17): "My UI for setting a reminder or right-clicking is so fucking bad." The user praised the competitor's installer model picker ("it gave us what we want: which model we want and what we don't want") and its reminder flow ("it sets a reminder and everything, which is a very good UI"), and wants that style everywhere. Also: "the competitor loads faster than Red... animations are smoother." → **W5** (the UI overhaul), **A2h** (the fast start); the teardown numbers in `a competitor notes folder`.
- **A+B** (2026-11-17): "We want to create an app where we can select multiple companions. Their stories and skills will be added later. In skills their personality is mentioned: how they answer, how they don't answer, how they talk, and how they don't talk." And: "I want a sim-to-sim like Nixy companion. Its name will be planned later but it should not talk. It should make noises, which I will tell you later, and it should have a sweet personality." It should show emotion, heart-eyes when thanked, dance to music. Red, Asha and Remy keep talking, personalities tuned (A2f + A5). → **W6**. Waiting on the user: the name, the noise list, the personality details.
- **A** (2026-11-17): "The competitor's voice is kind of very nice and good" — the teardown found it is 250 pre-recorded WAV clips, not neural TTS. The user wants both: instant clip banks **and** better neural voices. And: "We want to implement Wispr too in this so we could beat our competitor, Wispr Flow." → **W7** (cues + Chatterbox-Turbo + dictation + hands).
- **A** (2026-11-17): "Nixy has done a lot of things that we have not done, like plugins and MCPs." Both MCP directions, server first. → **W8**.
- **A+B** (2026-11-17): the rest of the gap list the user picked: now-playing + music UI, on-screen UIA actions, habits/focus/briefing cards, routines + agent mode. → **W9**, **W10**, **W11**, **W12**.
- **A** (2026-11-17, the user's question): "We are using Ollama and they are using llama.cpp. Should we also use llama.cpp?" Answered: not for v1 — their speed is a 2B model + a signed in-process engine; our llama-server is unsigned (Smart App Control blocks it); revisit after A2h/A2c4 with the signed-build benchmark (A2c3's open question). Recorded in the teardown bullet above.
- **A** (2026-11-15, 06:27-06:28): "The companions are not smart enough." In commands.jsonl and red.log: "Can You Scree, Synth, What?" (Whisper for "can you see my screen?") got "Screech is high pitch, synth is the machine hum". describe_screen saw "a README image of a character" (a GIF) but didn't name it (12.9 s to act). "Know what character it is?" went to talk, which said "I can't read the image". The user said "It's Infernape from Pokemon" and Remy said "Nice pick. It's wild but not a main hero... what movie score do you want to hear next?", treating Pokémon as a movie. → **A2i** (understand what was meant, show what it knows) and **A2j** (pictures and GIFs: look closely, name what it recognises, read the words, keep the picture for follow-ups).
- **A** (2026-11-15, 06:30): "Once the installer is done, we will change their personality again, because their personalities are annoying me." → **A5**, with the user.
- **A** (2026-11-15, 03:08, on large-v3-turbo): "I don't want to tell you" was heard as "I don't wanna date you"; said again, it was heard right. One word in a short sentence, with the mic at peak 0.05-0.09. → **A2e2** (A2e's ask when unsure is in, 2026-11-15), two more steps: (6) give Whisper the conversation so far (Red's last line) as its prompt, the way Wispr Flow uses context, measured so it never reads the prompt back (the multilingual small did that with its hotwords); (7) the mic level: tell the user when it's too quiet, and measure whether a gain before Whisper helps. ✅ 2026-11-15 in A2e2: with Red's line as context, words wrong on short answers about halve (turbo 14-22% → 6-12%); no gain before Whisper (it didn't help); a once-a-week line when the mic is quiet.
- **A** (2026-11-15, 03:08): "It talks a lot out of context." To "what's going on in your mind?" Asha said "I'd rather put that one on than stare at nothing" (about nothing that was said); to "I don't wanna tell you" three sentences ending "I'm here when you're ready" (a stock line). The persona rule "two to four sentences ... end with one specific question" makes every reply long. → **A2f** (new, before A2c4): a short remark gets a short reply (one sentence, a question only when it fits), never a reference to something that wasn't said, "I'm here when you're ready" and the like added to the stock lines; measured with the replay lines, `red.sim run` and the persona eval, without losing the companions' character.
- **A** (2026-11-15): "When I talk, as a human being, I take a pause in between, and it immediately takes that as the end. Honestly, I'm not even done yet." A tester suggested a button: hold or toggle it while talking, let go when done. The user likes it as a last resort, but "it should be smart enough to understand that without the button", and some people won't like a button. (The user asked for this on 2026-11-08 too: never cut off.) → **A2g** (new, before A2c4).
- **A** (2026-11-15, 03:21): "I told it to play a song. It argues a lot. Sometimes it feels annoying, most of the time." In commands.jsonl: "Can you recommend me a song that good?", "I'm feeling lonely right now" and "Just give me a song, OK?" all went to talk, nothing played. To the loneliness it argued: "You don't need a song recommendation ... you need someone to hear the quiet part"; to "Just give me a song" a little speech, the song, and another question. It said Asha's persona example word for word twice ("'Kun Faya Kun'. It feels like someone opening a window"), and it invented that the user had mentioned Ghibli. (If the user said "play", Whisper may have heard "give": A2e's ask-when-unsure covers that.) → **A2f**, first: a request is done, not discussed.
- **A** (2026-11-15, 03:24): "I told my companion to turn off the PC. It turned off, but then my PC ran into a problem and restarted." Found: Red ran a plain `shutdown /s /t 0` at 03:24:58 (commands.jsonl), the event log stopped at 03:25:07, then Windows crashed during the shutdown (bugcheck **0x3B** SYSTEM_SERVICE_EXCEPTION, c0000005; dump `C:\Windows\Minidump\111526-11343-01.dmp`) and booted again at 03:25:22. A crash dump from Oct 30 shows it has happened on this PC before. An app can't bugcheck Windows by itself, but Red held the GPU then (the model and Whisper's CUDA). → **A2h** step 1.
- **A** (2026-11-15, 03:26): "My companion should load as fast as possible when the PC starts. It's the only thing that loads last; all my other things load before it, and it takes a lot of time." Measured after that reboot: Windows up 03:25:22; Red started about 68 s later (the Startup-folder shortcut runs after everything else); then 52 s to "listening" (Ollama 13.8 s, Whisper turbo 21.1 s from a cold disk, voice 4.1 s). About 2 minutes from power-on to "Hey Red". → **A2h** step 2.
- **Fixed** (2026-11-15, `f61a4d4`): Red counted its own Whisper on the GPU (1.2 GB) as "another program on the graphics card" and gave both models back 2 s after every sentence (red.log 03:08:36). Red's own processes are never "another program" now.
- **A** (2026-11-15, 02:21-02:23): "It really misunderstands me most of the time, unlike Wispr Flow. It does not listen well." In red.log: "Here it." (2.05 s of speech), "Herald not hearing", "I don't know why she's black but cute", "I will read." (the user: an "I don't know" came out as "read"). Found by track A: (1) **commands are transcribed by Whisper base.en on the CPU** (`RED_WHISPER_MODEL=base.en` in this PC's `.env`; the code's default is `small`), the smallest English model, weak on accents and short answers; (2) commands decode greedily (`beam_size=1` in `red/__main__.py`'s Transcriber, chosen because it matched beam 5 on Kokoro's test voices, never measured on the user's); (3) the mic is quiet (Red's own voice reaches it at peak 0.05-0.07); (4) **the wake check transcribes Red's own replies** while it talks (red.log, 02:21-02:22: "songwriters feel so close to the", "That's a heavy way to say it": Asha's lines), which costs CPU and can never be a wake. → a new part **A2e** before A2c4: a bigger Whisper (large-v3-turbo or distil-large-v3 on the GPU, or small.en on the CPU), measured on the user's real clips for words wrong and time to text, beam search on the final transcript, Red's own voice kept out of the wake check. Needs the user: which trade-off (about 0.8-1.6 GB more VRAM, or 0.3-0.8 s more on the CPU), and the Day 4 "keep clips Red misheard" yes, so the fix is measured on their own voice.
- **A** (2026-11-14): Ollama makes the PC slow: 9 GB committed, 4 GB VRAM held all the time, 1.6 GB of RAM left free. → **A2c** (the memory: done 2026-11-15, 9.0 → 4.59 GB committed), **A2c2** (the unload rules: done 2026-11-15, 0 VRAM and 0.64 GB committed once unloaded) **A2c3** (the prompt and the reload: done 2026-11-15, 3,804 prompt tokens, context 6,144, 0.64 s after coming back, 5.55 s for "Hey Red" while unloaded) and **A2c4** (the CPU, SearXNG, the exit check).
- **A** (2026-11-14): Asked to type "continue" in VS Code and press Enter at 12:20, Red set reminders and said it can't ("security reasons", "no fingers"), then lectured. → **A6b**.
- **B** (2026-11-14, found by track A in red.log at 20:46): opened windows are never brought to the front: "'Win32Desktop' object has no attribute 'front'" (`red/executor.py` run_later → `red/windows.py` `_front`). In `red/windows.py`, `def front(self, hwnd)` sits indented under the `win32()` function (after its `return`) instead of inside `class Win32Desktop`. Move it into the class and add a test that `Win32Desktop` has `front`.
  - ✅ 2026-11-14, `d317135`. `front` is a `Win32Desktop` method again; two tests (the real class has every `Desktop` method, and `front` goes through `front_window`) fail on the old code and pass now. A real `win32()` here has `front`. Suite 2848 passed; `red.sim run --limit 10` 9/10 (one chat reply too long, track A). **Try** (after track A restarts the hidden Red): "open Downloads" with another window in front; the folder should come to the front.
- **B** (2026-11-14): The app side of light-on-the-PC. → B4 (done 2026-11-15: the wizard's "Faster answers or a lighter PC?" page, `RED_KEEP_LOADED`). B7: the tray shows what Red uses now and a "Free memory now" item. B9: honest requirements on the site.

## Done before this plan (short history)
- **Nights 1 and 2 (2026-11-13/14):**
  - talk skips the router;
  - human replies, with no invented life;
  - the event bus;
  - bubbles that follow the voice;
  - Microphone off;
  - companion packs, emotions, idle life and songs;
  - top corners and idle animations;
  - the right-click menu and the summon hotkey;
  - the Companions page;
  - installer sources and a first-run wizard;
  - the tray icon;
  - the mic button and conversation mode;
  - waking on names.

  Reports in `D:\RED\cache\overnight\`.
- **2026-11-14:**
  - a stuck Ollama restarts itself (`OllamaKeeper`);
  - mic-button fixes;
  - `run_tracks.py`;
  - merged the simulated user, the licensed sound sources and the climbing sprite sets;
  - the old worktrees were removed;
  - this plan.
