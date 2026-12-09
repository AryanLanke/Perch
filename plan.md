# plan.md: ship Red 1.0.0 today (2026-12-09)

**Goal for today:** tag `v1.0.0` on GitHub with `Red-Setup.exe` and its SHA-256, and put the same file on SourceForge as the default Windows download. Then change things in 1.1.
**Rule for today:** ship what is on `main` after the gate below. No new features, no refactors. The old open list (about 40 parts) is untouched in [docs/archive/open-parts-2026-12-09.md](docs/archive/open-parts-2026-12-09.md); it is the 1.1 backlog. Do not read `docs/archive/plan-v1.md` whole (158 KB): grep it for a part id.

## The two sessions (they run at the same time)

| | Session C | Session D |
|---|---|---|
| Model | Claude Opus 5.5 or Sonnet 5.5, in Claude Code | DeepSeek V4.1 Flash, in another IDE or harness |
| Works in | `D:\RED\red` (the main checkout) | `D:\RED\worktrees\ship-deepseek` (its own checkout of the same repo) |
| Branch | `ship/claude` | `ship/deepseek` |
| Does | code, tests, version, installer, CI, release checks, the merge | text only: README, CHANGELOG, release and SourceForge texts, licence audit, docs sweep |
| Never touches | the files D owns | the files C owns |

**Files C owns:** `red/`, `tests/`, `installer/`, `.github/`, `scripts/`, `companions/`, `sounds/`, `training/`, `pyproject.toml`, `requirements*.txt`, `AGENTS.md`.
**Files D owns:** `README.md`, `CHANGELOG.md`, `THIRD_PARTY.md`, `docs/` except `docs/archive/`, and new files under `docs/release/`.
Nobody edits `plan.md` today (two editors would conflict). Each session records its progress in its own notes file: C in `docs/ship/claude.md`, D in `docs/ship/deepseek.md`, one dated line per finished task, and any question for the user or the other session under a `Questions` heading. Need something in a file you don't own? Write it in your notes file; the owner reads both files before the merge.

**Git rules (both):** commit after every working task, `type(scope): what`, message in a file, `git commit -F <file>`. Push only your own branch (`git push -u origin ship/<name>`); never push to `main` and never force-push anything. **No commit message or file may mention an AI tool or model** (no `Co-authored-by`, no "Generated with"). Check `git log -5 --format=%B` before you stop.
**Merge (session C, at the end):** `git merge --no-ff ship/deepseek` into `ship/claude`, run the tests, then fast-forward `main` to it and push `main`. Deadline for D: everything committed by 3 hours after you start. C merges what is there then.

**Facts D must use (from `AGENTS.md`):** the product is **Red** (not "Perch"); the wake phrase is **"Hey Milo"**; the hotkey is Ctrl+Alt+R; Red never calls a cloud model; Windows only. Everything else about what Red does comes from [docs/architecture.md](docs/architecture.md) and the code. If a sentence in the README can't be checked there, put `<!-- verify -->` after it and list it in `docs/ship/deepseek.md` so C can check it.

## Session C tasks (in order)
- [ ] **C1** `git switch -c ship/claude`. Run the full suite (command at the end). Baseline: only the 5 `tests/test_google.py` date failures. Make them pass (use a fixed "today" in the test) if that takes under 30 minutes; if not, leave them and tell D to list them under Known issues.
- [ ] **C2** Rename Perch to Red everywhere in `red/`, `installer/` and `.github/` (about 318 lines): `AppName`, `OutputBaseFilename=Red-Setup`, `build.ps1`, `sandbox_test.ps1`, the workflow, docstrings, window titles. `git grep -i perch` must find nothing outside `docs/archive/`. Fix any test that checked the old name.
- [ ] **C3** Version `1.0.0` in `pyproject.toml` and `red/__init__.py`; make `installer/build.ps1` read the version from `red/__init__.py` and pass it as `/DAppVersion`.
- [ ] **C4** Wire `red/secrets.py` (DPAPI) into where the Google token is saved and loaded; an existing plain-JSON token is read once and re-saved encrypted. With a test. The README promises encrypted tokens, so this must be true at release.
- [ ] **C5** Add `ship/**` to the workflow's `push: branches`. Push `ship/claude`. That starts the clean-Windows install test (about 40 minutes); read the result in the Actions tab or with `gh run watch`.
- [ ] **C6** Check that every model download URL in the first-run wizard answers and that the size matches its pin (HEAD requests only, nothing downloaded). Run `python -m red doctor`, the quick sim from `AGENTS.md`, and import every module under `red/`.
- [ ] **C7** Before the repo goes public, scan the whole git history for tokens and private keys (Google, GitHub, Kaggle, `-----BEGIN`, `refresh_token`). Report hits to the user; do not publish on a hit.
- [ ] **C8** Review D's branch: check every `<!-- verify -->` claim against the code, then merge (see Git rules). Run the full suite on the merged tree.
- [ ] **C9** Build the final installer from the merged `main` with `installer\build.ps1` (heavy: take the lock, `python scripts\heavy.py run installer-build "final build" -- <command>`). Check it is under 200 MB and write `Red-Setup.exe.sha256`. Push; the install test must be green on this exact commit.
- [ ] **C10** After the user says **go**: `git tag -a v1.0.0`, push the tag, create the GitHub Release from `docs/release/release-notes-1.0.0.md` with the exe and the `.sha256` file attached, and help the user upload the same exe to SourceForge.

