"""Check the companion window with the real pictures, offscreen: size, cut pixels and switch time.

For every installed companion it draws the real window (red/avatar/window.py) in every placement and
while carried (at rest, at the top of the pickup stretch, and swung as far as it goes each way), then:

- size: the head-to-hips length on screen, edge against carried, per companion (B3: within 10%);
- cut: opaque pixels on a window border that isn't the screen's own edge (hands, feet, hair cut off);
- switch: how long switching to each other companion takes (B3: <= 1 s);
- come out (B4, real clock and timers): called while hidden, how long until it's on screen and all
  the way out, waving; and naming another companion, until that one is all the way out (<= 1 s).

It writes sheet.png (what was drawn, at the real on-screen size), report.json and report.md to
RED_HOME\\cache\\avatar-check\\<stamp>\\ and prints the summary. Nothing is shown, played or saved
anywhere else (a throwaway state file, sounds switched off).

    python scripts\\avatar_render\\check_window.py [--size medium] [--dpr 1.25]
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

CARRIED = ("rest", "pop", "swing-left", "swing-right")


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def _alpha(image):
    """The image's alpha channel as a numpy array (rows, columns)."""
    import numpy as np
    from PySide6.QtGui import QImage
    image = image.convertToFormat(QImage.Format.Format_RGBA8888)
    ptr = image.constBits()
    arr = np.frombuffer(ptr, np.uint8, count=image.sizeInBytes()).reshape(image.height(), image.bytesPerLine())
    return arr[:, : image.width() * 4].reshape(image.height(), image.width(), 4)[:, :, 3].copy()


def border_cuts(alpha, allowed: set[str]) -> dict[str, int]:
    """Opaque pixels touching each window border that isn't allowed to be cut."""
    edges = {"top": alpha[0], "bottom": alpha[-1], "left": alpha[:, 0], "right": alpha[:, -1]}
    return {k: int((v > 40).sum()) for k, v in edges.items() if k not in allowed and int((v > 40).sum())}


# Which window borders are the screen's own edge in each placement (cut there on purpose).
SCREEN_EDGES = {"edge": {"bottom"}, "left": {"bottom", "left"}, "right": {"bottom", "right"},
                "top": {"top"}, "top-left": {"top", "left"}, "top-right": {"top", "right"}}


def head_to_hips(w, frame: str) -> float:
    """The head-to-hips length of a frame as drawn, in logical pixels."""
    head, hips = w.mark_point(frame, "head"), w.mark_point(frame, "hips")
    return abs(hips.y() - head.y())


