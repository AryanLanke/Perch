# Perch

**Perch is a companion for Windows.** A small character lives at the edge of your screen; say
**"Hey Perch"** or press **Ctrl+Alt+R**, ask for what you need, and Perch does it: opens a folder or an app,
finds a file, writes or fixes code, sets a reminder, plays a song, drafts an email. It answers out loud,
tells you what it did and where the result is, and asks before anything that can't be undone.

Everything that thinks runs on your PC. Speech recognition, the voice and the language model are all
local, Perch never calls a cloud model, and it needs no account and no subscription.

---

## What Perch does

- **Listens** when you press **Ctrl+Alt+R** or say **"Hey Perch"**, and answers out loud.
- **Opens things:** folders, apps (Notepad, Calculator, File Explorer, Word, Excel, PowerPoint, Outlook,
  VS Code and the ones you add), websites, and Windows Settings pages.
- **Finds files** by name on your PC and opens the one you pick.
- **Searches the web** and reads the pages so it can answer: the web, YouTube, images, maps, news,
  Wikipedia, the weather, the latest headlines.
- **Plays music and video** on YouTube: a song, an artist, a genre, a podcast, a trailer. Pause, resume,
  next, previous, stop, and the volume.
- **Keeps your day:** timers, reminders, a to-do list, and "tell me when this app finishes".
- **Writes code:** new code from your words, explains or fixes code on your clipboard or in a file, opens
  your coding tool on a project, and hands a task to a coding agent.
- **Handles mail and calendar.** Without signing in, it writes email drafts in your mail app for you to
  send. With the optional Google sign-in, it reads your mail, replies, sends, and reads and changes your
  Google Calendar.
- **Looks at your screen** when you ask ("what's on my screen?"), reads the text on it, and answers.
- **Remembers you:** your name, the people in your life, what you tell it, what you were doing today. All
  in plain files you can read and delete.
- **Types for you:** hold the dictation key (Ctrl+Win by default), talk, and your words are typed into
  whatever app is in front.
- **Looks after the PC:** closes and snaps windows, takes screenshots, locks, sleeps, shuts down and
  restarts (with a delay), and empties the Recycle Bin.
- **Checks your Git repos** against GitHub: what's unpushed, behind or uncommitted.
- **Perch, your companion:** a little creature that peeks out of its pocket at the edge of your screen,
  pale enough not to get in the way. More companions will come back in a later version.

Perch runs on Windows only.

---

## Requirements

- **Windows 11, 64-bit.**
- **8 GB of RAM** or more.
- A **microphone**, for voice commands. Typed commands work without one.
- About **8 GB of free disk space.** The installer is under 200 MB; on first run Perch downloads the model
  runtime and the models, 3.5 to 6 GB, each checked against its SHA-256.
- A GPU is optional but makes Perch much quicker:

| Your PC | What Perch uses |
|---|---|
| NVIDIA GPU with 8 GB or more | Qwen3.5 9B on the GPU |
| GPU with 4 to 8 GB (RTX 3050, 4050 class) | Qwen3.5 4B on the GPU, speech recognition on the CPU |
| No GPU | Qwen2.5 3B on the CPU, the fastest choice without a graphics card |

Perch picks the model that suits your PC during the first run, and you can change it later in Settings →
Models.

Perch loads the model only while you're using it. After a while without a command (15 minutes with a
graphics card, 5 without; you can change this) the model is unloaded and its memory is freed. Everything
Perch started stops when Perch stops, even if Perch crashes.

---

## Install

