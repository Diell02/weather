from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

Units = Literal["standard", "metric", "imperial"]


class WeatherEnvelope(BaseModel):
    city_query: str = Field(..., description="City value provided by the client")
    resolved_name: str = Field(..., description="Resolved location name from geocoding")
    country: Optional[str] = Field(None, description="ISO country code (if available)")
    state: Optional[str] = Field(None, description="State/region (if available)")

    lat: float
    lon: float
    units: Units

    fetched_at_utc: datetime
    cached: bool = False
    cache_age_seconds: Optional[int] = None

    storage_path: Optional[str] = Field(None, description="Where the JSON response is stored on disk")
    source: Literal["openweathermap"] = "openweathermap"

    raw: dict[str, Any]


class ForecastDay(BaseModel):
    date: str
    temp_min: float
    temp_max: float
    description: str
    icon: str | None = None


class ForecastEnvelope(BaseModel):
    city_query: str
    resolved_name: str
    country: str | None = None
    state: str | None = None
    lat: float
    lon: float
    units: Units
    days: int

    fetched_at_utc: datetime
    cached: bool = False
    cache_age_seconds: int | None = None
    storage_path: str | None = None
    source: Literal["openweathermap"] = "openweathermap"

    daily: list[ForecastDay]
    raw: dict[str, Any]


class CityError(BaseModel):
    city: str
    status_code: int
    detail: str


class BatchWeatherResponse(BaseModel):
    results: list[WeatherEnvelope]
    errors: list[CityError] = []