def check(models: Path, size: str, out: Path) -> dict:
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    from PySide6.QtWidgets import QApplication

    from red import sounds
    from red.avatar import SIDES, available_companions, companion_folder, load_sprites
    from red.avatar import window as win

    app = QApplication.instance() or QApplication(["check"])
    win.play_clip = lambda path: None
    sounds.play = lambda path: None
    companions = available_companions(models)
    report: dict = {"size": size, "companions": {}}
    tiles: list[tuple[str, QImage]] = []
    tmp = Path(tempfile.mkdtemp(prefix="avatar-check-"))
    for cid in companions:
        clock = Clock()
        sprites = load_sprites(companion_folder(models, cid))
        w = win._window_class()(sprites, size=size, models_dir=models, companion=cid,
                                state_file=tmp / cid / "cache" / "companion.json", clock=clock,
                                check_fullscreen=lambda: False)
        entry: dict = {"placements": {}, "carried": {}}
        for side in SIDES:
            if SIDES[side] not in w.set_size:
                continue
            w.place(side)
            clock.t += 5
            w.tick()
            image = w.grab().toImage()
            entry["placements"][side] = {
                "frame": w.frame_name, "window": [w.width(), w.height()],
                "head_to_hips": round(head_to_hips(w, w.frame_name), 1),
                "cut": border_cuts(_alpha(image), SCREEN_EDGES[side])}
            tiles.append((f"{cid} {side}", image))
            if side in ("edge", "top-left"):                       # the zip on the mouth
                w.zipped = True
                tiles.append((f"{cid} {side} zipped", w.grab().toImage()))
                w.zipped = False
        area = QGuiApplication.primaryScreen().availableGeometry()
        start = QPointF(area.center().x(), area.bottom() - 20)
        w.place("edge")
        for pose in CARRIED:
            clock.t += 5
            w.press(start)
            w.move(start + QPointF(0, -200))
            if pose == "pop":
                clock.t += 0.0                                      # the stretch is biggest at once
            else:
                clock.t += 1.0
            if pose.startswith("swing"):
                sign = 1 if pose == "swing-left" else -1           # moving right swings the body left
                for _ in range(40):
                    w.swing_speed = sign * 2500.0
                    w.grab()                                        # each paint moves the pendulum
            w.tick()
            image = w.grab().toImage()
            entry["carried"][pose] = {"frame": w.frame_name, "window": [w.width(), w.height()],
                                      "swing": round(w.swing, 1), "cut": border_cuts(_alpha(image), set())}
            tiles.append((f"{cid} carried {pose}", image))
            w.release(start + QPointF(0, -200))
            for _ in range(300):
                clock.t += 1 / 30
                w.tick()
                if not w.look.falling:
                    break
        edge = head_to_hips(w, "peek_idle")
        carried = head_to_hips(w, "body_drag_1")
        entry["edge_vs_carried"] = round(carried / edge, 3)
        # Switching: to each other companion and back, timed.
        times = []
        for other in companions:
            if other == cid:
                continue
            t0 = time.perf_counter()
            w.switch(other)
            w.tick()
            w.grab()
            times.append(time.perf_counter() - t0)
            t0 = time.perf_counter()
            w.switch(cid)
            w.tick()
            w.grab()
            times.append(time.perf_counter() - t0)
        entry["switch_seconds"] = {"median": round(statistics.median(times), 3), "max": round(max(times), 3)} \
            if times else None
        report["companions"][cid] = entry
        w.timer.stop()
        w.full_timer.stop()
        w.close()
        w.deleteLater()
    report["come_out"] = come_out_timing(models, size, out, tiles)
    _sheet(tiles, out / "sheet.png")
    app.processEvents()
    return report


def _run_until(app, done, limit: float = 3.0) -> float | None:
    """Spin Qt's event loop (its real timers) until done() is true; seconds taken, or None."""
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit:
        app.processEvents()
        if done():
            return time.monotonic() - t0
        time.sleep(0.002)
    return None


def come_out_timing(models: Path, size: str, out: Path, tiles: list) -> dict:
    """B4: called while hidden, and naming another companion, on the real clock and timers.

    `listening` arrives from another thread (as the voice loop sends it) to a hidden window; timed
    until it's on screen and until the slide-in is all the way out. Then another companion is named
    (the `companion` event) and timed until it's all the way out."""
    import threading

    from PySide6.QtWidgets import QApplication

    from red import sounds
    from red.avatar import available_companions, companion_folder, load_sprites
    from red.avatar import window as win

    app = QApplication.instance() or QApplication(["check"])
    win.play_clip = lambda path: None
    sounds.play = lambda path: None
    companions = list(available_companions(models))
    tmp = Path(tempfile.mkdtemp(prefix="avatar-come-out-"))
    result: dict = {}
    for i, cid in enumerate(companions):
        w = win._window_class()(load_sprites(companion_folder(models, cid)), size=size, models_dir=models,
                                companion=cid, state_file=tmp / cid / "cache" / "companion.json",
                                check_fullscreen=lambda: False)
        w.place("edge")
        w.show()
        _run_until(app, lambda: False, 0.3)                    # pictures warm, as after start-up
        w.hide()
        app.processEvents()
        t0 = time.monotonic()
        threading.Thread(target=w.state_changed.emit, args=("listening", "Listening...")).start()
        shown = _run_until(app, w.isVisible)
        frames = []
        for at in (0.05, 0.15, 0.25, 0.6):                    # what it looks like as it comes out
            _run_until(app, lambda: time.monotonic() - t0 >= at, 2.0)
            frames.append((f"{cid} out {at:.2f}s", w.grab().toImage()))
        out_at = w.out_at()
        entry = {"on_screen": round(shown, 3) if shown is not None else None,
                 "all_out": round(out_at - t0, 3) if out_at is not None else None,
                 "waved": w.shown.state == "greeting" or "wave" in w.frame_name}
        _run_until(app, lambda: time.monotonic() - t0 >= 2.0, 2.5)
        # Naming the next companion while this one is on screen.
        other = companions[(i + 1) % len(companions)] if len(companions) > 1 else None
        if other:
            t1 = time.monotonic()
            threading.Thread(target=w.companion_signal.emit, args=(other,)).start()
            done = _run_until(app, lambda: w.companion == other and w.handover is None)
            out_at = w.out_at()
            tiles.append((f"{cid}->{other} mid", w.grab().toImage()))
            entry["hand_over"] = {"to": other, "switched": round(done, 3) if done is not None else None,
                                  "all_out": round(out_at - t1, 3) if out_at is not None else None}
        tiles.extend(frames)
        result[cid] = entry
        w.timer.stop()
        w.full_timer.stop()
        w.close()
        w.deleteLater()
        app.processEvents()
    return result


