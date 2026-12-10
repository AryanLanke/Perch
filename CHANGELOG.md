# Changelog

All notable changes to Perch are listed here. Versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Changed
- **Perch is now the companion.** A small creature peeking out of the pocket from the app icon, pale and
  see-through on your desktop, with eyes that look around, bob when it talks and curve when it's happy.
- **Perch lives at the notch:** small (60 px wide; Small and Large in the menu), sitting at the top centre of
  the screen just below the camera, its pocket's corners against the top edge. Its eyes are calm and have no eyelids:
  about once a minute they slowly look around, then come back to the middle. After a quiet minute it tucks itself away into the
  top edge, leaving a thin strip; touch the strip with your mouse (or say "Hey Perch") and it slides back out. Rest your mouse on Perch and it watches your cursor wherever
  it goes for a few seconds. Its eyes rise a little and bob when it listens or talks, and show how it feels. Speech bubbles,
  sleep, picking it up, moving it and the other effects of the old companions are gone while new ones are made.
- Perch speaks with **Bella**, a warm woman's voice. Prefer a man's voice? Pick **Echo** in Settings → Voice.
  (If you had chosen another voice before, Perch now uses Bella until you pick.)
- The wake phrase is now **"Hey Perch"**. If you taught Perch how you say "Hey Milo" (voice setup), run it
  again for "Hey Perch".
- Milo, Remy, Asha, Bruno and Winston are resting for now. They will come back in a later version; your edits
  to them are kept. Every feature stays.

### Fixed
- Only one Perch runs at a time. Pressing Ctrl+Alt+R while Perch was already running could start a second
  copy, and the two would talk over each other (one cutting in and starting the sentence again) and miss
  "Hey Perch". A second start now stops straight away.

## [1.0.0] - 2026-12-09

The first release of Perch: a local companion for Windows 11. Say **"Hey Milo"** or press **Ctrl+Alt+R**,
ask for something, and Perch does it out loud and on your PC. No cloud model, no account, no subscription.

### Added

