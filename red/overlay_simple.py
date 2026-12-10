"""The overlays that need no Qt: nothing, or Windows toast notifications."""

from __future__ import annotations

import base64
import logging
import os
import subprocess
from .overlay_base import LABELS, Overlay, _check_state, _clean


log = logging.getLogger(__name__)


class NullOverlay(Overlay):
    """Shows nothing (RED_OVERLAY=off). Perch still prints and speaks."""

    def set_state(self, state: str, text: str = "") -> None:
        _check_state(state)


# --------------------------------------------------------------------------
# Fallback: Windows notifications
# --------------------------------------------------------------------------

# A fixed script. The title and text arrive through environment variables and
# are added as XML text nodes, so nothing the user or the model says is ever
# parsed as script or markup.
_TOAST_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml('<toast><visual><binding template="ToastGeneric"><text/><text/></binding></visual></toast>')
$nodes = $xml.GetElementsByTagName('text')
$nodes.Item(0).AppendChild($xml.CreateTextNode($env:RED_TOAST_TITLE)) | Out-Null
$nodes.Item(1).AppendChild($xml.CreateTextNode($env:RED_TOAST_BODY)) | Out-Null
$toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show($toast)
"""


NOTIFY_STATES = ("confirm", "speaking", "error")


def toast_command() -> list[str]:
    encoded = base64.b64encode(_TOAST_SCRIPT.encode("utf-16-le")).decode("ascii")
    return ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded]


class NotificationOverlay(Overlay):
    """Shows confirm, speaking and error states as Windows notifications."""

    def __init__(self, runner=subprocess.Popen, states: tuple[str, ...] = NOTIFY_STATES):
        self._runner = runner
        self.states = states

    def set_state(self, state: str, text: str = "") -> None:
        _check_state(state)
        text = _clean(text)
        if state not in self.states:
            return
        if not text:
            if state != "error":
                return
            text = "Something went wrong."
        self.notify(f"Perch: {LABELS[state]}" if state != "speaking" else "Perch", text)

    def notify(self, title: str, body: str) -> None:
        show_notification(title, body, runner=self._runner)


def show_notification(title: str, body: str, runner=subprocess.Popen) -> None:
    """Show one Windows toast. The title and body are text nodes, never markup."""
    env = dict(os.environ, RED_TOAST_TITLE=title, RED_TOAST_BODY=body)
    try:
        runner(toast_command(), env=env,
               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
               stderr=subprocess.DEVNULL,
               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError as e:
        log.warning("Couldn't show a notification: %s", e)
