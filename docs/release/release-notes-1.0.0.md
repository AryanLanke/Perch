# Perch 1.0.0

**Perch is a local companion for Windows.** Say **"Hey Milo"** or press **Ctrl+Alt+R**, and it opens apps and
folders, finds files, writes and fixes code, sets reminders, plays music, drafts mail and remembers you.

**Everything that thinks runs on your PC.** Speech recognition, the voice and the language model are local:
no cloud model, no account, no subscription.

**It asks before anything it can't undo,** closes windows instead of killing them, and only opens what you
allow.

## Install

1. Download **`Perch-Setup.exe`** below (Windows 11, 64-bit).
2. Check it against the hash in this release:

   ```powershell
   Get-FileHash .\Perch-Setup.exe -Algorithm SHA256
   ```

   `SHA-256: {{SHA256}}`
3. Run it. It installs for you alone — no administrator, no Python — into `%LOCALAPPDATA%\Red`, and offers
   to start Perch when you sign in.
4. **Windows will warn you.** The installer isn't code-signed yet:
   - **SmartScreen:** **More info** → **Run anyway**.
   - **Windows 11 Smart App Control** blocks unsigned installers outright, and turning it off is a one-way
     change Windows can't undo. If Smart App Control is on, don't switch it off — wait for the signed build.

The first run asks a few questions (your name, your PC, which models, your microphone, which companion) and
then downloads the models: 3.5 to 6 GB, each checked against its published SHA-256. You need Windows 11,
8 GB of RAM, a microphone for voice commands and about 8 GB of free disk space; an NVIDIA GPU with 4 GB or
more makes it much quicker, and a PC without one still works.

## What's new

The first release: five companions with their own voices and personalities, wake by name, conversation mode,
dictation into any app, timers and reminders, a to-do list and a memory of you, mail and calendar if you sign
in to Google, code writing and fixing, screen reading on demand, window control, and a one-click installer
with a first-run wizard that picks the model for your PC.

The full list is in [CHANGELOG.md](https://github.com/AryanLanke/Perch/blob/main/CHANGELOG.md).

## Known issues

- **The installer is unsigned** until the code-signing application is approved: SmartScreen warns, and
  Smart App Control blocks it. See step 4.
- When a scheduled shutdown or restart time comes, Windows closes your open apps without asking. Save your
  work first.
- Signing, winget, Chocolatey, Scoop, a website and more animations are in the 1.1 backlog, with no promised
  date.

## Links

- Source and issues: https://github.com/AryanLanke/Perch
- The same file on SourceForge: https://sourceforge.net/projects/perch-companion/files/
- Licence: GPL-3.0-or-later