## Session D tasks (in order; read-only on code, no installer, nothing heavy)
Start with: `git worktree` already exists; run `git switch ship/deepseek`. Read `AGENTS.md` (the rules), this file, `docs/architecture.md` (headings first, then only what you need) and `docs/accounts.md`. Do not read anything in `docs/archive/` whole.
- [ ] **D1** Rewrite `README.md` for 1.0, for a person who has never heard of Red: a 30-second pitch; what it does (only what ships today); install (download `Red-Setup.exe` from GitHub Releases or SourceForge, check the SHA-256 with `Get-FileHash`, SmartScreen "More info, Run anyway", and the plain warning that Windows 11 Smart App Control blocks unsigned installers and can't be switched back on once it is off, so people with it on should wait for the signed build); requirements (Windows 11, free disk space, microphone, the GPU table already in the README); first run (the wizard downloads the models); privacy (nothing leaves the PC except what the user signs in to: Google, optional); safety (what always asks first); uninstall; build from source; licence. Remove "v0.1 in progress", "Perch" and links to developer planning.
- [ ] **D2** `CHANGELOG.md`: a `[1.0.0] - 2026-12-09` entry written from `git log` and `docs/architecture.md`: Added, Changed, Known issues (unsigned installer; the open items that are 1.1: link to the backlog file by name, not as a promise). Keep a new empty `[Unreleased]` above it.
- [ ] **D3** `docs/release/sourceforge.md`: every field value for the SourceForge project, taken from section 2 of `docs/accounts.md` (project name, slug `red-companion`, summary, the 150-word description, licence MIT, categories); the **Website** field is the GitHub repo URL for today (no site exists yet); exactly where the file goes (Files, Add File, `Red-Setup.exe`, mark as default for Windows); and the short README text SourceForge shows on the Files tab.
- [ ] **D4** `docs/release/release-notes-1.0.0.md`: the GitHub Release text: what Red is in three lines, install steps, `SHA-256: {{SHA256}}` (C9 fills it in), known issues.
- [ ] **D5** Licence audit: every package in `installer/requirements-lock.txt` and every bundled sound, voice, model and companion asset has an entry with its licence in `THIRD_PARTY.md` or `installer/NOTICES.md`. Fix `THIRD_PARTY.md`; list gaps in `installer/NOTICES.md` under Questions for C. Check that `LICENSE` is MIT like `pyproject.toml`.
- [ ] **D6** Docs sweep: in the files you own, no `Perch`, no `v0.1`, no dead relative links (`[text](path)` pointing at a missing file), no `plan.md §` or `progress.md` references that now point nowhere. List problems in files you don't own under Questions.

## What the user does today
| When | What |
|---|---|
| Now | Say whether the GitHub repo is public. It must be for Releases and for SourceForge to be useful. C7 re-checks the history first, because making it public also publishes it. |
| Now | Run `gh auth login` so session C can watch the install test and create the release (or do both by hand on github.com: Actions, Run workflow; Releases, Draft). |
| While C and D work | Create the SourceForge account and project (10 minutes; email confirmation; the fields are in `docs/release/sourceforge.md` once D3 is done). The slug `red-companion` may be taken. |
| When C9 is green | 10-minute desktop check of the dev install (not the installer: Smart App Control on this PC blocks an unsigned exe, and turning it off can't be undone): right-click menu opens every time, Settings from the menu, "Hey Milo" and one spoken command, `web_search` doesn't steal focus. |
| Last | Say **go**. Tagging, publishing the release and uploading to SourceForge are outward-facing; they wait for that word. |

## Ship gate (all true, or it doesn't ship)
1. Full suite green on the merged commit (or only the known date tests, listed in the CHANGELOG).
2. The GitHub Actions install test is green on the commit that gets tagged.
3. The installer is under 200 MB and its SHA-256 matches in the release notes, on GitHub and on SourceForge.
4. `git grep -i perch` is empty outside `docs/archive/`; the README says what the code does; the token is encrypted.
5. The history scan (C7) found nothing, or the user has seen what it found.
6. The user's desktop check passed and the user said go.
If a gate fails and the fix takes more than an hour: remove or disable what fails, say so under Known issues, and ship.

## Not today (1.1)
Code signing (SignPath), winget, Chocolatey, Scoop, itch.io, the website, every open part in the backlog file, the MCP client, new animations, the 15 hand frames, the persona rewrite. After shipping: `git mv docs/archive/open-parts-2026-12-09.md plan.md`, tick what shipped, and start 1.1.

## Rules for every session
- Never edit `D:\RED\config\.env`, start a second Ollama, or delete the user's files, memory, recordings or models.
- Nothing goes on drive C: downloads, caches and models live under `D:\RED`.
- Never commit secrets, voice recordings, memory or the wake corpus.
- No Bash heredocs for code (they mangle backslashes): write scripts to a file and run the file.
- Tests never play sound, use the microphone, open windows or hook keys.
- Never weaken a safety rule (confirmations, allowlists, never running model-written text) to make a test pass.
- No asset without a recorded licence (CC0, CC-BY with credit, Pixabay, Apache or MIT).
- One heavy job at a time (real model, renders, installer build, training): `python scripts\heavy.py status` says who holds the lock. Session D runs nothing heavy.
- Don't read whole big files or logs: grep or read a line range.
- Full suite:
  ```
  $env:RED_HOME="D:\RED"; $env:QT_QPA_PLATFORM="offscreen"; $env:QT_QPA_FONTDIR="C:\Windows\Fonts"
  D:\RED\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider --basetemp=D:\RED\cache\pytest-tmp
  ```
