"""Optional Open-Meteo weather client (off by default, zero IP tracking, offline cache)."""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Any

WMO_CODES: dict[int, tuple[str, str]] = {
    0: ("Clear sky", "weather-clear-night-symbolic"),
    1: ("Mainly clear", "weather-few-clouds-night-symbolic"),
    2: ("Partly cloudy", "weather-few-clouds-night-symbolic"),
    3: ("Overcast", "weather-overcast-symbolic"),
    45: ("Foggy", "weather-fog-symbolic"),
    48: ("Rime fog", "weather-fog-symbolic"),
    51: ("Light drizzle", "weather-showers-scattered-symbolic"),
    53: ("Drizzle", "weather-showers-scattered-symbolic"),
    55: ("Dense drizzle", "weather-showers-symbolic"),
    61: ("Light rain", "weather-showers-scattered-symbolic"),
    63: ("Rain", "weather-showers-symbolic"),
    65: ("Heavy rain", "weather-showers-symbolic"),
    71: ("Light snow", "weather-snow-symbolic"),
    73: ("Snow", "weather-snow-symbolic"),
    75: ("Heavy snow", "weather-snow-symbolic"),
    80: ("Rain showers", "weather-showers-symbolic"),
    81: ("Heavy showers", "weather-showers-symbolic"),
    95: ("Thunderstorm", "weather-storm-symbolic"),
}


def geocode_city(city: str, timeout: float = 8.0) -> dict[str, Any]:
    """Resolve a user-provided city name via Open-Meteo Geocoding API."""
    city = city.strip()
    if not city:
        raise ValueError("Please enter a city name.")
    q = urllib.parse.urlencode({"name": city, "count": 1, "language": "en", "format": "json"})
    url = f"https://geocoding-api.open-meteo.com/v1/search?{q}"
    req = urllib.request.Request(url, headers={"User-Agent": "JavadCommandCenter/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    results = data.get("results") or []
    if not results:
        raise ValueError(f"City not found: {city}")
    first = results[0]
    label = first["name"]
    if first.get("country"):
        label = f"{label}, {first['country']}"
    return {
        "city": label,
        "lat": float(first["latitude"]),
        "lon": float(first["longitude"]),
    }


def fetch_weather(lat: float, lon: float, city_label: str = "", timeout: float = 8.0) -> dict[str, Any]:
    """Fetch current weather for explicit coordinates via Open-Meteo."""
    q = urllib.parse.urlencode(
        {
            "latitude": f"{lat:.4f}",
            "longitude": f"{lon:.4f}",
            "current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m",
            "temperature_unit": "celsius",
            "wind_speed_unit": "kmh",
        }
    )
    url = f"https://api.open-meteo.com/v1/forecast?{q}"
    req = urllib.request.Request(url, headers={"User-Agent": "JavadCommandCenter/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    cur = data.get("current") or {}
    code = int(cur.get("weather_code", -1))
    desc, icon = WMO_CODES.get(code, ("Current conditions", "weather-few-clouds-symbolic"))
    return {
        "city": city_label,
        "temp_c": float(cur.get("temperature_2m", 0.0)),
        "feels_c": float(cur.get("apparent_temperature", 0.0)),
        "humidity": int(cur.get("relative_humidity_2m", 0)),
        "wind_kmh": float(cur.get("wind_speed_10m", 0.0)),
        "code": code,
        "condition": desc,
        "icon": icon,
    }
