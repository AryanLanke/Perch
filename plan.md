# Perch: what is next

Perch 1.0.0 is released. The product is **Perch**, licensed GPL-3.0-or-later; the code package is still called `red`.
The wake phrase is "Hey Perch"; Perch never calls a cloud model; Windows only.

**The redirect (2026-12-10):** Perch is the only companion; Milo, Remy, Asha, Bruno and Winston are on the shelf
(`shelf/`) until a later version. Every feature stays. Perch's story is in (`persona.md`, `story.md`), and its
voice is Bella (`af_bella`), with Echo (`am_echo`) the one other choice in Settings (2026-12-11). Since 2026-12-11 Perch sits small and upright
at the notch (top centre), its eyes always out, calm, watching the cursor after a mouse visit; every other effect is on the shelf, to be made again from
scratch. Still to come from the owner: Perch's tastes and songs, and the drop-down effects. The store texts (`docs/accounts.md`, `docs/release/sourceforge.md`) still describe 1.0.0 and change with
the next release.

**Open work:** the 1.1 backlog, [docs/backlog-1.1.md](docs/backlog-1.1.md). Pick a part there, do one at a time.

**1.0.1 leftovers (small, need an installer rebuild):**
- `installer/red.iss` (`AppPublisherURL`) and `red/tools/fetching.py` (`USER_AGENT`) still use the old `AryanLanke/Red` address.
- `av` 18.1.0 is yanked upstream (double-free on odd audio channel layouts): move to 18.1.1 with new hashes and a retest.

**Before any release:** run the full tests (command in [AGENTS.md](AGENTS.md)), build the installer, and get the
clean-Windows install test green on the exact commit (the `installer` workflow). Tag and publish only when the owner says "go".

The old 10-day plan, the progress logs and the 1.0 ship notes are in git history (see AGENTS.md for how to read them).
