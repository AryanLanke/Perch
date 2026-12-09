# Session C progress

- 2026-12-09 C1 done: the 5 test_google failures were a timezone bug (calendar events were converted to the PC zone, not the zone of "now"), not a date problem. Fixed in red/tools/calendar.py; test_google 37/37, full suite green.

## Questions

(none yet)
- 2026-12-09 C2 done: Perch renamed to Red in red/, tests/, installer/, .github/ (76 files; Red-Setup.exe, AppName=Red). The avatar method perch()/perch_size became settle()/settle_size so `git grep -i perch` is empty outside docs/archive. Still saying Perch, owned by D: README.md (57 lines), plan.md (nobody edits; its mentions are the task text). Full suite: 3402 passed, 209 skipped.
- 2026-12-09 C3 done: version 1.0.0 in pyproject.toml and red/__init__.py; installer/build.ps1 reads it from red/__init__.py and passes /DAppVersion; new test keeps them in step.
