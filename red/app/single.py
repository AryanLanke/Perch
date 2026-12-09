"""One Perch app window at a time: a second launch shows the one that is open (W5 step 4).

The first copy listens on a local named pipe (QLocalServer) named for this RED_HOME; a second copy connects,
says "show", and exits. The first brings its window to the front. A pipe left behind by a crash is cleared
when nobody answers on it. Nothing leaves the PC: it is a Windows named pipe, not a network port.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject
from PySide6.QtNetwork import QLocalServer, QLocalSocket

log = logging.getLogger(__name__)

SHOW = b"show"


def pipe_name(home) -> str:
    """"red-app-<12 hex>": the same for the same RED_HOME, different for another."""
    digest = hashlib.sha1(str(Path(home).resolve()).lower().encode("utf-8")).hexdigest()
    return f"red-app-{digest[:12]}"


def raise_any() -> None:
    """Bring the first visible top-level window of this app to the front (the wizard has no handle to give)."""
    from PySide6.QtWidgets import QApplication
    for widget in QApplication.topLevelWidgets():
        if widget.isVisible():
            widget.raise_()
            widget.activateWindow()
            return


class SingleInstance(QObject):
    """`claim()` is True for the first copy (it now listens) and False when another copy answered (it was told to show)."""

    def __init__(self, home, on_show: Callable[[], None], *, name: str | None = None, timeout_ms: int = 400,
                 parent=None):
        super().__init__(parent)
        self.name = name or pipe_name(home)
        self.on_show = on_show
        self.timeout_ms = timeout_ms
        self.server: QLocalServer | None = None

    def claim(self) -> bool:
        socket = QLocalSocket()
        socket.connectToServer(self.name)
        if socket.waitForConnected(self.timeout_ms):
            socket.write(SHOW)
            socket.flush()
            socket.waitForBytesWritten(self.timeout_ms)
            socket.waitForReadyRead(self.timeout_ms)       # the first copy's "ok": it has the message
            socket.disconnectFromServer()
            return False
        QLocalServer.removeServer(self.name)               # nobody answered: whatever was left behind is stale
        server = QLocalServer(self)
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)   # only this user's processes
        if not server.listen(self.name):
            log.warning("Couldn't listen for a second launch (%s); carrying on without it", server.errorString())
            return True
        server.newConnection.connect(self._connected)
        self.server = server
        return True

    def _connected(self) -> None:
        while self.server is not None and self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            socket.waitForReadyRead(200)
            data = bytes(socket.readAll())
            socket.write(b"ok")
            socket.flush()
            socket.waitForBytesWritten(200)
            socket.disconnectFromServer()
            if data.startswith(SHOW):
                try:
                    self.on_show()
                except Exception:  # noqa: BLE001 - a broken window must not kill the listener
                    log.exception("Couldn't show the app")

    def close(self) -> None:
        if self.server is not None:
            self.server.close()
            self.server = None