def _sheet(tiles, path: Path) -> None:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter
    pad, label = 12, 18
    per_row = 10
    rows = [tiles[i:i + per_row] for i in range(0, len(tiles), per_row)]
    width = max(sum(img.width() + pad for _, img in row) for row in rows) + pad
    height = sum(max(img.height() for _, img in row) + label + pad for row in rows) + pad
    sheet = QImage(width, height, QImage.Format.Format_ARGB32)
    sheet.fill(QColor(236, 237, 241))
    p = QPainter(sheet)
    y = pad
    for row in rows:
        x = pad
        for name, img in row:
            p.setPen(QColor(200, 200, 210))
            p.drawRect(x - 1, y + label - 1, img.width() + 1, img.height() + 1)
            p.drawImage(QPointF(x, y + label), img)
            p.setPen(Qt.GlobalColor.black)
            p.drawText(QPointF(x, y + 13), name)
            x += img.width() + pad
        y += max(img.height() for _, img in row) + label + pad
    p.end()
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(str(path))


def summary(report: dict) -> list[str]:
    lines = [f"Companion window check, size {report['size']}"]
    for cid, e in report["companions"].items():
        cuts = {k: v["cut"] for k, v in {**e["placements"], **{f"carried {p}": c for p, c in
                                                             e["carried"].items()}}.items() if v["cut"]}
        sw = e["switch_seconds"]
        lines.append(f"- {cid}: carried/edge size {e['edge_vs_carried']:.2f}; "
                     f"switch median {sw['median']:.2f} s, max {sw['max']:.2f} s; "
                     f"cut: {cuts or 'none'}" if sw else f"- {cid}: carried/edge {e['edge_vs_carried']:.2f}")
    for cid, e in report.get("come_out", {}).items():
        line = (f"- {cid} called while hidden: on screen {e['on_screen']} s, all the way out {e['all_out']} s, "
                f"waved: {'yes' if e['waved'] else 'no'}")
        h = e.get("hand_over")
        if h:
            line += f"; named {h['to']}: switched {h['switched']} s, {h['to']} all the way out {h['all_out']} s"
        lines.append(line)
    return lines


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--size", default=None, help="small, medium or large (default: the default size)")
    parser.add_argument("--dpr", default=None, help="a device pixel ratio to draw at, like 1.25")
    args = parser.parse_args(argv)
    if args.dpr:
        os.environ["QT_SCALE_FACTOR"] = args.dpr
    from red.avatar import DEFAULT_SIZE
    home = Path(os.environ.get("RED_HOME") or Path.home() / "AppData" / "Local" / "Red")
    out = home / "cache" / "avatar-check" / time.strftime("%Y-%m-%d-%H%M%S")
    report = check(home / "models", args.size or DEFAULT_SIZE, out)
    lines = summary(report)
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (out / "report.md").write_text("\n".join(lines) + f"\n\nSheet: {out / 'sheet.png'}\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"Report: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
