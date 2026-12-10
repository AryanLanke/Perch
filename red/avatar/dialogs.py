"""The companion's cards: a reminder, a task, the to-do list (W5 step 2). They replace the old form dialogs.

A card is a small frameless surface that opens next to the companion with a tail pointing at it, in the
companion's accent colour (red/ui_theme.py), and never blocks (`show()`, not `exec()`):

- ReminderCard: one natural-language field ("drink water in 10 minutes"), chips for the usual times, a live
  preview of exactly what will be set ("Remind you to “drink water” at 10:10 PM, in 10 minutes."), and
  one-tap save (Enter, or the button once the preview is complete). Two taps after opening it: a chip, then
  Set. The words are split into what and when by `split_reminder` (red/avatar/actions.py) and set through the
  same backend as before (`MenuActions.remind` -> the scheduler).
- TaskCard: one line, Enter adds it to the to-do list.
- TodoCard: the list, tick things off, remove them, add more.

They take a `MenuActions` and call `on_done(text)` with a line the companion can show; Esc closes them;
dragging anywhere on the card moves it. Every field and button has an accessible name. The old names
(`reminder_dialog`, `task_dialog`, `todo_dialog`) still work.
"""

from __future__ import annotations

import functools
from datetime import datetime
from typing import Callable

from .. import ui_theme
from .actions import describe_delay, split_reminder

INK = ui_theme.INK
SOFT = ui_theme.MUTED
ACCENT = ui_theme.ACCENT         # Perch's colour; a companion's own comes in through `accent=`
RADIUS = 18
TAIL = 11                        # how far the card's tail reaches toward the companion

# (label, what goes after the words). One tap sets the time; the words stay.
CHIPS = (("in 10 min", "in 10 minutes"), ("in 1 hour", "in 1 hour"), ("at 6 pm", "at 6pm"),
         ("tomorrow", "tomorrow 9am"))
NO_TIME = "Add a time: tap one below, or type it, like “in 10 minutes”."
HINT = "Type what and when, like “drink water in 10 minutes”, or tap a time below."


def style(accent: str | None = None) -> str:
    a = ui_theme.accent_of(accent)
    return f"""
QLabel {{ color: {INK}; font: 10pt "Segoe UI"; background: transparent; }}
QLabel#title {{ font: 600 12pt "Segoe UI"; }}
QLabel#hint {{ color: {SOFT}; font: 9pt "Segoe UI"; }}
QLabel#preview {{ color: {INK}; font: 10pt "Segoe UI"; background: rgba(31,31,38,10); border-radius: 10px;
                  padding: 8px 11px; }}
QLabel#preview[ready="true"] {{ background: rgba(255,255,255,235); border: 1px solid {a}; }}
QLabel#error {{ color: {a}; font: 9pt "Segoe UI"; }}
QLineEdit {{ background: rgba(255,255,255,215); border: none; border-radius: 10px; padding: 8px 11px;
            color: {INK}; font: 10pt "Segoe UI"; selection-background-color: {a}; selection-color: white; }}
QLineEdit:focus {{ background: rgba(255,255,255,255); }}
QPushButton {{ background: rgba(31,31,38,16); border: none; border-radius: 10px; padding: 7px 13px;
              color: {INK}; font: 9.5pt "Segoe UI"; }}
QPushButton:hover {{ background: rgba(31,31,38,30); }}
QPushButton#primary {{ background: {a}; color: white; font: 600 9.5pt "Segoe UI"; }}
QPushButton#primary:hover {{ background: {QColorDarker.of(a)}; }}
QPushButton#primary:disabled {{ background: rgba(31,31,38,22); color: {SOFT}; }}
QPushButton#chip {{ padding: 5px 10px; font: 9pt "Segoe UI"; }}
QPushButton#chip:hover {{ background: {a}; color: white; }}
QPushButton#remove {{ padding: 2px 8px; color: {SOFT}; background: transparent; }}
QPushButton#remove:hover {{ color: {a}; background: rgba(31,31,38,16); }}
QCheckBox {{ color: {INK}; font: 10pt "Segoe UI"; spacing: 9px; background: transparent; }}
QCheckBox::indicator {{ width: 17px; height: 17px; border-radius: 6px; background: rgba(255,255,255,230); }}
QCheckBox::indicator:checked {{ background: {a}; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
"""


class QColorDarker:
    """A darker shade of a "#rrggbb" for hover, without needing Qt to build the stylesheet."""

    @staticmethod
    def of(hex_colour: str) -> str:
        r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
        return "#%02x%02x%02x" % (int(r * 0.88), int(g * 0.88), int(b * 0.88))


