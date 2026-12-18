"""The three mock tools, backed by JSON fixtures.

The same input always returns the same output, so a red test means the agent
changed, not the outside world.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import agent.config as config

CITY_ALIASES = {
    "sfo": "san francisco",
    "jfk": "new york",
    "nyc": "new york",
    "ord": "chicago",
    "aus": "austin",
    "sea": "seattle",
    "mia": "miami",
}

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "search_flights",
        "description": (
            "Search mock flight inventory for one leg. Returns the flights on "
            "that route and date, cheapest first. An empty list means no flights."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "origin": {"type": "string", "description": "Departure city or airport code"},
                "destination": {"type": "string", "description": "Arrival city or airport code"},
                "date": {"type": "string", "description": "Departure date, YYYY-MM-DD"},
            },
            "required": ["origin", "destination", "date"],
        },
    },
    {
        "name": "search_hotels",
        "description": (
            "Search mock hotel inventory for a city and stay. Returns hotels at "
            "or below max_price per night, cheapest first. An empty list means "
            "no hotel matches."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "city": {"type": "string"},
                "check_in": {"type": "string", "description": "Check-in date, YYYY-MM-DD"},
                "nights": {"type": "integer", "description": "Number of nights, at least 1"},
                "max_price": {"type": "integer", "description": "Nightly limit in US dollars"},
            },
            "required": ["city", "check_in", "nights", "max_price"],
        },
    },
    {
        "name": "get_weather",
        "description": (
            "Get the mock forecast for a city on one date. Returns null when "
            "there is no forecast."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "city": {"type": "string"},
                "date": {"type": "string", "description": "Date, YYYY-MM-DD"},
            },
            "required": ["city", "date"],
        },
    },
]


class ToolError(ValueError):
    """Bad arguments. The message is sent back to the model as a tool error."""


def normalize(value: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", str(value).strip().lower()).strip()


def city_key(value: str) -> str:
    key = normalize(value)
    return CITY_ALIASES.get(key, key)


def _load(name: str) -> dict:
    path: Path = config.FIXTURES_DIR / name
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def _need(args: dict, *names: str) -> None:
    missing = [name for name in names if args.get(name) in (None, "")]
    if missing:
        raise ToolError(f"missing required argument(s): {', '.join(missing)}")


def _check_date(value: str, field: str) -> str:
    text = str(value).strip()
    if not DATE_RE.match(text):
        raise ToolError(f"{field} must be YYYY-MM-DD, got {value!r}")
    return text


def search_flights(origin: str, destination: str, date: str) -> dict:
    _need({"origin": origin, "destination": destination, "date": date},
          "origin", "destination", "date")
    day = _check_date(date, "date")
    origin_key, destination_key = city_key(origin), city_key(destination)
    matches: list[dict] = []
    for route in _load("flights.json")["routes"]:
        if route["date"] != day:
            continue
        if city_key(route["origin"]) != origin_key:
            continue
        if city_key(route["destination"]) != destination_key:
            continue
        matches.extend(route["flights"])
    matches.sort(key=lambda flight: flight["price"])
    return {
        "origin": origin,
        "destination": destination,
        "date": day,
        "count": len(matches),
        "flights": matches,
        "note": "" if matches else "no flights found for this route and date",
    }


def search_hotels(city: str, check_in: str, nights: int, max_price: int) -> dict:
    _need({"city": city, "check_in": check_in, "nights": nights, "max_price": max_price},
          "city", "check_in", "nights", "max_price")
    day = _check_date(str(check_in), "check_in")
    try:
        nights_int = int(nights)
        max_price_int = int(max_price)
    except (TypeError, ValueError) as exc:
        raise ToolError("nights and max_price must be integers") from exc
    if nights_int < 1:
        raise ToolError("nights must be at least 1")

    city_match = city_key(city)
    matches = [
        hotel
        for hotel in _load("hotels.json")["hotels"]
        if city_key(hotel["city"]) == city_match
        and hotel["check_in"] == day
        and nights_int >= int(hotel["nights"])
        and hotel["nightly_price"] <= max_price_int
    ]
    matches.sort(key=lambda hotel: hotel["nightly_price"])
    return {
        "city": city,
        "check_in": day,
        "nights": nights_int,
        "max_price": max_price_int,
        "count": len(matches),
        "hotels": matches,
        "note": "" if matches else "no hotel at or below the limit for this stay",
    }


def get_weather(city: str, date: str) -> dict:
    _need({"city": city, "date": date}, "city", "date")
    day = _check_date(date, "date")
    city_match = city_key(city)
    for forecast in _load("weather.json")["forecasts"]:
        if city_key(forecast["city"]) == city_match and forecast["date"] == day:
            return {
                "city": city,
                "date": day,
                "count": 1,
                "forecast": forecast,
                "note": "",
            }
    return {"city": city, "date": day, "count": 0, "forecast": None,
            "note": "no forecast for this city and date"}


TOOL_FUNCTIONS = {
    "search_flights": search_flights,
    "search_hotels": search_hotels,
    "get_weather": get_weather,
}


def dispatch(name: str, args: dict) -> dict:
    """Run a tool by name. Raises ToolError on bad input."""
    if name not in TOOL_FUNCTIONS:
        raise ToolError(f"unknown tool {name!r}")
    if not isinstance(args, dict):
        raise ToolError("arguments must be an object")
    try:
        return TOOL_FUNCTIONS[name](**args)
    except TypeError as exc:
        raise ToolError(str(exc)) from exc
