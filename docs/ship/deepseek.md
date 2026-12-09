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