@functools.cache
def _card_base():
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPolygonF
    from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

    class Card(QDialog):
        WIDTH = 340

        def __init__(self, title: str, on_done: Callable[[str], None] | None = None, accent: str | None = None):
            super().__init__(None)
            self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                                | Qt.WindowType.Tool)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            self.setStyleSheet(style(accent))
            self.setFixedWidth(self.WIDTH)
            self.setAccessibleName(title)
            self.on_done = on_done
            self.accent = ui_theme.accent_of(accent)
            self.tail: tuple[str, float] | None = None      # ("down"|"up", x): the tail toward the companion
            self._drag: QPointF | None = None
            self.column = QVBoxLayout(self)
            self.column.setContentsMargins(22, 14 + TAIL + 4, 22, 14 + TAIL + 2)
            self.column.setSpacing(9)
            head = QLabel(title)
            head.setObjectName("title")
            self.column.addWidget(head)

        # the card: a soft milky surface with a faint shadow, an accent tail toward the companion
        def paintEvent(self, event):  # noqa: N802
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            body = QRectF(self.rect()).adjusted(10, 8 + TAIL, -10, -(8 + TAIL))
            for i in range(7, 0, -1):                          # shadow: stacked, fading rounded rects
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(20, 20, 40, 5 + (7 - i)))
                p.drawRoundedRect(body.adjusted(-i, -i + 4, i, i + 4), RADIUS + i, RADIUS + i)
            gradient = QLinearGradient(body.topLeft(), body.bottomLeft())
            gradient.setColorAt(0.0, QColor(255, 255, 255, 244))
            gradient.setColorAt(1.0, QColor(240, 242, 249, 240))
            path = QPainterPath()
            path.addRoundedRect(body, RADIUS, RADIUS)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(gradient)
            p.drawPath(path)
            if self.tail is not None:
                side, x = self.tail
                x = min(max(x, body.left() + RADIUS), body.right() - RADIUS)
                edge = body.bottom() if side == "down" else body.top()
                tip = edge + (TAIL if side == "down" else -TAIL)
                p.setBrush(QColor(self.accent))
                p.drawPolygon(QPolygonF([QPointF(x - TAIL * 0.8, edge), QPointF(x + TAIL * 0.8, edge),
                                         QPointF(x, tip)]))
            p.end()

        def mousePressEvent(self, event):  # noqa: N802
            if event.button() == Qt.MouseButton.LeftButton:
                self._drag = event.globalPosition() - QPointF(self.pos())

        def mouseMoveEvent(self, event):  # noqa: N802
            if self._drag is not None:
                self.move((event.globalPosition() - self._drag).toPoint())

        def mouseReleaseEvent(self, event):  # noqa: N802
            self._drag = None

        def keyPressEvent(self, event):  # noqa: N802
            if event.key() == Qt.Key.Key_Escape:
                self.close()
            else:
                super().keyPressEvent(event)

        def label(self, text: str, name: str = "") -> QLabel:
            label = QLabel(text)
            if name:
                label.setObjectName(name)
            label.setWordWrap(True)
            return label

        def buttons(self, ok_text: str, ok) -> tuple[QPushButton, QPushButton]:
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addStretch(1)
            cancel = QPushButton("Cancel")
            cancel.setAccessibleName("Cancel")
            cancel.clicked.connect(self.close)
            primary = QPushButton(ok_text)
            primary.setObjectName("primary")
            primary.setAccessibleName(ok_text)
            primary.setDefault(True)
            primary.clicked.connect(ok)
            row.addWidget(cancel)
            row.addWidget(primary)
            self.column.addLayout(row)
            return cancel, primary

        def finish(self, text: str) -> None:
            if self.on_done is not None:
                self.on_done(text)
            self.close()

        def show_near(self, anchor, area) -> None:
            """Open next to `anchor` (the companion's rectangle), kept inside `area` (the work area), with
            the tail pointing at the companion's middle."""
            self.place_near(anchor, area)
            self.show()
            self.raise_()
            self.activateWindow()
            self.focus_first()

        def place_near(self, anchor, area) -> None:
            """Move next to `anchor` without showing or activating: for a card already open (activating an
            open Popup again can make Qt close it)."""
            self.adjustSize()
            w, h = self.width(), self.height()
            x = anchor.center().x() - w // 2
            above = anchor.top() - h - 2 >= area.top()
            y = anchor.top() - h - 2 if above else anchor.bottom() + 2
            x = max(area.left(), min(x, area.right() - w))
            y = max(area.top(), min(y, area.bottom() - h))
            self.move(int(x), int(y))
            self.tail = ("down" if above else "up", anchor.center().x() - x)
            self.update()                                       # the tail moved with it

        def focus_first(self) -> None:
            pass
    return Card