1. Download **`Perch-Setup.exe`** from [GitHub Releases](https://github.com/AryanLanke/Perch/releases) or from
   [SourceForge](https://sourceforge.net/projects/perch-companion/files/).
2. Check the download against the SHA-256 in the release notes (both sites publish the same hash):

   ```powershell
   Get-FileHash .\Perch-Setup.exe -Algorithm SHA256
   ```

   The hash it prints must be identical to the published one. If it isn't, delete the file and download
   it again: it was changed or cut short on the way.
3. Run `Perch-Setup.exe`. It installs for you alone, needs no administrator and no Python, and puts Perch in
   `%LOCALAPPDATA%\Red` with a Start menu entry and, if you tick it, a shortcut so Perch starts when you
   sign in.
4. Windows will warn you that the publisher is unknown, because the installer isn't code-signed yet:

   - **SmartScreen:** click **More info**, then **Run anyway**.
   - **Windows 11 Smart App Control** blocks unsigned installers outright, and there is no "run anyway".
     Turning Smart App Control off is a one-way change: Windows can't switch it back on afterwards. So
     if Smart App Control is on (Settings → Privacy & security → Windows Security → App & browser
     control), **wait for the signed build** instead of turning it off. Perch works without it; the
     installer just has to be signed first.

The first time Perch starts it asks a few questions (see below) and then downloads the models. Nothing is
downloaded without a pinned version and a hash.

---

## First run

The wizard takes a couple of minutes and writes nothing until you press Finish:

1. **Hello.** Your name, what you do, and what you'd like help with. Perch puts this in your profile and
   uses it when it talks to you.
2. **Your PC.** What Perch found: memory, graphics card, and the tier it suggests.
3. **Faster answers or a lighter PC.** How long the model stays loaded between commands.
4. **Brain and ears.** The language and speech models, with a card for each: its size, what it adds, and
   whether it fits your PC. The ones that suit your PC are already chosen.
5. **Microphone.** Which microphone, with a level meter.
6. **How Perch listens.** By name ("Hey Perch"), all the time, or from the button, and the dictation key.
7. **Who is Perch to you.** The companion and the voice (with a sample to play), plus how chatty it is.
8. **Downloads.** The model runtime and the models, each verified against its SHA-256, then a short test
   of how fast this PC is.
9. **Done.** How to call your companion.

---

## Talking to Perch

Press **Ctrl+Alt+R** (or say "Hey Perch"), wait for the short beep, then speak. Perch stops listening about a
second after you finish and answers out loud.

- **The screen:** while Perch works, a small character sits at the edge of your screen and shows what it's
  doing: listening, thinking, asking, speaking. If the companion's pictures aren't installed on your PC,
  Perch shows a soft glow around the screen edge instead. It never takes the keyboard focus.
- **The tray icon:** right-click it for the companion's menu — talk, set a reminder or a task, switch
  companion, move it, change its size, sleep, quiet mode — and for Settings.
- **Settings:** every page in one window, including System Check (is Perch running and does everything it
  needs work, with fixes) and Models.
- **"Hey Perch" not waking it?** Run `python -m red wake-test` (source install) or open Settings →
  Listening and use the wake test: it prints what the microphone hears and whether it is too quiet. If
  the wake word can't start at all, Perch says so once and keeps working with the shortcut.
- **Your voice only:** run `python -m red voice-setup` and say "Hey Perch" ten times. Then set
  `RED_VOICE_MATCH=on` and Perch answers only your voice; the shortcut always works. Only the words it
  heard and numbers describing your voice are saved, never the recordings.
- **Cutting in:** say "Hey Perch" (or press the hotkey) while Perch is speaking and it stops to listen.
- **Conversation:** click the microphone on the companion, or pick "Talk to me", and everything you say
  is for Perch until you click again, say "that's all" or "zip it", or go quiet for a minute.
- **Quiet mode** (in the menu) stops the unasked comments and the idle chatter; commands still work.
  "Zip it" or "not now" makes Perch deaf to conversation mode until you click the microphone again or say
  "Hey Perch".

---

## What you can say

You don't need exact words; these are examples.

| To | Say |
|---|---|
| Open a folder | "open my Downloads folder", "open my projects folder" |
| Start an app | "open notepad", "open PowerPoint", "open VS Code" |
| Open a website | "open YouTube", "open github.com" |
| Search the web | "search the web for cheap flights to Goa", "show me pictures of the Eiffel Tower", "find Pune on the map", "latest news about the World Cup", "look up Marie Curie on Wikipedia" |
| Find a file | "find my resume", "where is the budget spreadsheet", then "open the second one" |
| Write an email | "compose a mail to mom about dinner on Sunday" |
| Mail and calendar (with Google) | "any new mail?", "read my mail from Rahul", "reply saying I'll come tomorrow", "mail Mom that I'll be late", "what's on my calendar tomorrow?", "add a meeting Friday at 3" |
| Play something | "play Believer", "play some Arijit Singh", "play a podcast about loneliness", "next song", "pause the music" |
| Volume | "volume up", "turn it down", "mute", "set the volume to 30 percent" |
| Timers and reminders | "set a timer for 5 minutes", "remind me to call mom at 6 pm", "what are my reminders" |
| Code | "write a Python script that renames my photos", "explain this" (with code on the clipboard), "fix this", "open my project in VS Code" |
| Your screen | "what's on my screen?", "read the error on my screen" |
| Your day | "add milk to my to-do list", "what did I do today", "remember my sister is Priya", "what do you know about me" |
| The PC | "close this window", "snap this to the left", "take a screenshot", "lock my PC", "put the PC to sleep", "shut down in 3 hours", "cancel the shutdown" |
| Your repos | "check my repos", "is my red repo pushed" |
| Several at once | "open Chrome and search flights to Delhi", "set a timer for 5 minutes and remind me to call mom at 6 pm" (up to four; Perch stops at the first one that fails or that you say no to, and tells you which) |

Email drafts are never sent: with the Google sign-in you get one read-back ("Sending to Mom: I'll be late.
Send?") and Perch goes ahead only on a clear yes. The Google sign-in itself is a one-time step from a
terminal, `python -m red google-login`; it is optional, and everything else works without it.

---

## Privacy

- **Everything stays on your PC.** Your voice, your screen and your commands are never sent to a cloud
  service, and the language model runs here. Commands and their results are logged in
  `RED_HOME\logs`, on your PC, rotated, and deleted with the rest when you uninstall.
- **Web answers are the one thing that leaves.** For a question it can't answer alone, Perch reads
  Wikipedia and searches the web through its own copy of [SearXNG](https://docs.searxng.org/), which
  runs on your PC. The words of your question go to the search engines SearXNG asks, and Perch downloads
  a few result pages; those sites see your internet address, exactly as they would if you searched in
  your browser. No voice, account, cookies or history is sent. Set `RED_WEB_SEARCH=off` and Perch answers
  from Wikipedia only; with no internet it answers from its own knowledge and says so.
- **The screen is read only when you ask.** Perch takes one screenshot, reads its text with the OCR built
  into Windows, and deletes the screenshot at once. Password managers, banking pages and password fields
  are never read.
- **Google is optional and separate.** If you sign in (`python -m red google-login`), the mail and
  calendar text you ask about goes between Perch and your own Google account, and nothing else does. Perch
  asks for the smallest permissions that work. The sign-in token is encrypted for your Windows user with
  Windows DPAPI, kept in `RED_HOME\config`, and never put in the repository. `python -m red
  google-logout` revokes it and deletes it.
- **Your memory is yours.** What Perch remembers lives in plain files under `RED_HOME\memory`, readable and
  deletable, and "forget that" removes it.
- **No accounts, no tracking, no telemetry.** Perch checks nothing and reports nothing in the background.

## Safety

- **Perch asks before anything it can't undo:** shutting down, restarting, sleeping, emptying the Recycle
  Bin, sending a mail or a message, deleting a calendar event, forgetting a memory, and giving a coding
  agent a task. It reads the action back with the exact time or wording, and only a clear yes goes
  ahead. A no-word anywhere ("no", "don't", "stop", "cancel"), an answer that isn't a yes ("okay"), or
  30 seconds of silence cancels. "Cancel the shutdown" always works.
- **Harmless things don't ask.** "Can you open YouTube?" opens YouTube, like an order would.
- **The model never reaches a shell.** Perch turns your words into one checked tool call and then runs
  that tool with schema-checked arguments. No text the model wrote is ever run as a command or a path.
- **Only what you allow.** Perch opens Windows' standard folders and the folders and apps listed in
  `RED_HOME\config\allowlist.toml`; if nothing matches, it says so instead of guessing. Finding a file
  only reads: Perch opens the file's folder, never runs what it found.
- **Windows are closed, never killed.** "Close this window" sends the window's own close message, so the
  app asks you to save. Perch never terminates a process and never touches the taskbar or desktop.
- **Typing is checked.** Perch types only through the clipboard, puts your clipboard back afterwards, and
  asks first when the window in front is a terminal, because a terminal runs what is typed into it.
- **Shutdowns are limited and cancellable:** at most 24 hours ahead, announced out loud, cancellable at
  any time. When the time comes, Windows closes your apps without asking, so save your work first.
- **Downloads are verified.** The model runtime, the language model and the speech, voice and wake word
  models are pinned to exact versions and checked against SHA-256 hashes.
- **Secrets stay out of the repo.** Tokens and passwords live in `RED_HOME\config`, encrypted for your
  Windows user, and are never committed.

---

## Files, settings and plugins

Everything Perch downloads or writes lives in one folder, `RED_HOME` (default `%LOCALAPPDATA%\Red`):

```
RED_HOME\
├── bin\          # the model runtime
├── models\       # the language, speech and voice models
├── companions\   # your own copies of the companions
├── plugins\      # your plugins
├── config\       # .env, allowlist.toml, repos.toml, contacts.toml, secrets\
├── memory\       # profile, facts, to-dos, past chats
├── cache\        # caches and downloads
└── logs\         # red.log, commands.jsonl
```

- **Settings** are in the settings window. Under the hood they are `RED_HOME\config\.env`; every key is
  listed with a comment in [.env.example](.env.example), and an environment variable set in Windows wins
  over the file.
- **`allowlist.toml`** adds the folders and apps Perch may open. The name you say is only a lookup key
  ("open my projects folder"). Use single quotes around Windows paths:

  ```toml
  [folders]
  projects = 'D:\Projects'

  [apps]
  "vs code" = '%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe'
  ```

- **`repos.toml`** lists the repos for "check my repos"; **`contacts.toml`** turns a name into an email
  address for drafts. Without an entry Perch opens the draft with the recipient empty and tells you.
- **Plugins** add tools and can be turned off: a to-do list, Spotify, Discord, WhatsApp, and coding tools
  for your editor.

If something goes wrong, `python -m red doctor` checks everything Perch needs and tells you how to fix
what it finds, and Settings → System Check shows the same list in the app. `RED_HOME\logs\red.log` has
the details; it stays on your PC.

---

## Uninstall

Settings → Apps → Installed apps → **Perch** → Uninstall (or the Uninstall entry in the Start menu). Perch
stops, removes the program and its shortcuts, and then asks whether to keep your memory, settings,
companions and downloaded models in `%LOCALAPPDATA%\Red` so a later install picks up where you left off.
Answer No to delete all of it, or delete that folder yourself.

---

## Build from source

Windows 11, PowerShell, Python 3.11 or newer and Git:

```powershell
# Optional: choose where Perch keeps its data (default is %LOCALAPPDATA%\Red)
$env:RED_HOME = "D:\Red"

git clone https://github.com/AryanLanke/Perch.git "$env:RED_HOME\red"
cd "$env:RED_HOME\red"
python -m venv "$env:RED_HOME\.venv"
& "$env:RED_HOME\.venv\Scripts\Activate.ps1"

$env:PIP_CACHE_DIR = "$env:RED_HOME\cache\pip"
$env:HF_HOME = "$env:RED_HOME\cache\huggingface"
pip install -r requirements.txt

New-Item -ItemType Directory -Force "$env:RED_HOME\config"
Copy-Item .env.example "$env:RED_HOME\config\.env"

python -m red setup    # downloads the model runtime, the language model and the voice models
python -m red doctor   # checks that everything is in place, and says how to fix what isn't
```

If you set `RED_HOME`, set it again in every new PowerShell window, or set it once as a user environment
variable. Perch downloads a pinned build of Ollama for you and starts it only while Perch is running; if
Ollama is already running on your PC, Perch uses that instead.

From a source install:

```powershell
python -m red                          # voice: Ctrl+Alt+R or "Hey Perch", then speak
python -m red --typed                  # type commands instead; 'quit' to stop
python -m red --dry-run                # type commands and only see what Perch would do
python -m red run "open Downloads"     # run one command
python -m red route "open Downloads"   # only show what Perch would do for one command
python -m red app                      # the settings window
python -m red doctor                   # check the setup
python -m red background               # run with no window; `python -m red stop` stops it
python -m red startup on               # start Perch when you sign in (`off` to undo)
```

Tests, with the development requirements:

```powershell
pip install -r requirements-dev.txt
$env:QT_QPA_PLATFORM = "offscreen"
python -m pytest --basetemp="$env:RED_HOME\cache\pytest-tmp"
```

The installer builds with `installer\build.ps1` (Inno Setup); see [installer/README.md](installer/README.md).

---

## Licence

GNU General Public License, version 3 or later (GPL-3.0-or-later), copyright 2026 Aryan Lanke. See [LICENSE](LICENSE). Perch bundles GPL-3.0 parts (the Piper voice engine), which is why it is not MIT. The models, voices and sounds Perch downloads, and the packages the installer
bundles, are listed with their licences in [THIRD_PARTY.md](THIRD_PARTY.md).

Perch is developed in the open. If you want to work on it, [AGENTS.md](AGENTS.md) has the developer
commands and the rules, and [docs/architecture.md](docs/architecture.md) says how the parts fit together.
