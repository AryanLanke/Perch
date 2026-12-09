# SourceForge: every field, ready to paste (Perch 1.0.0)

The project is created at https://sourceforge.net/user/registration, then **Create a Project**. Copy the
values below field by field. The slug `perch-companion` may already be taken; if it is, keep the name "Perch:
desktop companion" and change only the slug, and change the download link in `README.md` and
`docs/release/release-notes-1.0.0.md` to match.

Everything here was checked against `README.md` and `docs/architecture.md`. The wake phrase is **"Hey
Milo"** and the product is **Perch** (the older account texts in `docs/accounts.md` say "Hey Red": use the
text below, not that one).

## Project fields

| Field | Value |
|---|---|
| Project name | `Perch: desktop companion` |
| URL / Unix name (slug) | `perch-companion` → https://sourceforge.net/projects/perch-companion/ |
| Summary (one line, ≤ 80 characters) | `A local AI companion for Windows that talks, remembers you and does the work.` |
| Description | the 150-word text below |
| Licence | `GNU General Public License version 3.0 or later (GPLv3+)` |
| Operating system | `Windows` |
| Programming language | `Python` |
| Intended audience | `End Users/Desktop` |
| User interface | `Win32 (MS Windows)` |
| Categories | `Desktop Environment; Speech; Assistive Technology` |
| Website | `https://github.com/AryanLanke/Perch` (there is no site yet; this is the project's home today) |
| Code | `External`: `https://github.com/AryanLanke/Perch` (do not create a second repository) |
| Project state | Public |

## Description (about 150 words)

> Perch is a companion that lives on the edge of your Windows screen. Say "Hey Milo", then ask for what you
> need: write or fix a piece of code, find a file, open an app, set a reminder, play a song, draft an email.
> Perch says plainly what it did and where the result is.
>
> Everything runs on your PC. Speech recognition (Whisper), the voice and the language model (Qwen, through
> Ollama) are local, and Perch never sends your voice or your screen to a cloud service. It remembers what you
> tell it in plain files you can read and delete.
>
> Five companions — Milo, Remy, Asha, Bruno and Winston — each with its own voice and personality. A
> dictation mode types what you say into any app.
>
> Free and open source (GPL-3.0-or-later). Works best with an NVIDIA GPU with 4 GB or more; runs on any 64-bit Windows PC
> with 8 GB of RAM.

## Uploading the file

The GitHub Release is the source of truth; SourceForge carries the same file and the same hash.

1. Sign in, open the project, and choose the **Files** tab.
2. Open the folder the download should sit in — the default `/` folder is enough for one file — and press
   **Add File**.
3. Upload `Perch-Setup.exe` (the file attached to the GitHub Release, under 200 MB) and `Perch-Setup.exe.sha256`
   next to it, so both sites publish the same hash.
4. Press **Save**, then open the file's row and tick **Default download for Windows** — the label reads
   something like "Mark as default download for this operating system". This is what puts a Download button
   on the project's front page.
5. Check the row says the right size, then compare the round-trip hash:
   `Get-FileHash .\Perch-Setup.exe -Algorithm SHA256` must equal the value in the release notes and on
   SourceForge.
6. Later releases: upload the new file the same way and untick the old one's default.

## The text SourceForge shows on the Files tab

Written on the project's **Files** tab description (and also fine as the project's short blurb):

> Windows 11 (64-bit). Download `Perch-Setup.exe`, check it against the SHA-256 in the release notes, and run
> it: it installs for you alone, no administrator and no Python. The first run downloads the models (3.5 to 6
> GB), each checked against its published hash.
>
> The installer is not code-signed yet: SmartScreen says "unknown publisher" (More info → Run anyway), and
> Windows 11 Smart App Control blocks it outright. Turning Smart App Control off can't be undone, so if it
> is on, wait for the signed build.
>
> Source, release notes and the same file: https://github.com/AryanLanke/Perch/releases — GPL-3.0-or-later licence.