@functools.cache
def _reminder_card():
    from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QPushButton
    Card = _card_base()

    class ReminderCard(Card):
        def __init__(self, actions, on_done=None, accent=None, now: Callable[[], datetime] | None = None):
            super().__init__("Remind me", on_done, accent)
            self.actions = actions
            self._now = now or getattr(actions, "_now", datetime.now)
            self.what = QLineEdit()                               # the one field: the words and the time
            self.what.setPlaceholderText("What, and when? drink water in 10 minutes")
            self.what.setMaxLength(200)
            self.what.setAccessibleName("What to remind you about, and when")
            self.column.addWidget(self.what)
            chips = QHBoxLayout()
            chips.setSpacing(6)
            self.chips: dict[str, QPushButton] = {}
            for label, when in CHIPS:
                chip = QPushButton(label)
                chip.setObjectName("chip")
                chip.setAccessibleName(f"Remind {label}")
                chip.clicked.connect(functools.partial(self.use_chip, when))
                chips.addWidget(chip)
                self.chips[label] = chip
            self.column.addLayout(chips)
            self.preview = self.label(HINT, "preview")
            self.preview.setAccessibleName("What will be set")
            self.column.addWidget(self.preview)
            self.error = self.label("", "error")
            self.error.hide()
            self.column.addWidget(self.error)
            self.cancel, self.save = self.buttons("Set reminder", self.submit)
            self.what.textChanged.connect(self.update_preview)
            self.what.returnPressed.connect(self.submit)
            self.update_preview()

        def focus_first(self) -> None:
            self.what.setFocus()

        def parsed(self):
            return split_reminder(self.what.text(), self._now())

        def use_chip(self, when: str) -> None:
            """One tap: the words stay, the time becomes this one."""
            words, _, _ = self.parsed()
            self.what.setText(f"{words} {when}".strip())
            self.what.setFocus()

        def update_preview(self) -> None:
            from ..tools.system import format_clock
            now = self._now()
            words, when, at = self.parsed()
            ready = bool(words.strip()) and at is not None
            if ready:
                text = f"Remind you to “{words.rstrip('.')}” at {format_clock(at, now)}, {describe_delay(at, now)}."
            elif words.strip():
                text = NO_TIME
            else:
                text = HINT
            self.preview.setText(text)
            self.preview.setProperty("ready", "true" if ready else "false")
            self.preview.style().unpolish(self.preview)
            self.preview.style().polish(self.preview)
            self.save.setEnabled(ready)
            self.error.hide()

        def submit(self) -> None:
            words, when, at = self.parsed()
            problem = None
            if not words.strip():
                problem = "What should I remind you about?"
            elif at is None:
                problem = NO_TIME
            if problem is None:
                try:
                    line = self.actions.remind(words, when)
                except ValueError as e:
                    problem = str(e)
            if problem is not None:
                self.error.setText(problem)
                self.error.show()
                self.adjustSize()
                return
            self.finish(line)
    return ReminderCard


@functools.cache
def _task_card():
    from PySide6.QtWidgets import QLineEdit
    Card = _card_base()

    class TaskCard(Card):
        def __init__(self, actions, on_done=None, accent=None):
            super().__init__("Add a task", on_done, accent)
            self.actions = actions
            self.text = QLineEdit()
            self.text.setPlaceholderText("What needs doing?")
            self.text.setMaxLength(200)
            self.text.setAccessibleName("What needs doing")
            self.column.addWidget(self.text)
            self.error = self.label("", "error")
            self.error.hide()
            self.column.addWidget(self.error)
            self.buttons("Add", self.submit)
            self.text.returnPressed.connect(self.submit)

        def focus_first(self) -> None:
            self.text.setFocus()

        def submit(self) -> None:
            try:
                task = self.actions.add_task(self.text.text())
            except ValueError as e:
                self.error.setText(str(e))
                self.error.show()
                return
            self.finish(f"Added to your list: {task.text}")
    return TaskCard


