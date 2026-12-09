# Session C progress

- 2026-12-09 C1 done: the 5 test_google failures were a timezone bug (calendar events were converted to the PC zone, not the zone of "now"), not a date problem. Fixed in red/tools/calendar.py; test_google 37/37, full suite green.

## Questions

(none yet)
- 2026-12-09 C2 done: the old product name replaced by Red in red/, tests/, installer/, .github/ (76 files; Red-Setup.exe, AppName=Red). The avatar method perch()/perch_size became settle()/settle_size so `git grep -i perch` is empty outside docs/archive. Still saying Perch, owned by D: README.md (57 lines), plan.md (nobody edits; its mentions are the task text). Full suite: 3402 passed, 209 skipped.
- 2026-12-09 C3 done: version 1.0.0 in pyproject.toml and red/__init__.py; installer/build.ps1 reads it from red/__init__.py and passes /DAppVersion; new test keeps them in step.
- 2026-12-09 C4 done: the Google token is saved with DPAPI (red/secrets.py) in config\secrets\google-token.bin; an old plain google-token.json is read once, re-saved encrypted and deleted; logout removes both. Three new/changed tests. Suite: 3405 passed. Note for D: README says the token is in config\google-token.json; it is now config\secrets\google-token.bin, encrypted.
- 2026-12-09 C5: workflow now also runs on pushes to ship/**. Note: it only fires when installer/**, requirements*.txt or the workflow file changed, so for the final commit start it by hand (Actions, Run workflow, branch ship/claude or main).
- 2026-12-09 C6 done: scripts/check_downloads.py (HEAD only): 67 urls answer (first-run models, llama.cpp, Ollama, SearXNG, installer pins, 5 Ollama tags); promised sizes match the real ones within 20% (4B 3.4 vs 3.32 GB, 9B 6.6 vs 6.55, 3B 2.1 vs 1.93, small.en 0.5 vs 0.48, large-v3-turbo 1.6 vs 1.62). red doctor: 0 problems. Quick sim (regress, 8 conversations): 8/8 passed, first word median 0.53 s. scripts/import_all.py: 169 modules import, 0 fail.
- 2026-12-09 C5 status: ship/claude is pushed, but the repo is private and gh is not logged in here, so I cannot read the install-test run. User: run gh auth login, or look at the Actions tab.
- 2026-12-09 C7 done (scripts/scan_history.py, 606 commits, every branch): no tokens, keys, BEGIN blocks, secret-named files or password literals found; the one "-----BEGIN" is the C7 task text in plan.md. The only author is the GitHub noreply address.
  FINDING FOR THE USER: 52 old commits on main carry a "Co-Authored-By: Claude" trailer (about 10 more mention Claude or DeepSeek in the body). Going public publishes them. Removing them needs a history rewrite and force-push, which my rules forbid, so I have not touched it. Decide: ship with them, or rewrite main yourself first.
- 2026-12-09 C8 done: ship/deepseek (7 commits, D1-D6) merged into ship/claude with --no-ff. The one verify claim (README: token encrypted with DPAPI) is true since C4 and its marker is removed. Full suite on the merged tree: 3405 passed, 209 skipped, 0 failed (so CHANGELOG needs NO known-date-tests entry: the five were a timezone bug and are fixed).
  Not done on purpose: main is not fast-forwarded or pushed (my rules say never push main). `git grep -i` for the old name is clean except plan.md, which nobody edits today (its mentions are task text and go when plan.md is replaced by the backlog).
