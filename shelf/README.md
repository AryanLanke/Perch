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

## The old companion window and its effects (since 2026-12-11)

Perch sits small at the notch (top centre, under the camera) and only its eyes are alive. Everything else
the old companions did on screen starts again from scratch, so the code for it is here:

- `avatar/`: the old `red/avatar/window.py`, its mixins `win_place.py`, `win_talk.py`, `win_life.py`,
  `win_drag.py`, `win_menu.py`, `win_companion.py`, `win_paint.py`, and `tuning.py`, `geometry.py`, `idle.py`;
  `__init__.py` is a snapshot of `red/avatar/__init__.py` before the effects were taken out (marks over the
  head, the zip's mouth spots, hover looks, pickup and drop clips, placements and corners).
  Effects: speech bubbles, marks, the mic badge and button, the zip, hearts, sleep, hover looks, dragging,
  falling, waving, hop-walks, idle actions, tucking away, the six placements, switching companions, sounds.
- `tests/`: their tests (`test_avatar_window`, `_motion`, `_summon`, `_idle`, `_menu`) and the old
  `avatar_support.py`, `test_avatar_frames.py`, `test_sounds.py`, `test_tray.py` as they were.
  Not collected (`testpaths = ["tests"]`).
- `scripts/check_window.py`: drew the old window in every placement.

To bring the old window back, the modules go back to `red/avatar/`, the effect helpers from the snapshot back
into `red/avatar/__init__.py`, and the tests back to `tests/`; Perch's `body_*` frames (carried) need a BODY pose
table again in `scripts/perch_render/render.py` (git history has it, commit 0d1dd5f).