@functools.cache
def _todo_card():
    from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget
    Card = _card_base()

    class TodoCard(Card):
        MAX_ROWS_HEIGHT = 260

        def __init__(self, actions, on_done=None, accent=None):
            super().__init__("To-do", on_done, accent)
            self.actions = actions
            self.new = QLineEdit()
            self.new.setPlaceholderText("Add a task and press Enter")
            self.new.setMaxLength(200)
            self.new.setAccessibleName("Add a task")
            self.column.addWidget(self.new)
            self.holder = QWidget()
            self.rows = QVBoxLayout(self.holder)
            self.rows.setContentsMargins(2, 2, 2, 2)
            self.rows.setSpacing(4)
            self.scroll = QScrollArea()
            self.scroll.setWidgetResizable(True)
            self.scroll.setWidget(self.holder)
            self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
            self.scroll.setAccessibleName("Your tasks")
            self.column.addWidget(self.scroll)
            self.empty = self.label("Nothing to do. Add something above.", "hint")
            self.column.addWidget(self.empty)
            row = QHBoxLayout()
            clear = QPushButton("Clear done")
            clear.setAccessibleName("Clear done tasks")
            clear.clicked.connect(self.clear_done)
            close = QPushButton("Close")
            close.setObjectName("primary")
            close.setAccessibleName("Close the list")
            close.clicked.connect(self.close)
            row.addWidget(clear)
            row.addStretch(1)
            row.addWidget(close)
            self.column.addLayout(row)
            self.new.returnPressed.connect(self.add)
            self.refresh()

        def focus_first(self) -> None:
            self.new.setFocus()

        def refresh(self) -> None:
            while self.rows.count():
                item = self.rows.takeAt(0)
                if item.widget() is not None:
                    item.widget().deleteLater()
            tasks = self.actions.list_tasks()
            # open tasks first, then the finished ones
            for task in sorted(tasks, key=lambda t: t.done):
                line = QHBoxLayout()
                box = QCheckBox(task.text)
                box.setAccessibleName(task.text)
                box.setChecked(task.done)
                box.toggled.connect(functools.partial(self.tick, task.id))
                if task.done:
                    box.setStyleSheet(f"QCheckBox {{ color: {SOFT}; font: italic 10pt 'Segoe UI'; }}")
                remove = QPushButton("✕")
                remove.setObjectName("remove")
                remove.setToolTip("Remove")
                remove.setAccessibleName(f"Remove {task.text}")
                remove.clicked.connect(functools.partial(self.remove, task.id))
                line.addWidget(box, 1)
                line.addWidget(remove)
                cell = QWidget()
                cell.setLayout(line)
                self.rows.addWidget(cell)
            self.rows.addStretch(1)
            self.empty.setVisible(not tasks)
            self.scroll.setVisible(bool(tasks))
            self.scroll.setFixedHeight(min(self.MAX_ROWS_HEIGHT, 45 * len(tasks) + 10))
            self.adjustSize()

        def add(self) -> None:
            try:
                self.actions.add_task(self.new.text())
            except ValueError:
                return
            self.new.clear()
            self.refresh()

        def tick(self, task_id: str, done: bool) -> None:
            self.actions.set_done(task_id, done)
            self.refresh()

        def remove(self, task_id: str) -> None:
            self.actions.remove_task(task_id)
            self.refresh()

        def clear_done(self) -> None:
            self.actions.clear_done()
            self.refresh()
    return TodoCard