**Listening and talking**
- The wake word (**"Hey Milo"**, plus each companion's own name and the fuzzy mishearings of it) and the
  **Ctrl+Alt+R** shortcut. If the wake word can't start, Perch says so once and keeps working from the
  shortcut.
- Speech recognition with Whisper on the CPU by default, and Kokoro voices (27 of them) with Piper as a
  fallback. Each companion has its own voice.
- **Conversation mode:** click the companion's microphone, or pick "Talk to me", and everything you say is
  for Perch until you click again, say "that's all" or "zip it", or go quiet for a minute. A sentence that
  only sounds like dictation gets "For me?" instead of being dropped.
- **Never cut off mid-thought:** Perch learns your own pause lengths, waits for an unfinished sentence, and
  a reply that was cut short can be taken back and joined up to 2.5 seconds later.
- **Dictation:** hold **Ctrl+Win**, talk, and your words are typed into the app in front (double-tap to
  keep it on). Your words are pasted, never run, and the clipboard goes back as it was.
- **Your own name for the assistant** ("Hey Nova"), next to the companions' names.
- **Voice match:** Perch can answer only your voice after "teach Perch your voice".
- Typed mode, `--dry-run`, `python -m red run "…"` and `python -m red route "…"` for the same work
  without a microphone.

**What Perch can do**
- Open folders, apps (including Word, Excel, PowerPoint, Outlook, VS Code), websites and Windows Settings
  pages; find files by name and open the one you pick.
- Search the web and read the pages so it can answer, including YouTube, images, maps, news, Wikipedia,
  weather and the latest headlines.
- Play anything on YouTube (songs, artists, podcasts, videos, trailers), and pause, resume, next,
  previous and stop; volume up, down, mute and set to a percent.
- Timers and reminders in every common form ("in 10 minutes", "at 6 pm", "tomorrow"), a to-do list, a
  recap of your day, and "tell me when this app finishes".
- Write code, explain or fix code from the clipboard or a file, open your coding tool on a project or a
  file at a line, hand a task to a coding agent, and hear what it changed.
- Email drafts in your mail app, and with the optional Google sign-in: read mail, reply, send, and read,
  add, move or cancel calendar events. Names come from your Google contacts, then `contacts.toml`.
- Look at your screen when you ask, with the OCR built into Windows, and read the text on it.
- Hands: type your own words into an open app, and press one key or a fixed shortcut.
- Windows: close, minimise, maximise, restore, snap, show the desktop, and switch to an open app.
  Windows are closed with their own close message; no process is ever terminated.
- Lock, sleep, shut down and restart with a delay of up to 24 hours, cancel a planned shutdown, take a
  screenshot, and empty the Recycle Bin.
- Check your Git repos against GitHub: unpushed, behind, diverged or uncommitted.
- Remember your name, your people and what you tell it, in plain files you can read and delete, and say
  what it remembers; "forget that" removes it.
- Five companions — Milo, Remy, Asha, Bruno and Winston — each with its own personality, taste in music
  and voice; switch by voice or from the menu.
- Plugins: a to-do list, Spotify, Discord, WhatsApp, and the coding tools.
- An **MCP server** (`python -m red mcp`) that gives another app Perch's safe tools only: timers,
  reminders, the to-do list, memory and the time.

**On screen**
- The companion at the edge of your screen, at any height on the left or right edge, showing listening,
  thinking, asking and speaking, with a microphone button, a zipped mouth, a "Tuck away" bar, pick-up
  reactions and a right-click menu of grouped tiles.
- A chat window you can type in, a glow, a corner card, Windows notifications or nothing at all
  (`RED_OVERLAY`), plus a tray icon with the same menu.
- The **settings window**: Home, Companions, Personality, Voice, Listening, Memory, Plugins, Models,
  Screen and privacy, General, and **System Check** (is Perch running, and does everything it needs work,
  with a fix for each problem). One window at a time; a second launch brings the first to the front, and
  Save says exactly which settings need a restart.
- **Model picker:** a card for every language and speech model — size, what it adds, whether it fits this
  PC, how fast it is — with explicit Download, Use this and Remove. Matching cards in the first-run
  wizard.
- **Cards instead of dialogs:** setting a reminder is one field with time chips and a live preview; tasks
  and to-dos use the same card, in the companion's colour, with a tail pointing at it.

**Set-up and keeping Perch light**
- **One-click installer** (`Perch-Setup.exe`): per user, no administrator, no Python, a Start menu entry, a
  choice to start with Windows, and a first-run wizard that asks your name, your PC, how long the model
  should stay loaded, which models, your microphone, how Perch listens, the dictation key, and which
  companion and voice you want. Nothing is written until Finish, and a setting left at its default isn't
  written at all.
- Everything Perch downloads is pinned to a version and checked against its SHA-256: the model runtime, the
  language model, Whisper, Kokoro and the wake word.
- **Tiers and the speed test:** Perch measures this PC after the first downloads and picks Lite, Standard or
  Plus (`python -m red bench`), and shows the tier with the reason.
- **Light on the PC:** one model call that talks or picks a tool with the conversation kept in the model's
  cached prompt, a text-only entry for chat, the model unloaded after a while without a command (15
  minutes with a graphics card, 5 without; your choice), the GPU given back before a game or a full screen
  takes it, and the model loading again before you finish saying "Hey Milo". `python -m red footprint`
  shows what Perch is using.
- **Everyday commands skip the model entirely:** windows, volume, timers and reminders with a length or a
  time are done about a second after you stop talking.
- `python -m red setup`, `doctor` (checks everything and says how to fix it), `startup on|off`,
  `background` and `stop`, `voice-setup`, `wake-test` (with `--record`, `--replay` and `--learn`).
- **Nightly self-test** (`python -m red nightly on`): runs the unit and replay tests, the score and the
  simulator from `origin/main` at 03:00 after 10 idle minutes, and writes a report.

**Safety and privacy**
- Everything that thinks runs on your PC; Perch never calls a cloud model and needs no account.
- Shutdown, restart, sleep, emptying the Recycle Bin, sending a mail or a message, deleting a calendar
  event, forgetting a memory and handing a task to a coding agent all ask first, read the action back,
  and go ahead only on a clear yes. A no-word, an unclear answer or 30 seconds of silence cancels.
- Model text never reaches a shell: one schema-checked tool call, argument lists, fixed URL schemes, keys
  only from fixed combinations, and typing into a terminal read back first.
- Only Windows' standard folders and what is listed in `allowlist.toml` can be opened. Finding a file only
  reads.
- The screen is read only when you ask; the screenshot is deleted at once, and password managers, banking
  pages and password fields are never read.
- Web answers use Perch's own SearXNG on your PC. Only the words of the question go to the search engines,
  and `RED_WEB_SEARCH=off` restricts Perch to Wikipedia.
- Secrets are encrypted for your Windows user (DPAPI) and never committed.

### Changed

- Replies fit what was said: a request is done rather than discussed, no persona example is ever spoken, a
  claim about what you said is never invented, and a short remark gets one or two sentences.
- Twice the speed of an answer after a pause: the model's first sentence no longer waits for the whole
  reply, and the speech models load while the model runtime starts.
- One much smaller prompt cache and one OpenBLAS thread: Perch commits about 4.6 GB instead of 9.0 GB on the
  machine it was measured on.
- Mail, calendar and the web answers use Python's standard library and nothing extra: the installer
  ships everything Perch needs to sign in to Google.
- Logs rotate at 10 MB and five files are kept.

### Known issues

- **The installer is unsigned.** Windows SmartScreen says "unknown publisher" (More info → Run anyway), and
  Windows 11 Smart App Control blocks unsigned installers outright until the free code signing is
  approved. Turning Smart App Control off can't be undone, so the README says to wait for the signed build.
- The rest of the open list is the 1.1 backlog, kept as `docs/backlog-1.1.md`: code
  signing, winget, Chocolatey, Scoop, itch.io, the website, the MCP client, more animations and the persona
  rewrite. Nothing in it is promised for a date.
- When a shutdown or restart time comes, Windows closes open apps without asking. Save your work first.
