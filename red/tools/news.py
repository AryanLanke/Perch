"""The news tool: the headlines and their edition."""

from __future__ import annotations

import os
import urllib.request
import xml.etree.ElementTree as ET
from typing import Callable
from urllib.parse import urlencode
from .base import Tool, ToolError
from .fetching import Opener, fetch


# --------------------------------------------------------------------------
# News (Google News RSS)
# --------------------------------------------------------------------------

NEWS_SEARCH_URL = "https://news.google.com/rss/search?"


NEWS_TOP_URL = "https://news.google.com/rss?"


MAX_HEADLINES = 3


def news_edition() -> tuple[str, str]:
    """RED_NEWS_EDITION like 'IN:en' or 'GB:en' (country:language), default US:en."""
    value = os.environ.get("RED_NEWS_EDITION", "").strip()
    country, _, lang = value.partition(":")
    if len(country) == 2 and country.isalpha() and lang.isalpha() and 2 <= len(lang) <= 3:
        return country.upper(), lang.lower()
    return "US", "en"


class News(Tool):
    name = "news"
    description = ("Read the latest news headlines from the internet, optionally about a "
                   "topic, for example 'latest news about India' or 'what's in the news'.")
    args_schema = {
        "type": "object",
        "properties": {"topic": {"type": "string", "maxLength": 100,
                                 "description": "Only if the user named a topic."}},
        "additionalProperties": False,
    }

    def __init__(self, opener: Opener = urllib.request.urlopen,
                 edition: Callable[[], tuple[str, str]] = news_edition):
        self._open = opener
        self._edition = edition
        self.last_details = ""

    def run(self, topic: str = "") -> str:
        self.last_details = ""
        topic = " ".join(topic.split())
        if topic.lower() in {"all", "everything", "today", "latest", "news", "none", "null"}:
            topic = ""
        country, lang = self._edition()
        params = {"hl": f"{lang}-{country}", "gl": country, "ceid": f"{country}:{lang}"}
        url = (NEWS_SEARCH_URL + urlencode({"q": topic, **params}) if topic
               else NEWS_TOP_URL + urlencode(params))
        raw = fetch(url, "the news service", self._open)
        try:
            root = ET.fromstring(raw)
        except ET.ParseError as e:
            raise ToolError("The news service sent something I couldn't read.") from e
        items = []
        for item in root.iter("item"):
            title = " ".join((item.findtext("title") or "").split())
            source = " ".join((item.findtext("source") or "").split())
            if source and title.endswith(f" - {source}"):
                title = title[: -len(source) - 3]
            if title:
                items.append((title, source, item.findtext("link") or ""))
            if len(items) >= 5:
                break
        if not items:
            return f"I didn't find any news about {topic}." if topic else "I didn't find any news."
        self.last_details = "\n".join(f"{t} ({s}) {link}" for t, s, link in items)
        spoken_items = "; ".join(f"{t}{f', from {s}' if s else ''}"
                                 for t, s, _ in items[:MAX_HEADLINES])
        about = f" about {topic}" if topic else ""
        return f"Here are the latest headlines{about}: {spoken_items}."
