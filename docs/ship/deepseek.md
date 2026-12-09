# Session D notes (text session: README, CHANGELOG, release texts, licence audit, docs sweep)

Working folder `D:\RED\worktrees\ship-deepseek`, branch `ship/deepseek`. One line per finished task.

## 2026-12-09

- **D1 done** — `README.md` rewritten for 1.0: pitch, what ships today, install from Releases/SourceForge
  with the SHA-256 and SmartScreen/Smart App Control warning, requirements and GPU table, first run, talking
  to Red, examples, privacy, safety, files and settings, uninstall, build from source, licence. Removed
  "v0.1 in progress", every "Perch", and the links to `docs/archive/`.
- **D2 done** — `CHANGELOG.md`: empty `[Unreleased]`, then `[1.0.0] - 2026-12-09` written from the git
  log and `docs/architecture.md` (Added: listening, what Red can do, on screen, set-up, safety; Changed;
  Known issues: the unsigned installer and the 1.1 backlog by name). The old 0.1.0 draft entry is gone.
- **D3 done** — `docs/release/sourceforge.md`: every project field, the 150-word description, the
  Files-tab steps (Add File, default download for Windows, the hash check) and the short text the Files
  tab shows. The description and summary use "Hey Milo" and five companions, not `docs/accounts.md`'s
  "Hey Red" and three.
- **D4 done** — `docs/release/release-notes-1.0.0.md`: three lines on what Red is, the install steps with
  the hash line `SHA-256: {{SHA256}}` for C9 to fill, the known issues and the links.
- **D5 done** — `THIRD_PARTY.md` rewritten as the audit: all 51 packages in
  `installer/requirements-lock.txt` with the licence each wheel declares, every downloaded model and
  voice, the Freesound clip sources (80 CC0, 47 CC BY 4.0, 11 CC BY 3.0), the companion text and
  frames, the build tools, and what was looked at and not used. `LICENSE` is MIT and matches
  `license = "MIT"` in `pyproject.toml`. The gaps are listed in the same file and below.

### `<!-- verify -->` claims in the files I wrote (for session C)

- `README.md`, Privacy: "The sign-in token is encrypted for your Windows user with Windows DPAPI, kept in
  `RED_HOME\config`, and never put in the repository." True only once **C4** lands: today
  `red/google_auth.py save_token()` writes plain JSON to `config\google-token.json`. Keep the sentence if
  C4 ships; otherwise change it to "kept in `RED_HOME\config`, never in the repository".

## Questions

**For the user (D1):** does the 1.0 installer ship the rendered companion pictures, or does a fresh install
show the glow? `installer/build.ps1` copies `companions/` (the packs: `companion.toml`, `persona.md`), and
nothing renders or downloads `models\companion\<id>\frames.json` — `scripts/avatar_render/add.py` is a
developer tool on this PC only. So the README says a companion sits at the edge of the screen and "if the
companion's pictures aren't installed on your PC, Red shows a soft glow around the screen edge instead",
and the SourceForge/Store texts do not promise an animated character until this is settled.

**For session C (D1):** `red/plugins/*/plugin.toml` still say `author = "Perch"` (C2 scope). The README no
longer mentions Perch anywhere.

**For session C (D2):** if the 5 `tests/test_google.py` date tests still fail on the merged tree, say so and
I will add them under Known issues in `CHANGELOG.md` (the ship gate asks for the known date tests to be listed
there). Right now Known issues has only the unsigned installer, the 1.1 backlog and the shutdown warning.

**For session C (D4):** `docs/release/release-notes-1.0.0.md` carries the literal `{{SHA256}}` for step 2 of
the install; C9 replaces it with the hash of the final `Red-Setup.exe` when creating the GitHub Release.
The SourceForge upload (`docs/release/sourceforge.md`) uses the same file and the same hash.

### Licence gaps from D5 (blockers for publishing under MIT)

D5 asked for these in `installer/NOTICES.md`, which this session may not edit (session D owns no file
under `installer/`). They are written up in full at the end of `THIRD_PARTY.md`; session C should copy
them into `installer/NOTICES.md` and tell the user.

1. **`piper-tts` 1.8.0 is GPL-3.0-or-later** (`Home-page: github.com/OHF-voice/piper1-gpl`) and bundles
   espeak-ng (GPL-3.0). It is in `installer/requirements-lock.txt`, so the installer distributes it;
   `red/tts.py` imports it for the Piper fallback and `red/tts_kokoro.py` imports piper's bundled
   espeak-ng (`piper.espeakbridge`) to phonemize every Kokoro line. That is GPL-3.0 code inside a work
   published as MIT. **Ask the user:** relicense Red as GPL-3.0, or replace the phonemizer and drop
   Piper? Do not publish as MIT before this is decided.
2. **openWakeWord's optional phrase models are CC BY-NC-SA 4.0.** Only downloaded if the user picks
   `hey_mycroft`, `hey_rhasspy` or `alexa`; "Hey Milo" uses Whisper and no openWakeWord model. Say so in
   the README/About page, or remove the option for 1.0.
3. **No `LICENSE-assets.txt`** and no credits page, although `docs/architecture.md` §5 asks for both. The
   avatar sources (VRoid Studio sample models A/B/C) are recorded only in `docs/archive/progress.md`.
4. **Qwen3.5 2B/4B/9B model cards** need reading for the licence line (Qwen2.5 is Apache-2.0).