@functools.cache
def _menu_card():
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import QGridLayout, QPushButton, QVBoxLayout, QWidget
    Card = _card_base()

    class MenuCard(Card):
        """The right-click menu as grouped tiles (W5 step 3). It is built from the same QMenu the window
        always built (`build_menu`), so every action is still there, fires the same callback and is
        enabled or not the same way; a checkable one shows its state; Move, Switch companion and Size open
        their choices as a row of chips under the group."""

        COLUMNS = 3

        def __init__(self, model, accent=None, titles=()):
            super().__init__("Perch", None, accent)
            self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                                | Qt.WindowType.Popup)               # a click outside closes it
            self.setFixedWidth(self.WIDTH + 24)
            self.on_right_click_outside: Callable | None = None      # (global QPoint) -> bool: keep it open
            self.model = model                                       # keeps the actions alive
            self.tiles: dict[str, QPushButton] = {}
            self.subtiles: dict[str, QPushButton] = {}
            self._sub_rows: dict[str, QWidget] = {}
            self.column.itemAt(0).widget().hide()                    # the card's own title: not for a menu
            groups: list[list] = [[]]
            for action in model.actions():
                if action.isSeparator():
                    if groups[-1]:
                        groups.append([])
                else:
                    groups[-1].append(action)
            for number, group in enumerate(g for g in groups if g):
                title = titles[number] if number < len(titles) else ""
                if title:
                    heading = self.label(title, "hint")
                    heading.setAccessibleName(f"{title} actions")
                    self.column.addWidget(heading)
                grid = QGridLayout()
                grid.setSpacing(6)
                holder = QVBoxLayout()
                holder.setSpacing(6)
                holder.addLayout(grid)
                self.column.addLayout(holder)
                for i, action in enumerate(group):
                    tile = self._tile(action)
                    grid.addWidget(tile, i // self.COLUMNS, i % self.COLUMNS)
                    if action.menu() is not None:
                        row = self._choices(action)
                        holder.addWidget(row)
                        self._sub_rows[action.text()] = row

        def mousePressEvent(self, event):  # noqa: N802
            """While the menu is open, Qt sends it every press in Red's windows (it is a Popup), the
            companion's included. Qt's own "a press outside closes a popup" lives in QWidget's handler,
            which Card's (a drag) replaced: so a press outside did nothing, and a second right-click on
            the companion was swallowed with the menu still open (2026-12-09). Outside, the menu closes;
            a right-click outside first asks `on_right_click_outside` (True: it was on the companion, and
            the menu stays open beside it). Closing here and opening a new one a moment later doesn't
            work: Qt's activation change from the close shuts the new popup too."""
            if self.rect().contains(event.position().toPoint()):
                super().mousePressEvent(event)
                return
            if event.button() == Qt.MouseButton.RightButton and self.on_right_click_outside is not None:
                where = event.globalPosition().toPoint()
                QTimer.singleShot(0, functools.partial(self._right_click_outside, where))   # after this press
                return
            self.close()

        def _right_click_outside(self, where) -> None:
            try:
                if not self.on_right_click_outside(where):
                    self.close()
            except RuntimeError:                     # the menu was closed and deleted in the meantime
                pass

        def _tile(self, action) -> QPushButton:
            text = action.text().replace("&", "")
            tile = QPushButton(text)
            tile.setObjectName("tile")
            tile.setCheckable(True)
            tile.setChecked(action.isCheckable() and action.isChecked())
            tile.setEnabled(action.isEnabled())
            tile.setMinimumHeight(40)
            tile.setAccessibleName(text)
            tile.setAccessibleDescription("Opens its choices" if action.menu() is not None else "")
            tile.setStyleSheet(self._tile_style(action))
            if action.menu() is not None:
                tile.setAutoExclusive(False)
                tile.setChecked(False)
                tile.clicked.connect(functools.partial(self._toggle, action.text()))
            else:
                tile.clicked.connect(functools.partial(self._fire, action))
            self.tiles[text] = tile
            return tile

        def _tile_style(self, action) -> str:
            return (f"QPushButton#tile {{ background: rgba(31,31,38,12); border-radius: 12px; padding: 6px 8px;"
                    f" font: 9.5pt 'Segoe UI'; }}"
                    f"QPushButton#tile:hover {{ background: rgba(31,31,38,28); }}"
                    f"QPushButton#tile:checked {{ background: {self.accent}; color: white; }}"
                    f"QPushButton#tile:disabled {{ color: {SOFT}; background: rgba(31,31,38,6); }}")

        def _choices(self, action) -> QWidget:
            """The choices of a submenu tile, hidden until the tile is pressed."""
            row = QWidget()
            flow = QGridLayout(row)
            flow.setContentsMargins(0, 0, 0, 0)
            flow.setSpacing(5)
            for i, choice in enumerate(a for a in action.menu().actions() if not a.isSeparator()):
                chip = QPushButton(choice.text().replace("&", ""))
                chip.setObjectName("chip")
                chip.setCheckable(True)
                chip.setChecked(choice.isChecked())
                chip.setEnabled(choice.isEnabled())
                chip.setAccessibleName(f"{action.text()}: {choice.text()}")
                chip.setStyleSheet(f"QPushButton#chip:checked {{ background: {self.accent}; color: white; }}")
                chip.clicked.connect(functools.partial(self._fire, choice))
                flow.addWidget(chip, i // 2, i % 2)
                self.subtiles[f"{action.text()}: {choice.text()}"] = chip
            row.hide()
            return row

        def _toggle(self, name: str) -> None:
            row = self._sub_rows[name]
            row.setVisible(not row.isVisible())
            self.tiles[name.replace("&", "")].setChecked(row.isVisible())
            self.adjustSize()

        def _fire(self, action, *_) -> None:
            self.close()
            action.trigger()
    return MenuCard


def menu_card(model, accent=None, titles=()):
    """The right-click menu as tiles, built from `model` (a QMenu with the actions)."""
    return _menu_card()(model, accent, titles)


def reminder_dialog(actions, on_done=None, accent=None):
    return _reminder_card()(actions, on_done, accent)


def task_dialog(actions, on_done=None, accent=None):
    return _task_card()(actions, on_done, accent)


def todo_dialog(actions, on_done=None, accent=None):
    return _todo_card()(actions, on_done, accent)
