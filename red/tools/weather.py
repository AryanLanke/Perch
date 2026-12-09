"""The weather tool: geocoding, the forecast and what the codes mean."""

from __future__ import annotations

import os
import urllib.request
from typing import Callable
from urllib.parse import urlencode
from .base import Tool, ToolError
from .fetching import Opener, fetch_json


# --------------------------------------------------------------------------
# Weather (Open-Meteo)
# --------------------------------------------------------------------------

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search?"


FORECAST_URL = "https://api.open-meteo.com/v1/forecast?"


# WMO weather interpretation codes, as Open-Meteo documents them.
WEATHER_CODES = {
    0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast",
    45: "foggy", 48: "foggy with frost",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle",
    56: "freezing drizzle", 57: "heavy freezing drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "heavy freezing rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
    80: "light showers", 81: "showers", 82: "violent showers",
    85: "snow showers", 86: "heavy snow showers",
    95: "thunderstorms", 96: "thunderstorms with hail", 99: "thunderstorms with heavy hail",
}


def default_place() -> str:
    return os.environ.get("RED_WEATHER_PLACE", "").strip()


def _num(x) -> int:
    return int(round(float(x)))


class Weather(Tool):
    name = "weather"
    description = ("Get the live weather or forecast for a city from the internet, for "
                   "example 'what's the weather in Pune', 'will it rain tomorrow' or just "
                   "'what's the weather like' (no city said: leave place out).")
    args_schema = {
        "type": "object",
        "properties": {
            "place": {"type": "string", "minLength": 1, "maxLength": 100,
                      "description": "City name, only if the user said one."},
            "day": {"type": "string", "enum": ["now", "today", "tomorrow"]},
        },
        "additionalProperties": False,
    }

    def __init__(self, opener: Opener = urllib.request.urlopen,
                 home: Callable[[], str] = default_place):
        self._open = opener
        self._home = home

    def run(self, place: str = "", day: str = "now") -> str:
        place = " ".join(place.split()) or self._home()
        if not place or place.lower() in {"here", "my city", "my location", "outside"}:
            place = self._home()
        if not place:
            raise ToolError("Which city? You can also set RED_WEATHER_PLACE to your city.")
        geo = fetch_json(GEOCODE_URL + urlencode({"name": place, "count": 1, "language": "en",
                                                  "format": "json"}), "the weather service",
                         self._open)
        results = geo.get("results") or []
        if not results:
            raise ToolError(f"I couldn't find a place called {place}.")
        loc = results[0]
        name = loc.get("name", place)
        query = urlencode({
            "latitude": loc["latitude"], "longitude": loc["longitude"], "timezone": "auto",
            "forecast_days": 2,
            "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
                     "precipitation_probability_max",
        })
        data = fetch_json(FORECAST_URL + query, "the weather service", self._open)
        try:
            if day == "now":
                cur = data["current"]
                sky = WEATHER_CODES.get(int(cur["weather_code"]), "")
                text = f"In {name} it's {_num(cur['temperature_2m'])} degrees"
                text += f" and {sky}" if sky else ""
                feels = _num(cur["apparent_temperature"])
                if feels != _num(cur["temperature_2m"]):
                    text += f", feeling like {feels}"
                daily, i = data["daily"], 0
                text += (f". Today's high is {_num(daily['temperature_2m_max'][i])} and the low "
                         f"is {_num(daily['temperature_2m_min'][i])}")
            else:
                daily, i = data["daily"], (0 if day == "today" else 1)
                sky = WEATHER_CODES.get(int(daily["weather_code"][i]), "")
                when = "Today" if i == 0 else "Tomorrow"
                text = (f"{when} in {name}: {sky + ', ' if sky else ''}a high of "
                        f"{_num(daily['temperature_2m_max'][i])} and a low of "
                        f"{_num(daily['temperature_2m_min'][i])} degrees")
            rain = daily.get("precipitation_probability_max", [None, None])[i]
            if rain is not None:
                text += f", with a {_num(rain)} percent chance of rain"
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise ToolError("The weather service sent something I couldn't read.") from e
        return text + "."
