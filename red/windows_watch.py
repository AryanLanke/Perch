"""Watching for the window a launch opens, so it can be brought to the front."""

from __future__ import annotations

import logging
import time
from typing import Callable
from .windows_targets import Desktop, Target, Window


log = logging.getLogger(__name__)


WAIT_SECONDS = 5.0


POLL_SECONDS = 0.1


# A browser window whose title changed but doesn't name the site yet is
# fronted after this long (some pages never put the site's name in the title).
CHANGED_AFTER_SECONDS = 2.5


class Watcher:
    """Made just before launching. Calling it waits for the window and fronts it."""

    def __init__(self, target: Target, desktop: Desktop, *, wait: float = WAIT_SECONDS,
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep):
        self.target = target
        self._desktop = desktop
        self._wait, self._clock, self._sleep = wait, clock, sleep
        # Each window's title before launching: a browser window that shows the
        # new page has a new title (or is a new window).
        self._before = {w.hwnd: w.title for w in desktop.windows()}
        self._changed: set[int] = set()

    def add_pid(self, pid: int | None) -> None:
        """The launched process, once it exists (open_app with Popen)."""
        if pid:
            self.target.pids.add(pid)

    def __call__(self) -> bool:
        start = self._clock()
        while True:
            now = self._desktop.windows()
            waited = self._clock() - start
            if self.target.browser:
                found = self._browser_window(now, waited)
                if found:
                    return self._front(*found)
            else:
                new = [w for w in now if w.hwnd not in self._before and self.target.matches(w)]
                if new:
                    return self._front(new[0], "new")
            if waited >= self._wait:
                log.info("No window showed the page for %s; fronting nothing", self.target)
                return False
            self._sleep(POLL_SECONDS)

    def _browser_window(self, now: list[Window], waited: float) -> tuple[Window, str] | None:
        """The browser window showing the page, once it's clear which one that is."""
        for w in now:
            if w.exe in self.target.exes and self._before.get(w.hwnd) != w.title:
                self._changed.add(w.hwnd)          # new, or its title changed: once is enough
        changed = [w for w in now if w.hwnd in self._changed]       # topmost first
        page = [w for w in changed if self.target.shows_page(w)]
        if page:
            return page[0], "page"
        if changed and waited >= CHANGED_AFTER_SECONDS:
            return changed[0], "changed"
        return None

    def _front(self, w: Window, kind: str) -> bool:
        ok = self._desktop.front(w.hwnd)
        log.info("Brought the %s window %r (%s) to the front: %s", kind, w.title[:60], w.exe, ok)
        return ok


class _NoWatch:
    """Off Windows (or if the desktop can't be read): nothing to do."""

    def add_pid(self, pid) -> None:
        pass

    def __call__(self) -> bool:
        return False
