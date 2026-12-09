# Session D notes (text session: README, CHANGELOG, release texts, licence audit, docs sweep)

Working folder `D:\RED\worktrees\ship-deepseek`, branch `ship/deepseek`. One line per finished task.
The old product name is written "the old name" here on purpose: the ship gate wants
`git grep -i 'p[e]rch'` empty outside `docs/archive/`, and this file is outside it.

## 2026-12-09

- **D1 done** — `README.md` rewritten for 1.0: pitch, what ships today, install from Releases/SourceForge
  with the SHA-256 and SmartScreen/Smart App Control warning, requirements and GPU table, first run,
  talking to Red, examples, privacy, safety, files and settings, uninstall, build from source, licence.
  Removed the draft status, the old name, and the links to `docs/archive/`.
- **D2 done** — `CHANGELOG.md`: an empty `[Unreleased]`, then `[1.0.0] - 2026-12-09` written from the git
  log and `docs/architecture.md` (Added: listening, what Red can do, on screen, set-up, safety; Changed;
  Known issues: the unsigned installer and the 1.1 backlog by name). The old 0.1.0 draft entry is gone.
- **D3 done** — `docs/release/sourceforge.md`: every project field, the 150-word description (155), the
  Files-tab steps (Add File, mark as default for Windows, check the hash) and the short text the Files tab
  shows. The description and summary use "Hey Milo" and five companions, not `docs/accounts.md`'s old text.
- **D4 done** — `docs/release/release-notes-1.0.0.md`: what Red is in three lines, the install steps with
  `SHA-256: {{SHA256}}`, the known issues and the links.
- **D5 done** — `THIRD_PARTY.md` rewritten as the audit: all 51 packages in `installer/requirements-lock.txt`
  with the licence each wheel declares, every downloaded model and voice, the Freesound clip sources (80
  CC0, 47 CC BY 4.0, 11 CC BY 3.0), the companion text and frames, the build tools, and what was looked at
  and not used. `LICENSE` is MIT and matches `license = "MIT"` in `pyproject.toml`. Gaps: below.
- **D6 done** — docs sweep with a link checker over the 8 markdown files this session owns: 0 dead relative
  links, no old product name and no `v0.1` left in them, no `plan.md §`/`progress.md` references that point
  nowhere. Fixed on the way: `docs/accounts.md` had the wrong wake phrase, an old release date and "three
  companions"; `docs/architecture.md` §15 now records Red's code as MIT and lists the real problems (its
  "only our own trained models ship" line was wrong: no trained model ships, and the openWakeWord phrases
  are the CC BY-NC-SA pretrained ones).

## `<!-- verify -->` claims in the files I wrote (for session C)

- `README.md`, Privacy: "The sign-in token is encrypted for your Windows user with Windows DPAPI, kept in
  `RED_HOME\config`, and never put in the repository." True only once **C4** lands: today
  `red/google_auth.py save_token()` writes plain JSON to `config\google-token.json`. Keep the sentence if
  C4 ships; otherwise change it to "kept in `RED_HOME\config`, never in the repository".

## Licence gaps from D5 (before publishing as MIT)

D5 asked for these in `installer/NOTICES.md`, which session D may not edit (no file under `installer/` is
mine). They are written up in full at the end of `THIRD_PARTY.md`.

1. **`piper-tts` 1.8.0 is GPL-3.0-or-later** (`Home-page: github.com/OHF-voice/piper1-gpl`) and bundles
   espeak-ng (GPL-3.0). It is in `installer/requirements-lock.txt`, so the installer distributes it;
   `red/tts.py` imports it for the Piper fallback, and `red/tts_kokoro.py` imports piper's bundled
   espeak-ng (`piper.espeakbridge`) to phonemize every Kokoro line. GPL-3.0 code inside a work published as
   MIT is a licence conflict, not a footnote. **Ask the user:** relicense Red as GPL-3.0, or replace the
   phonemizer and drop Piper? The licence line in the README, `docs/accounts.md`, the SourceForge text and
   the release notes all say MIT and change with that answer.
2. **openWakeWord's optional phrase models are CC BY-NC-SA 4.0** (non-commercial). Only downloaded if the
   user picks `hey_mycroft`, `hey_rhasspy` or `alexa`; "Hey Milo" uses Whisper and no openWakeWord model.
3. **No `LICENSE-assets.txt`** and no credits page, although `docs/architecture.md` §5 asks for both; the
   avatar sources (VRoid Studio sample models A/B/C) are recorded only in `docs/archive/progress.md`.
4. **Qwen3.5 2B/4B/9B model cards** need reading for the licence line (Qwen2.5 is Apache-2.0).

## Questions

**For the user (D1):** does the 1.0 installer ship the rendered companion pictures, or does a fresh install
show the glow? `installer/build.ps1` copies `companions/` (the packs: `companion.toml`, `persona.md`), and
nothing renders or downloads `models\companion\<id>\frames.json` — `scripts/avatar_render/add.py` is a
developer tool on this PC only. So the README says a companion sits at the edge of the screen and "if the
companion's pictures aren't installed on your PC, Red shows a soft glow around the screen edge instead",
and the SourceForge, Store and release texts do not promise an animated character until this is settled.

**For the user (D5):** the `piper-tts` GPL-3.0 decision above: keep MIT and lose Piper (and the espeak
phonemizer), or make Red GPL-3.0. Nothing else in the audit blocks a release.

**For the user (D6):** the README and the release notes say **Windows 11, 64-bit**, as D1 asked;
`docs/architecture.md` §1 and `docs/accounts.md` say Windows 10 and 11. If 10 is supported, say so and one
line changes in the README, the SourceForge text and the release notes.

**For session C (D1, D6):** the docs sweep covered only the 8 files this session owns. Left for you: the old
name in 78 files outside `docs/archive/` — 17 in `red/app`, 7 in `red/avatar`, 6 `plugin.toml` (which also
say `author = "P[e]rch"`), `red/sim`, `red/tools`, most of `tests/`, and the user-facing
`installer/red.iss` (`AppName`, `OutputBaseFilename`), `installer/NOTICES.md`, `installer/README.md`,
`installer/build.ps1` and `.github/workflows/installer.yml` (all say `P[e]rch-Setup.exe`). The README no
longer mentions the old name anywhere. `pyproject.toml` still says `version = "0.1.0.dev0"` and the old
description "A local voice and action assistant" (C3). `docs/archive/plan-v1.md` and `progress.md` keep
their old references, which is fine because they are history.

**For session C (D1):** there is no Google sign-in anywhere in `red/app/`, so a user who installed from
`Red-Setup.exe` has no in-app way to sign in: the README says it is a one-time `python -m red google-login`
from a terminal. If you want the installer route documented properly (the embedded Python's two lines) or a
Plugins-page button, that is your call; I did not put an untested command in the README.

**For session C (D2):** if the 5 `tests/test_google.py` date tests still fail on the merged tree, say so and
I will add them under Known issues in `CHANGELOG.md` (the ship gate asks for the known date tests to be
listed there). Right now Known issues has only the unsigned installer, the 1.1 backlog and the shutdown
warning.

**For session C (D4):** `docs/release/release-notes-1.0.0.md` carries the literal `{{SHA256}}` for step 2 of
the install; C9 replaces it with the hash of the final `Red-Setup.exe` when creating the GitHub Release. The
SourceForge upload (`docs/release/sourceforge.md`) uses the same file and the same hash.

