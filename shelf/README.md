# The shelf

Things Perch keeps but doesn't use for now. Nothing here is loaded, shipped by the installer or offered to
the user.

## Companions (since 2026-12-10)

`companions/` holds the five companions that shipped with 1.0.0: `red` (Milo, the old default), `remy`, `asha`,
`bruno` and `winston`. Perch is the only companion while the product is redirected; they come back in a later
version.

While a pack is here:
- `red/companions.py` skips it (`shelved()`), also the user's own edits of it in `RED_HOME\companions\<id>\`
  (those files are kept), refuses to switch to it, and turns a saved choice of it into Perch.
- Its wake names wait in `red/wakeword.py` `SHELVED_NAMES` and `SHELVED_MERGED`.
- Its rendered pictures (VRoid frames) are not in git: on the developer's PC they are in
  `RED_HOME\shelf\models\companion\<id>\`; `scripts/avatar_render/add.py` renders them again from a VRM.
- The tests for several companions still run with these packs put back (`with_shelf`, `tests/conftest.py`).

To bring one back: move its folder from `shelf/companions/` to `companions/`, add its names from
`SHELVED_NAMES` (and `SHELVED_MERGED`) to `NAMES` (and `_MERGED`) in `red/wakeword.py`, and move its pictures
from `RED_HOME\shelf\models\companion\<id>\` back to `RED_HOME\models\companion\<id>\`.
