from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

import httpx

from .models import Units


class CityNotFound(Exception):
    pass


class UpstreamWeatherError(Exception):
    def __init__(self, message: str, status_code: Optional[int] = None):
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class GeoResult:
    name: str
    lat: float
    lon: float
    country: Optional[str] = None
    state: Optional[str] = None


class OpenWeatherClient:
    def __init__(self, api_key: str, base_url: str = "https://api.openweathermap.org"):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")

    async def geocode(self, city: str, client: httpx.AsyncClient) -> GeoResult:
        url = f"{self.base_url}/geo/1.0/direct"
        params = {"q": city, "limit": 1, "appid": self.api_key}

        try:
            r = await client.get(url, params=params)
        except httpx.TimeoutException:
            raise UpstreamWeatherError("Geocoding request timed out", status_code=504)
        except httpx.HTTPError as e:
            raise UpstreamWeatherError(f"Geocoding request failed: {e}", status_code=502)

        if r.status_code in (401, 403):
            raise UpstreamWeatherError("OpenWeather auth failed (check API key)", status_code=502)

        if r.status_code >= 500:
            raise UpstreamWeatherError("OpenWeather geocoding error", status_code=502)

        if r.status_code != 200:
            raise UpstreamWeatherError(f"Geocoding failed with status {r.status_code}", status_code=502)

        data = r.json()
        if not data:
            raise CityNotFound(f"City not found: {city}")

        item = data[0]
        return GeoResult(
            name=item.get("name") or city,
            lat=float(item["lat"]),
            lon=float(item["lon"]),
            country=item.get("country"),
            state=item.get("state"),
        )

    async def current_weather(self, lat: float, lon: float, units: Units, client: httpx.AsyncClient) -> dict[str, Any]:
        url = f"{self.base_url}/data/2.5/weather"
        params = {"lat": lat, "lon": lon, "appid": self.api_key, "units": units}

        try:
            r = await client.get(url, params=params)
        except httpx.TimeoutException:
            raise UpstreamWeatherError("Weather request timed out", status_code=504)
        except httpx.HTTPError as e:
            raise UpstreamWeatherError(f"Weather request failed: {e}", status_code=502)

        if r.status_code == 404:
            raise CityNotFound("Weather not found for resolved location")

        if r.status_code in (401, 403):
            raise UpstreamWeatherError("OpenWeather auth failed (check API key)", status_code=502)

        if r.status_code == 429:
            raise UpstreamWeatherError("OpenWeather rate limited", status_code=503)

        if r.status_code >= 500:
            raise UpstreamWeatherError("OpenWeather upstream error", status_code=502)

        if r.status_code != 200:
            raise UpstreamWeatherError(f"Weather fetch failed with status {r.status_code}", status_code=502)

        return r.json()

    async def forecast_5day(self, lat: float, lon: float, units: Units, client: httpx.AsyncClient) -> dict[str, Any]:
        url = f"{self.base_url}/data/2.5/forecast"
        params = {"lat": lat, "lon": lon, "appid": self.api_key, "units": units}

        try:
            r = await client.get(url, params=params)
        except httpx.TimeoutException:
            raise UpstreamWeatherError("Forecast request timed out", status_code=504)
        except httpx.HTTPError as e:
            raise UpstreamWeatherError(f"Forecast request failed: {e}", status_code=502)

        if r.status_code in (401, 403):
            raise UpstreamWeatherError("OpenWeather auth failed (check API key)", status_code=502)
        if r.status_code == 429:
            raise UpstreamWeatherError("OpenWeather rate limited", status_code=503)
        if r.status_code >= 500:
            raise UpstreamWeatherError("OpenWeather upstream error", status_code=502)
        if r.status_code != 200:
            raise UpstreamWeatherError(f"Forecast fetch failed with status {r.status_code}", status_code=502)

        return r.json()
