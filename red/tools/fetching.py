"""Plain https fetches with a size limit, and the errors that are fit to say aloud."""

from __future__ import annotations

import json
import socket
import urllib.request
from typing import Callable
from .base import ToolError


TIMEOUT_SECONDS = 6.0


MAX_BYTES = 1_000_000


USER_AGENT = "Perch/0.1 (local voice assistant; https://github.com/AryanLanke/Red)"


Opener = Callable[..., object]


class Offline(ToolError):
    pass


def fetch(url: str, source: str, opener: Opener = urllib.request.urlopen,
          timeout: float = TIMEOUT_SECONDS) -> bytes:
    """GET an https URL. Raises a ToolError fit to say aloud."""
    if not url.startswith("https://"):
        raise ValueError("only https URLs")
    name = source[:1].upper() + source[1:]
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                               "Accept": "application/json, application/xml"})
    try:
        with opener(req, timeout=timeout) as r:
            data = r.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as e:
        raise ToolError(f"{name} returned an error ({e.code}).") from e
    except urllib.error.URLError as e:
        reason = e.reason
        if isinstance(reason, (TimeoutError, socket.timeout)):
            raise ToolError(f"{name} didn't answer in time.") from e
        raise Offline(f"I'm offline, so I can't reach {source} right now.") from e
    except (TimeoutError, socket.timeout) as e:
        raise ToolError(f"{name} didn't answer in time.") from e
    except OSError as e:
        raise Offline(f"I'm offline, so I can't reach {source} right now.") from e
    if len(data) > MAX_BYTES:
        raise ToolError(f"{name} sent more than I can read.")
    return data


def fetch_json(url: str, source: str, opener: Opener = urllib.request.urlopen) -> dict:
    try:
        return json.loads(fetch(url, source, opener).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ToolError(f"{source[:1].upper() + source[1:]} sent something I couldn't read.") from e
